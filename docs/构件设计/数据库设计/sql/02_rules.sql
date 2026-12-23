-- 在 01_schema.sql 成功后执行。应用按事务设置请求与操作者，示例见 test.sql。
BEGIN;
SET LOCAL search_path=scholar,pg_catalog;
CREATE FUNCTION check_work() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
DECLARE k uuid; a achievement; y integer; ok boolean;
BEGIN
 IF TG_TABLE_NAME='achievement' THEN k:=NEW.id;
 ELSE
  IF TG_OP='UPDATE' AND OLD.achievement_id<>NEW.achievement_id THEN
   RAISE EXCEPTION '关联不能直接转移，请删除后重新登记' USING ERRCODE='23514';
  END IF;
  k:=CASE WHEN TG_OP='DELETE' THEN OLD.achievement_id ELSE NEW.achievement_id END;
 END IF;
 SELECT * INTO a FROM achievement WHERE id=k FOR UPDATE;
 IF NOT FOUND THEN RETURN NULL; END IF;
 SELECT extract(year from collected_at AT TIME ZONE 'UTC')::int INTO y FROM source_record WHERE id=a.primary_source_id;
 IF a.year>y+1 THEN RAISE EXCEPTION '超过采集年份加一' USING ERRCODE='23514'; END IF;
 SELECT CASE a.type
  WHEN 'paper' THEN EXISTS(SELECT FROM paper WHERE achievement_id=k)
  WHEN 'patent' THEN EXISTS(SELECT FROM patent WHERE achievement_id=k)
  WHEN 'project' THEN EXISTS(SELECT FROM research_project WHERE achievement_id=k)
  WHEN 'award' THEN EXISTS(SELECT FROM award WHERE achievement_id=k) END INTO ok;
 IF NOT ok OR (a.classified AND NOT EXISTS(SELECT FROM domain_assignment WHERE achievement_id=k AND is_primary)) THEN
  RAISE EXCEPTION '缺少对应类型的详情或主领域' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END$$;
CREATE CONSTRAINT TRIGGER work_valid AFTER INSERT OR UPDATE ON achievement
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_work();
CREATE CONSTRAINT TRIGGER paper_valid AFTER UPDATE OR DELETE ON paper
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_work();
CREATE CONSTRAINT TRIGGER patent_valid AFTER UPDATE OR DELETE ON patent
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_work();
CREATE CONSTRAINT TRIGGER research_project_valid AFTER UPDATE OR DELETE ON research_project
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_work();
CREATE CONSTRAINT TRIGGER award_valid AFTER UPDATE OR DELETE ON award
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_work();
CREATE CONSTRAINT TRIGGER domain_assignment_valid AFTER UPDATE OR DELETE ON domain_assignment
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_work();

CREATE FUNCTION check_tree() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
DECLARE bad boolean;
BEGIN
 IF NEW.parent_id IS NULL THEN RETURN NEW; END IF;
 PERFORM pg_advisory_xact_lock(53001);
 EXECUTE format('WITH RECURSIVE p AS (
 SELECT id,parent_id FROM scholar.%I WHERE id=$1 UNION
 SELECT d.id,d.parent_id FROM scholar.%I d JOIN p ON d.id=p.parent_id)
 SELECT EXISTS(SELECT FROM p WHERE id=$2)',TG_TABLE_NAME,TG_TABLE_NAME)
 INTO bad USING NEW.parent_id,NEW.id;
 IF bad THEN RAISE EXCEPTION '上级关系形成循环' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END$$;
CREATE TRIGGER domain_tree BEFORE INSERT OR UPDATE OF parent_id ON domain FOR EACH ROW EXECUTE FUNCTION check_tree();
CREATE TRIGGER institution_tree_check BEFORE INSERT OR UPDATE OF parent_id ON institution FOR EACH ROW EXECUTE FUNCTION check_tree();
CREATE FUNCTION active_domain() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 PERFORM FROM domain WHERE id=NEW.domain_id AND enabled FOR SHARE;
 IF NOT FOUND THEN RAISE EXCEPTION '不能新增已停用的领域' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END$$;
CREATE TRIGGER require_enabled BEFORE INSERT OR UPDATE OF domain_id,is_primary ON domain_assignment FOR EACH ROW EXECUTE FUNCTION active_domain();

CREATE FUNCTION prevent_rewrite() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION '只允许追加记录' USING ERRCODE='23514'; END$$;
CREATE TRIGGER audit_append BEFORE UPDATE OR DELETE ON audit_log FOR EACH ROW EXECUTE FUNCTION prevent_rewrite();
CREATE TRIGGER proof_append BEFORE UPDATE OR DELETE ON claim_submission FOR EACH ROW EXECUTE FUNCTION prevent_rewrite();
CREATE TRIGGER history_append BEFORE UPDATE OR DELETE ON update_record FOR EACH ROW EXECUTE FUNCTION prevent_rewrite();

-- 新增成果、修改公开范围或推动关联资料版本时，操作记录与同步事项随正式写入同时提交。
CREATE FUNCTION publish_change() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
DECLARE log_id uuid; change_id uuid; actor uuid; system_name text; req uuid; why text; batch uuid; op text;
BEGIN
 req:=nullif(current_setting('sf.request_id',true),'')::uuid;
 actor:=nullif(current_setting('sf.actor_id',true),'')::uuid;
 system_name:=nullif(current_setting('sf.system_actor',true),'');
 why:=nullif(current_setting('sf.reason',true),'');
 batch:=nullif(current_setting('sf.batch_id',true),'')::uuid;
 IF (TG_OP='INSERT' AND NEW.record_version<>1) OR
    (TG_OP='UPDATE' AND (NEW.record_version<>OLD.record_version+1 OR NEW.id<>OLD.id OR NEW.type<>OLD.type)) THEN
   RAISE EXCEPTION '成果版本或类型冲突' USING ERRCODE='23514';
 END IF;
 op:=CASE WHEN NEW.review_status='reviewed' AND NEW.visibility='public' THEN 'upsert' ELSE 'remove' END;
 INSERT INTO audit_log(request_id,batch_id,object_type,object_id,operator_id,system_actor,action,before_ref,after_ref,reason)
 VALUES(req,batch,'achievement',NEW.id,actor,system_name,TG_OP,
  CASE WHEN TG_OP='UPDATE' THEN to_jsonb(OLD) END,to_jsonb(NEW),why) RETURNING id INTO log_id;
 INSERT INTO update_record(entity_type,entity_id,from_version,to_version,audit_id,batch_id,reason)
 VALUES('achievement',NEW.id,CASE WHEN TG_OP='UPDATE' THEN OLD.record_version END,NEW.record_version,log_id,batch,why)
 RETURNING id INTO change_id;
 INSERT INTO update_source VALUES(change_id,NEW.primary_source_id);
 IF op='upsert' OR TG_OP='UPDATE' THEN
  INSERT INTO index_task(update_id,action) VALUES(change_id,op);
 END IF;
 RETURN NEW;
END$$;
-- 最终写入成功后才登记业务变更，避免忽略冲突的插入留下孤立待办。
CREATE FUNCTION work_touch() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 NEW.updated_at:=clock_timestamp();
 RETURN NEW;
END$$;
CREATE TRIGGER touch_version BEFORE INSERT OR UPDATE ON achievement FOR EACH ROW EXECUTE FUNCTION work_touch();
CREATE TRIGGER work_change AFTER INSERT OR UPDATE ON achievement FOR EACH ROW EXECUTE FUNCTION publish_change();

CREATE FUNCTION bump_epoch() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 IF TG_TABLE_NAME='domain' THEN UPDATE cache_epoch SET version=version+1 WHERE namespace='tree'; END IF;
 UPDATE cache_epoch SET version=version+1 WHERE namespace='public';
 RETURN NULL;
END$$;
CREATE TRIGGER invalidate_achievement AFTER INSERT OR UPDATE OR DELETE ON achievement FOR EACH STATEMENT EXECUTE FUNCTION bump_epoch();
CREATE TRIGGER invalidate_scholar AFTER INSERT OR UPDATE OR DELETE ON scholar FOR EACH STATEMENT EXECUTE FUNCTION bump_epoch();
CREATE TRIGGER invalidate_institution AFTER INSERT OR UPDATE OR DELETE ON institution FOR EACH STATEMENT EXECUTE FUNCTION bump_epoch();
CREATE TRIGGER invalidate_domain AFTER INSERT OR UPDATE OR DELETE ON domain FOR EACH STATEMENT EXECUTE FUNCTION bump_epoch();
CREATE TRIGGER invalidate_domain_assignment AFTER INSERT OR UPDATE OR DELETE ON domain_assignment FOR EACH STATEMENT EXECUTE FUNCTION bump_epoch();
CREATE TRIGGER invalidate_contribution AFTER INSERT OR UPDATE OR DELETE ON contribution FOR EACH STATEMENT EXECUTE FUNCTION bump_epoch();
CREATE TRIGGER invalidate_achievement_institution AFTER INSERT OR UPDATE OR DELETE ON achievement_institution FOR EACH STATEMENT EXECUTE FUNCTION bump_epoch();
CREATE TRIGGER invalidate_merge_event AFTER INSERT OR UPDATE OR DELETE ON merge_event FOR EACH STATEMENT EXECUTE FUNCTION bump_epoch();

-- 应用账号不得绕过办理入口直接改变认领状态。审核人的身份来自已经校验的登录会话。
CREATE FUNCTION claim_guard() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
DECLARE ok boolean;
BEGIN
 IF TG_OP='INSERT' THEN
  IF NEW.state<>'draft' OR NEW.version<>1 THEN RAISE EXCEPTION '初始申请必须为草稿' USING ERRCODE='23514'; END IF;
  RETURN NEW;
 END IF;
 ok:=CASE OLD.state
 WHEN 'draft' THEN NEW.state IN ('draft','submitted','withdrawn')
 WHEN 'submitted' THEN NEW.state IN ('draft','verifying','withdrawn')
 WHEN 'verifying' THEN NEW.state IN ('reviewing','rejected','withdrawn')
 WHEN 'reviewing' THEN NEW.state IN ('approved','rejected','withdrawn')
 WHEN 'rejected' THEN NEW.state='submitted'
 ELSE false END;
 IF OLD.state='submitted' AND NEW.state='draft' THEN NEW.material_version:=OLD.material_version+1; END IF;
 IF NEW.state='submitted' AND OLD.state='draft' AND NEW.material_version<>OLD.material_version THEN
  RAISE EXCEPTION '草稿与提交版本不符' USING ERRCODE='23514'; END IF;
 IF NOT ok OR NEW.version<>OLD.version+1 OR (OLD.portal_id,OLD.applicant_id)<>(NEW.portal_id,NEW.applicant_id) THEN
   RAISE EXCEPTION '申请状态、申请人或版本冲突' USING ERRCODE='23514';
 END IF;
 IF NEW.state='submitted' THEN
  PERFORM FROM scholar_portal WHERE id=NEW.portal_id AND owner_id IS NULL FOR UPDATE;
  IF NOT FOUND OR EXISTS(SELECT FROM scholar_portal WHERE owner_id=NEW.applicant_id)
     OR NOT EXISTS(SELECT FROM claim_submission WHERE application_id=NEW.id AND material_version=NEW.material_version AND statement=NEW.statement)
     OR (OLD.state='rejected' AND NEW.material_version<=OLD.material_version)
     OR EXISTS(SELECT FROM claim_submission WHERE application_id=NEW.id AND material_version>NEW.material_version)
  THEN RAISE EXCEPTION '门户已有管理者或未提交新材料' USING ERRCODE='23514'; END IF;
 ELSIF NEW.state NOT IN ('draft') AND (NEW.material_version<>OLD.material_version OR NEW.statement<>OLD.statement) THEN
  RAISE EXCEPTION '证明版本或说明不一致' USING ERRCODE='23514';
 END IF;
 NEW.updated_at:=clock_timestamp(); RETURN NEW;
END$$;
CREATE TRIGGER claim_check BEFORE INSERT OR UPDATE ON claim_application FOR EACH ROW EXECUTE FUNCTION claim_guard();

CREATE FUNCTION decide_claim(p_id uuid,p_version bigint,p_actor uuid,p_state text,p_reason text,p_request uuid)
RETURNS bigint LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
DECLARE c claim_application; logged uuid;
BEGIN
 SELECT * INTO c FROM claim_application WHERE id=p_id FOR UPDATE;
 IF NOT FOUND OR c.version<>p_version OR p_version IS NULL OR p_state IS NULL OR p_state NOT IN ('approved','rejected','withdrawn') THEN
  RAISE EXCEPTION 'CONFLICT' USING ERRCODE='P0001'; END IF;
 IF p_state='withdrawn' THEN
  IF c.applicant_id IS DISTINCT FROM p_actor OR NOT EXISTS(SELECT FROM user_account WHERE id=p_actor AND enabled)
    THEN RAISE EXCEPTION '无撤回权限' USING ERRCODE='42501'; END IF;
 ELSE
  IF c.state<>'reviewing' OR c.applicant_id=p_actor OR NOT EXISTS(
    SELECT FROM user_account WHERE id=p_actor AND enabled AND roles && ARRAY['admin','reviewer']) THEN
    RAISE EXCEPTION '无审核权限或申请未进入审核' USING ERRCODE='42501'; END IF;
 END IF;
 IF p_reason IS NULL AND p_state IN ('approved','withdrawn') THEN
  p_reason:=CASE WHEN p_state='approved' THEN '审核人确认已核验证据' ELSE '申请人主动撤回' END;
 END IF;
 IF p_state='approved' THEN
  UPDATE scholar_portal SET owner_id=c.applicant_id,version=version+1 WHERE id=c.portal_id AND owner_id IS NULL;
  IF NOT FOUND THEN RAISE EXCEPTION 'CONFLICT'; END IF;
 END IF;
 UPDATE claim_application SET state=p_state,decision_reason=p_reason,version=c.version+1,
   reviewer_id=CASE WHEN p_state<>'withdrawn' THEN p_actor END WHERE id=c.id;
 INSERT INTO audit_log(request_id,object_type,object_id,operator_id,action,before_ref,after_ref,reason)
 VALUES(p_request,'claim',c.id,p_actor,p_state,jsonb_build_object('version',c.version,'state',c.state),
  jsonb_build_object('version',c.version+1,'state',p_state,'portal',c.portal_id),p_reason) RETURNING id INTO logged;
 INSERT INTO notification_event(audit_id,recipient_id,target_id,status) VALUES(logged,c.applicant_id,c.id,p_state);
 RETURN c.version+1;
END$$;
REVOKE EXECUTE ON FUNCTION decide_claim(uuid,bigint,uuid,text,text,uuid) FROM PUBLIC;
CREATE FUNCTION task_guard() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 IF TG_OP='INSERT' THEN
   IF NEW.state<>'queued' OR NEW.retry_count<>0 THEN RAISE EXCEPTION '任务必须从待执行开始' USING ERRCODE='23514'; END IF;
   RETURN NEW;
 END IF;
 IF NEW.source_id<>OLD.source_id OR NEW.retry_count<>OLD.retry_count+
    (CASE WHEN OLD.state='failed' AND NEW.state='retry' THEN 1 ELSE 0 END)
    OR NOT (CASE OLD.state
      WHEN 'queued' THEN NEW.state IN ('queued','running','stopped')
      WHEN 'retry' THEN NEW.state IN ('retry','running','stopped')
      WHEN 'running' THEN NEW.state IN ('running','failed','success','stopped')
      WHEN 'failed' THEN NEW.state IN ('failed','retry','stopped')
      ELSE false END) THEN
   RAISE EXCEPTION '采集状态或重试次数不符合要求' USING ERRCODE='23514';
 END IF;
 IF NEW.state='running' AND (NEW.lease_until<=clock_timestamp() OR NEW.next_run_at>clock_timestamp()) THEN
   RAISE EXCEPTION '领取时间或执行权期限无效' USING ERRCODE='23514'; END IF;
 IF NEW.state='running' AND NOT EXISTS(SELECT FROM data_source WHERE id=NEW.source_id AND enabled) THEN
   RAISE EXCEPTION '数据来源尚未获准读取' USING ERRCODE='23514'; END IF;
 IF NEW.state='success' AND EXISTS (
  SELECT FROM processing_batch b JOIN update_record u ON b.id=u.batch_id JOIN index_task t ON t.update_id=u.id
  WHERE b.task_id=NEW.id AND t.state NOT IN ('done','obsolete')) THEN
  RAISE EXCEPTION '仍有待同步的内容' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END$$;
CREATE TRIGGER task_flow BEFORE INSERT OR UPDATE ON collection_task FOR EACH ROW EXECUTE FUNCTION task_guard();

CREATE FUNCTION confirm_batch(p_task uuid,p_lease uuid,p_batch uuid,p_start text) RETURNS void
 LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 UPDATE collection_task t SET checkpoint=b.next_position
 FROM processing_batch b WHERE t.id=p_task AND b.task_id=t.id AND b.id=p_batch AND t.state='running'
  AND b.start_position IS NOT DISTINCT FROM p_start AND t.checkpoint IS NOT DISTINCT FROM p_start
  AND t.lease_id=p_lease AND t.lease_until>clock_timestamp();
 IF NOT FOUND THEN RAISE EXCEPTION 'CONFLICT'; END IF;
END$$;
REVOKE EXECUTE ON FUNCTION confirm_batch(uuid,uuid,uuid,text) FROM PUBLIC;
-- 合并时要求采纳的候选、保留对象和被合并对象一致。署名指认不能充当合并。
CREATE FUNCTION validate_merge() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
DECLARE c match_candidate;
BEGIN
 SELECT * INTO c FROM match_candidate WHERE id=NEW.candidate_id FOR SHARE;
 IF NOT FOUND OR c.decision<>'accepted' OR c.entity_type='contribution_scholar'
    OR c.algorithm_version<>NEW.algorithm_version
    OR NOT (NEW.master_id IN (c.left_id,c.right_id) AND NEW.absorbed_id IN (c.left_id,c.right_id))
 THEN RAISE EXCEPTION '合并对象与已采纳的候选不一致' USING ERRCODE='23514'; END IF;
 IF c.entity_type='achievement' THEN
   PERFORM FROM achievement m JOIN achievement x ON x.type=m.type
     WHERE m.id=NEW.master_id AND x.id=NEW.absorbed_id AND x.visibility='private' FOR UPDATE;
 ELSIF c.entity_type='scholar' THEN
   PERFORM FROM scholar m,scholar x WHERE m.id=NEW.master_id AND x.id=NEW.absorbed_id AND NOT x.is_public FOR UPDATE;
 ELSE
   PERFORM FROM institution m,institution x WHERE m.id=NEW.master_id AND x.id=NEW.absorbed_id AND NOT x.is_public FOR UPDATE;
 END IF;
 IF NOT FOUND THEN RAISE EXCEPTION '对象缺失、类型不符或被合并记录尚未停止公开' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END$$;
CREATE TRIGGER merge_check BEFORE INSERT ON merge_event FOR EACH ROW EXECUTE FUNCTION validate_merge();
CREATE VIEW public_work AS
 SELECT id,type,title,year,record_version,updated_at FROM achievement
 WHERE review_status='reviewed' AND visibility='public'
 AND NOT EXISTS (SELECT FROM merge_event m JOIN match_candidate c ON c.id=m.candidate_id
    WHERE m.absorbed_id=achievement.id AND m.rollback_log_id IS NULL AND c.entity_type='achievement');
CREATE VIEW public_portal_item AS
 SELECT pi.portal_id,w.* FROM portal_item pi JOIN public_work w ON w.id=pi.achievement_id
 JOIN scholar_portal sp ON sp.id=pi.portal_id JOIN scholar s ON s.id=sp.scholar_id
 WHERE pi.visibility='public' AND s.is_public;
CREATE VIEW institution_ranking AS
 SELECT i.id,i.name,count(*) AS work_count,rank() OVER(ORDER BY count(*) DESC) AS place
 FROM public_work w JOIN achievement_institution ai ON ai.achievement_id=w.id
 JOIN institution i ON i.id=ai.institution_id WHERE i.is_public GROUP BY i.id;
CREATE VIEW collaboration AS
 WITH members AS (SELECT DISTINCT w.id,c.scholar_id FROM public_work w JOIN contribution c ON c.achievement_id=w.id
 JOIN scholar s ON s.id=c.scholar_id WHERE w.type='paper' AND c.confirmed AND s.is_public)
 SELECT a.scholar_id AS first_id,b.scholar_id AS second_id,count(*) AS weight FROM members a
 JOIN members b ON a.id=b.id AND a.scholar_id<b.scholar_id GROUP BY a.scholar_id,b.scholar_id;
CREATE VIEW batch_summary AS
 SELECT batch_id,count(*) AS total,count(*) FILTER(WHERE result='accepted') AS accepted,
 count(*) FILTER(WHERE result='rejected') AS rejected,count(*) FILTER(WHERE result='held') AS held,
 count(*) FILTER(WHERE result='duplicate') AS duplicate,count(*) FILTER(WHERE cardinality(warnings)>0) AS warned
 FROM processing_entry GROUP BY batch_id;
COMMIT;
