-- 在 01 至 03 之后运行一次。用于新建库。已有业务记录的环境须先按迁移说明核实历史版本，不能直接套用。
BEGIN;
SET LOCAL search_path=scholar,pg_catalog;
DO $$BEGIN
 IF EXISTS(SELECT FROM collection_task) OR EXISTS(SELECT FROM claim_application) OR EXISTS(SELECT FROM correction_request)
 THEN RAISE EXCEPTION '检测到历史业务记录，请按迁移说明先核对原始版本和授权资料'; END IF;
END$$;
CREATE TABLE access_session ( -- 登录会话
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 内部会话编号
 account_id uuid NOT NULL REFERENCES user_account, -- 登录账号
 token_digest text NOT NULL UNIQUE CHECK (token_digest ~ '^[a-f0-9]{64}$'), -- 不透明令牌的摘要
 issued_at timestamptz NOT NULL DEFAULT clock_timestamp(), -- 签发时间
 expires_at timestamptz NOT NULL, -- 会话失效时间
 revoked_at timestamptz, -- 主动退出或停用时间
 CHECK (expires_at>issued_at AND (revoked_at IS NULL OR revoked_at>=issued_at))
);
CREATE INDEX live_session ON access_session(account_id,expires_at) WHERE revoked_at IS NULL;
CREATE VIEW valid_session AS SELECT s.id,s.account_id,s.expires_at,s.token_digest,u.roles FROM access_session s
 JOIN user_account u ON u.id=s.account_id WHERE u.enabled AND s.revoked_at IS NULL AND s.expires_at>statement_timestamp();
CREATE TABLE request_receipt ( -- 写入请求与业务回执
 principal text NOT NULL CHECK (principal ~ '^(account|guest):[a-f0-9-]+$'), -- 账号编号或受保护匿名会话的标识
 operation text NOT NULL CHECK(btrim(operation)<>''), -- 接口的 operationId
 request_key uuid NOT NULL, -- 本次业务意图的幂等键
 request_digest text NOT NULL CHECK(request_digest ~ '^[a-f0-9]{64}$'), -- 规范请求路径和内容的摘要
 request_id uuid NOT NULL, -- 首次受理的请求编号
 result_code smallint CHECK(result_code IN (200,201,202)), -- 已提交的 HTTP 成功状态
 result_ref text, -- 已脱敏的业务结果或受限回执引用
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(), -- 登记时间
 completed_at timestamptz, -- 结果确认时间
 PRIMARY KEY(principal,operation,request_key),
 CHECK(num_nonnulls(result_code,result_ref,completed_at) IN (0,3))
);
CREATE INDEX receipt_lookup ON request_receipt(request_id);
CREATE FUNCTION check_receipt() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 IF EXISTS (SELECT FROM request_receipt WHERE (principal,operation,request_key)=(NEW.principal,NEW.operation,NEW.request_key)
  AND completed_at IS NULL) THEN RAISE EXCEPTION '回执未完成' USING ERRCODE='23514'; END IF;
 RETURN NULL;
END$$;
CREATE CONSTRAINT TRIGGER receipt_complete AFTER INSERT OR UPDATE ON request_receipt
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_receipt();
CREATE TRIGGER receipt_closed BEFORE UPDATE ON request_receipt FOR EACH ROW WHEN (OLD.completed_at IS NOT NULL) EXECUTE FUNCTION prevent_rewrite();

ALTER TABLE data_source ADD COLUMN config_version text NOT NULL DEFAULT '1' CHECK(btrim(config_version)<>'');
CREATE TABLE source_config ( -- 不可覆盖的来源配置版本
 source_id uuid NOT NULL REFERENCES data_source, -- 来源编号
 config_version text NOT NULL, -- 创建任务时选择的版本
 settings jsonb NOT NULL CHECK(jsonb_typeof(settings)='object'), -- 当时的入口、许可、启用状态与频率
 saved_at timestamptz NOT NULL DEFAULT clock_timestamp(), -- 配置保存时间
 PRIMARY KEY(source_id,config_version)
);
INSERT INTO source_config(source_id,config_version,settings) SELECT id,config_version,to_jsonb(s) FROM data_source s;
CREATE TRIGGER config_readonly BEFORE UPDATE OR DELETE ON source_config FOR EACH ROW EXECUTE FUNCTION prevent_rewrite();
CREATE FUNCTION save_config() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 IF TG_OP='UPDATE' AND NEW.config_version=OLD.config_version THEN RAISE EXCEPTION '配置版本未更新' USING ERRCODE='23514'; END IF;
 INSERT INTO source_config(source_id,config_version,settings) VALUES(NEW.id,NEW.config_version,to_jsonb(NEW));
 RETURN NEW;
END$$;
CREATE TRIGGER source_version AFTER INSERT OR UPDATE ON data_source FOR EACH ROW EXECUTE FUNCTION save_config();
CREATE TABLE source_import ( -- 获准导入的来源文件
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 导入编号
 source_id uuid NOT NULL REFERENCES data_source, -- 所属来源
 uploader_id uuid NOT NULL REFERENCES user_account, -- 上传账号
 raw_ref text NOT NULL UNIQUE, -- 来源桶的私有对象名
 size_bytes bigint NOT NULL CHECK(size_bytes BETWEEN 1 AND 52428800), -- 文件字节数
 file_kind text NOT NULL CHECK(file_kind IN ('csv','jsonl')), -- 读取格式
 uploaded_at timestamptz NOT NULL DEFAULT clock_timestamp(), -- 上传时间
 UNIQUE(id,source_id)
);
ALTER TABLE collection_task
 ADD COLUMN name text NOT NULL CHECK (btrim(name)<>''),
 ADD COLUMN mode text NOT NULL CHECK (mode IN ('full','incremental','file')),
 ADD COLUMN version bigint NOT NULL DEFAULT 1 CHECK(version>0),
 ADD COLUMN updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 ADD COLUMN scheduled_at timestamptz NOT NULL DEFAULT now(),
 ADD COLUMN previous_task_id uuid,
 ADD COLUMN import_id uuid,
 ADD COLUMN failure_stage text CHECK(failure_stage IN ('fetch','store','normalize','persist','index')),
 ADD COLUMN error_code text CHECK(error_code IN ('SOURCE_RATE_LIMITED','SOURCE_UNAVAILABLE','SOURCE_NOT_APPROVED','SCHEMA_INVALID','INDEX_SYNC_FAILED','AUDIT_WRITE_FAILED','SERVICE_UNAVAILABLE')),
 ADD COLUMN failed_at timestamptz,
 ADD COLUMN retryable boolean NOT NULL DEFAULT false,
 ADD COLUMN failed_batch_id uuid,
 ADD CONSTRAINT task_config_fk FOREIGN KEY(source_id,config_version) REFERENCES source_config,
 ADD FOREIGN KEY(import_id,source_id) REFERENCES source_import(id,source_id),
 ADD FOREIGN KEY(previous_task_id,source_id) REFERENCES collection_task(id,source_id),
 ADD CHECK(previous_task_id<>id),
 ADD CHECK((mode='file')=(import_id IS NOT NULL)),
 ADD CHECK(jsonb_typeof(scope)='object' AND scope<>'{}'::jsonb),
 ADD CHECK(mode<>'incremental' OR nullif(scope->>'updated_since','') IS NOT NULL),
 ADD CHECK(num_nonnulls(failure_stage,error_code,failed_at) IN (0,3));

ALTER TABLE processing_batch ADD UNIQUE(task_id,id);
ALTER TABLE collection_task ADD FOREIGN KEY(id,failed_batch_id) REFERENCES processing_batch(task_id,id);
CREATE TABLE task_attempt ( -- 采集执行与失败历史
 task_id uuid NOT NULL REFERENCES collection_task, -- 所属任务
 retry_count smallint NOT NULL CHECK(retry_count BETWEEN 0 AND 3), -- 首次为零，重试依次增加
 lease_id uuid NOT NULL, -- 本次执行编号
 started_at timestamptz NOT NULL, -- 本次领取时间
 ended_at timestamptz, -- 本次结束时间
 start_position text, -- 开始时的已确认位置
 stage text, -- 最近失败阶段
 error_code text, -- 本次执行错误码
 PRIMARY KEY(task_id,lease_id),
 CHECK(ended_at>=started_at)
);
CREATE FUNCTION task_version_guard() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 IF TG_OP='INSERT' THEN
  PERFORM FROM data_source WHERE id=NEW.source_id AND enabled AND config_version=NEW.config_version FOR SHARE;
  IF NOT FOUND OR NEW.version<>1 THEN RAISE EXCEPTION '来源未启用或版本无效' USING ERRCODE='23514'; END IF;
  IF NEW.previous_task_id IS NOT NULL AND NOT EXISTS(SELECT FROM collection_task WHERE id=NEW.previous_task_id AND state IN ('success','stopped'))
   THEN RAISE EXCEPTION '前序任务尚未结束' USING ERRCODE='23514'; END IF;
  NEW.next_run_at:=NEW.scheduled_at;
 ELSE
  IF (OLD.id,OLD.source_id,OLD.config_version,OLD.mode,OLD.scope,OLD.import_id,OLD.previous_task_id,OLD.scheduled_at,OLD.request_key)
    IS DISTINCT FROM (NEW.id,NEW.source_id,NEW.config_version,NEW.mode,NEW.scope,NEW.import_id,NEW.previous_task_id,NEW.scheduled_at,NEW.request_key)
    THEN RAISE EXCEPTION '不得替换已受理任务的范围或来源' USING ERRCODE='23514'; END IF;
  IF NEW.state='retry' AND OLD.state='failed' AND (NOT OLD.retryable OR OLD.retry_count>=3 OR OLD.stop_requested OR NEW.next_run_at<OLD.failed_at+make_interval(secs=>30*(1<<OLD.retry_count)))
    THEN RAISE EXCEPTION '重试不符合等待条件' USING ERRCODE='23514'; END IF;
  IF OLD.stop_requested AND (NOT NEW.stop_requested OR NEW.state NOT IN ('running','stopped','failed')) THEN
   RAISE EXCEPTION '任务已请求停止' USING ERRCODE='23514'; END IF;
  IF OLD.state='retry' AND NEW.state='running' AND OLD.next_run_at>clock_timestamp() THEN RAISE EXCEPTION '等待时间未结束' USING ERRCODE='23514'; END IF;
  IF NEW.retryable AND NEW.error_code IN ('SOURCE_NOT_APPROVED','SCHEMA_INVALID') THEN RAISE EXCEPTION '许可与结构错误不得自动重试' USING ERRCODE='23514'; END IF;
  IF NEW.state='failed' AND (NEW.error_code IS NULL OR nullif(btrim(NEW.last_error),'') IS NULL) THEN RAISE EXCEPTION '缺少失败依据' USING ERRCODE='23514'; END IF;
  IF NEW.state='running' AND NOT EXISTS(SELECT FROM data_source WHERE id=NEW.source_id AND enabled AND config_version=NEW.config_version)
   THEN RAISE EXCEPTION '来源配置已失效' USING ERRCODE='23514'; END IF;
  IF OLD.state='running' AND NEW.state='running' AND NEW.lease_id=OLD.lease_id AND OLD.lease_until<=clock_timestamp() THEN RAISE EXCEPTION '过期执行权不得续期' USING ERRCODE='23514'; END IF;
  IF OLD.state='running' AND NEW.state='success' AND OLD.lease_until<=clock_timestamp() THEN RAISE EXCEPTION '过期任务不能确认成功' USING ERRCODE='23514'; END IF;
  IF OLD.state='running' AND OLD.lease_id IS DISTINCT FROM NEW.lease_id THEN
   IF NEW.state='running' AND OLD.lease_until>clock_timestamp() THEN RAISE EXCEPTION '执行权尚未到期' USING ERRCODE='23514'; END IF;
   UPDATE task_attempt SET ended_at=clock_timestamp(),stage=NEW.failure_stage,error_code=NEW.error_code
     WHERE task_id=OLD.id AND lease_id=OLD.lease_id;
  END IF;
  IF NEW.state='running' AND NEW.lease_id IS DISTINCT FROM OLD.lease_id THEN
   INSERT INTO task_attempt(task_id,retry_count,lease_id,started_at,start_position)
   VALUES(NEW.id,NEW.retry_count,NEW.lease_id,clock_timestamp(),NEW.checkpoint);
  END IF;
  NEW.version:=OLD.version+1;
 END IF;
 NEW.updated_at:=clock_timestamp();
 RETURN NEW;
END$$;
CREATE TRIGGER task_version BEFORE INSERT OR UPDATE ON collection_task FOR EACH ROW EXECUTE FUNCTION task_version_guard();

ALTER TABLE scholar_portal ADD COLUMN display_text text NOT NULL DEFAULT '' CHECK (char_length(display_text)<=2000),
 ADD COLUMN updated_at timestamptz NOT NULL DEFAULT clock_timestamp();
ALTER TABLE portal_item ADD COLUMN display_text varchar(500) NOT NULL DEFAULT '';
ALTER TABLE achievement ADD COLUMN abstract text, ADD COLUMN keywords text[] NOT NULL DEFAULT '{}';
ALTER TABLE source_record ADD COLUMN published_on date, ADD COLUMN verified_at timestamptz;
ALTER TABLE research_project ADD COLUMN start_year smallint, ADD COLUMN end_year smallint,
 ADD CHECK(start_year<=end_year),ADD CHECK(start_year=extract(year FROM start_on)),ADD CHECK(end_year=extract(year FROM end_on));
CREATE TABLE profile_source ( -- 学者与机构的公开出处
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 关联编号
 scholar_id uuid REFERENCES scholar, -- 已核实的学者
 institution_id uuid REFERENCES institution, -- 已核实的机构
 record_id uuid NOT NULL REFERENCES source_record, -- 原件版本
 display_allowed boolean NOT NULL DEFAULT false, -- 是否允许公开出处
 CHECK(num_nonnulls(scholar_id,institution_id)=1),
 UNIQUE NULLS NOT DISTINCT(scholar_id,institution_id,record_id)
);
CREATE INDEX profile_org ON profile_source(institution_id,record_id) WHERE institution_id IS NOT NULL;
CREATE TABLE annual_coverage ( -- 年度统计覆盖依据
 scope_digest text NOT NULL, -- 统计范围和规则的摘要
 year smallint NOT NULL CHECK(year>=1800), -- 统计年度
 data_version bigint NOT NULL CHECK(data_version>0), -- 核实时公开资料的版本
 evidence_ref text NOT NULL CHECK(btrim(evidence_ref)<>''), -- 确认已覆盖该年度的依据
 verified_at timestamptz NOT NULL, -- 核实时间
 PRIMARY KEY(scope_digest,year,data_version)
);
CREATE TRIGGER coverage_immutable BEFORE UPDATE OR DELETE ON annual_coverage FOR EACH ROW EXECUTE FUNCTION prevent_rewrite();

CREATE FUNCTION coverage_epoch() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 UPDATE cache_epoch SET version=version+1 WHERE namespace='public' RETURNING version INTO NEW.data_version;
 RETURN NEW;
END$$;
CREATE TRIGGER advance_coverage BEFORE INSERT ON annual_coverage FOR EACH ROW EXECUTE FUNCTION coverage_epoch();
CREATE TRIGGER invalidate_profile_source AFTER INSERT OR UPDATE OR DELETE ON profile_source FOR EACH STATEMENT EXECUTE FUNCTION bump_epoch();
CREATE TRIGGER invalidate_affiliation AFTER INSERT OR UPDATE OR DELETE ON affiliation FOR EACH STATEMENT EXECUTE FUNCTION bump_epoch();
CREATE TRIGGER invalidate_alias AFTER INSERT OR UPDATE OR DELETE ON institution_alias FOR EACH STATEMENT EXECUTE FUNCTION bump_epoch();
CREATE TRIGGER invalidate_byline_org AFTER INSERT OR UPDATE OR DELETE ON contribution_institution FOR EACH STATEMENT EXECUTE FUNCTION bump_epoch();
CREATE FUNCTION portal_touch() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 NEW.version:=OLD.version+1;
 IF TG_TABLE_NAME='scholar_portal' THEN NEW.updated_at:=clock_timestamp(); END IF;
 RETURN NEW;
END$$;
CREATE TRIGGER portal_version BEFORE UPDATE ON scholar_portal FOR EACH ROW EXECUTE FUNCTION portal_touch();
CREATE TRIGGER item_version BEFORE UPDATE ON portal_item FOR EACH ROW EXECUTE FUNCTION portal_touch();

CREATE TABLE claim_attachment ( -- 申请证明文件
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 私有附件编号
 application_id uuid NOT NULL, -- 所属申请
 applicant_id uuid NOT NULL, -- 提交人
 raw_ref text NOT NULL UNIQUE, -- 证明桶中不可覆盖的对象名
 media_type text NOT NULL CHECK(media_type IN ('application/pdf','image/png','image/jpeg')), -- 校验后的媒体类型
 size_bytes integer NOT NULL CHECK(size_bytes BETWEEN 1 AND 10485760), -- 文件字节数
 uploaded_at timestamptz NOT NULL DEFAULT clock_timestamp(), -- 上传时间
 FOREIGN KEY(application_id,applicant_id) REFERENCES claim_application(id,applicant_id),
 UNIQUE(application_id,id)
);
CREATE TABLE claim_draft ( -- 本人可见的未提交证明
 application_id uuid PRIMARY KEY, -- 所属申请
 applicant_id uuid NOT NULL, -- 草稿所有者
 statement text NOT NULL DEFAULT '' CHECK(length(statement)<=2000), -- 可继续修改的申请说明
 evidence jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(evidence)='object'), -- 尚未提交的证明引用与身份线索
 version bigint NOT NULL DEFAULT 1 CHECK(version>0), -- 独立草稿版本
 updated_at timestamptz NOT NULL DEFAULT clock_timestamp(), -- 最近保存时间
 FOREIGN KEY(application_id,applicant_id) REFERENCES claim_application(id,applicant_id)
);
ALTER TABLE claim_submission ADD COLUMN orcid text CHECK(orcid ~ '^[0-9]{4}(-[0-9]{4}){2}-[0-9]{3}[0-9X]$'),
 ADD COLUMN institution_url text CHECK(institution_url ~ '^https?://[^/[:space:]]+'),
 ADD COLUMN doi text,ADD COLUMN consent boolean NOT NULL CHECK(consent),
 ADD CHECK(num_nonnulls(orcid,institution_url)>=1);
CREATE TABLE submission_attachment ( -- 正式材料使用的附件
 application_id uuid NOT NULL, -- 所属申请
 material_version integer NOT NULL, -- 已提交的材料版本
 position_no smallint NOT NULL CHECK(position_no BETWEEN 1 AND 5), -- 此版内的附件次序
 attachment_id uuid NOT NULL, -- 仅可引用本申请的附件
 PRIMARY KEY(application_id,material_version,position_no),
 UNIQUE(application_id,material_version,attachment_id),
 FOREIGN KEY(application_id,material_version) REFERENCES claim_submission,
 FOREIGN KEY(application_id,attachment_id) REFERENCES claim_attachment(application_id,id)
);
CREATE TRIGGER attachment_locked BEFORE UPDATE ON claim_attachment FOR EACH ROW EXECUTE FUNCTION prevent_rewrite();
CREATE FUNCTION file_version_guard() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 IF NOT EXISTS (SELECT FROM claim_application WHERE id=NEW.application_id AND state IN ('draft','rejected')
 AND (state='draft' OR material_version<NEW.material_version))
 THEN RAISE EXCEPTION '已提交的材料不能增加附件' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END$$;
CREATE TRIGGER check_file_version BEFORE INSERT ON submission_attachment FOR EACH ROW EXECUTE FUNCTION file_version_guard();
CREATE TRIGGER submitted_files_locked BEFORE UPDATE OR DELETE ON submission_attachment FOR EACH ROW EXECUTE FUNCTION prevent_rewrite();
ALTER TABLE claim_application ADD CONSTRAINT rejection_length CHECK(state<>'rejected' OR length(regexp_replace(decision_reason,'^[[:space:]]+|[[:space:]]+$','','g'))>=10);
CREATE FUNCTION draft_guard() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 PERFORM FROM claim_application WHERE id=NEW.application_id AND applicant_id=NEW.applicant_id AND state IN ('draft','rejected') FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION '仅本人可以保存草稿或补交材料' USING ERRCODE='23514'; END IF;
 IF TG_TABLE_NAME='claim_draft' THEN
  IF TG_OP='UPDATE' THEN NEW.version:=OLD.version+1; END IF;
  NEW.updated_at:=clock_timestamp();
 END IF;
 RETURN NEW;
END$$;
CREATE TRIGGER draft_check BEFORE INSERT OR UPDATE ON claim_draft FOR EACH ROW EXECUTE FUNCTION draft_guard();
CREATE TRIGGER attachment_check BEFORE INSERT ON claim_attachment FOR EACH ROW EXECUTE FUNCTION draft_guard();
CREATE FUNCTION submission_guard() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 PERFORM FROM claim_application WHERE id=NEW.application_id AND applicant_id=NEW.applicant_id AND state IN ('draft','rejected') FOR UPDATE;
 IF NOT FOUND OR NEW.material_version<>(SELECT coalesce(max(material_version),0)+1 FROM claim_submission WHERE application_id=NEW.application_id)
 THEN RAISE EXCEPTION '错误的申请状态或证明版本' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END$$;
CREATE FUNCTION submission_saved() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 IF NOT EXISTS(SELECT FROM claim_application WHERE id=NEW.application_id AND material_version>=NEW.material_version)
 THEN RAISE EXCEPTION '申请未引用新材料版本' USING ERRCODE='23514'; END IF;
 RETURN NULL;
END$$;
CREATE CONSTRAINT TRIGGER submission_saved_check AFTER INSERT ON claim_submission
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION submission_saved();
CREATE TRIGGER material_guard BEFORE INSERT ON claim_submission FOR EACH ROW EXECUTE FUNCTION submission_guard();
CREATE FUNCTION clean_draft() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 IF NEW.state IN ('submitted','withdrawn') THEN DELETE FROM claim_draft WHERE application_id=NEW.id; END IF;
 RETURN NEW;
END$$;
CREATE TRIGGER draft_clear AFTER UPDATE OF state ON claim_application FOR EACH ROW EXECUTE FUNCTION clean_draft();

ALTER TABLE correction_request ADD COLUMN receipt_digest text NOT NULL UNIQUE CHECK(receipt_digest ~ '^[0-9a-f]{64}$'),
 ADD COLUMN resolution_ref uuid, ADD COLUMN updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 ADD CHECK(issue_type IN ('metadata','authorship','affiliation','privacy','ownership','other')),
 ADD CHECK(issue_type<>'ownership' OR reporter_id IS NOT NULL),
 ADD CHECK((state='accepted')=(resolution_ref IS NOT NULL));
CREATE TABLE correction_revision ( -- 纠错拟采用的修订
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), -- 修订编号
 correction_id uuid NOT NULL REFERENCES correction_request, -- 所属纠错申请
 expected_version bigint NOT NULL CHECK(expected_version>0), -- 被修订对象的预期版本
 handler_id uuid NOT NULL REFERENCES user_account, -- 拟定修订的管理人员
 changes jsonb NOT NULL CHECK(jsonb_typeof(changes)='array' AND jsonb_array_length(changes) BETWEEN 1 AND 20), -- 待核实的改动及证据
 reason text NOT NULL CHECK(btrim(reason)<>''), -- 拟采用这些改动的依据
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(), -- 创建时间
 UNIQUE(correction_id,expected_version,id)
);
ALTER TABLE correction_request ADD FOREIGN KEY(id,expected_version,resolution_ref) REFERENCES correction_revision(correction_id,expected_version,id);
CREATE TRIGGER revision_locked BEFORE UPDATE OR DELETE ON correction_revision FOR EACH ROW EXECUTE FUNCTION prevent_rewrite();
CREATE FUNCTION correction_guard() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 IF TG_OP='INSERT' THEN
  IF NEW.state<>'submitted' THEN RAISE EXCEPTION '纠错须从已提交开始' USING ERRCODE='23514'; END IF;
 ELSE
  IF (NEW.target_type,NEW.target_id,NEW.expected_version,NEW.reporter_id,NEW.receipt_digest,NEW.receipt_no) IS DISTINCT FROM
    (OLD.target_type,OLD.target_id,OLD.expected_version,OLD.reporter_id,OLD.receipt_digest,OLD.receipt_no)
    OR NOT ((OLD.state='submitted' AND NEW.state='processing') OR (OLD.state='processing' AND NEW.state IN ('accepted','rejected')))
    THEN RAISE EXCEPTION '目标或办理进度发生冲突' USING ERRCODE='23514'; END IF;
 END IF;
 NEW.updated_at:=clock_timestamp(); RETURN NEW;
END$$;
CREATE TRIGGER correction_check BEFORE INSERT OR UPDATE ON correction_request FOR EACH ROW EXECUTE FUNCTION correction_guard();
CREATE FUNCTION revision_guard() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 PERFORM FROM correction_request WHERE id=NEW.correction_id AND expected_version=NEW.expected_version AND state='processing' FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION '纠错申请或目标版本不符' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END$$;
CREATE TRIGGER revision_check BEFORE INSERT ON correction_revision FOR EACH ROW EXECUTE FUNCTION revision_guard();

-- 1 至 4 为首次投递和自动重试。人工重发只追加，保留原事件。
ALTER TABLE delivery_attempt DROP CONSTRAINT delivery_attempt_attempt_no_check,
 ADD COLUMN requested_by uuid REFERENCES user_account,
 ADD COLUMN resend_reason text,
 ADD CHECK((attempt_no BETWEEN 1 AND 4 AND requested_by IS NULL AND resend_reason IS NULL) OR
  (attempt_no>4 AND requested_by IS NOT NULL AND nullif(btrim(resend_reason),'') IS NOT NULL));
COMMENT ON COLUMN delivery_attempt.attempt_no IS '第 1 次为首次，2 至 4 为自动重试，此后只允许人工重发';
COMMENT ON COLUMN delivery_attempt.requested_by IS '发起人工重发的管理员';
COMMENT ON COLUMN delivery_attempt.resend_reason IS '申请再次投递的理由';
CREATE FUNCTION check_delivery() RETURNS trigger LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
BEGIN
 IF TG_OP='UPDATE' THEN
  IF OLD.state<>'pending' OR (OLD.event_id,OLD.channel,OLD.attempt_no,OLD.requested_by,OLD.resend_reason) IS DISTINCT FROM
   (NEW.event_id,NEW.channel,NEW.attempt_no,NEW.requested_by,NEW.resend_reason)
   THEN RAISE EXCEPTION '投递历史只允许追加' USING ERRCODE='23514'; END IF;
  RETURN NEW;
 END IF;
 PERFORM FROM notification_event WHERE id=NEW.event_id FOR UPDATE;
 IF NEW.state<>'pending' OR (NEW.attempt_no>1 AND NOT EXISTS (SELECT FROM delivery_attempt a WHERE a.event_id=NEW.event_id
   AND a.channel=NEW.channel AND a.attempt_no=NEW.attempt_no-1 AND a.state='failed'))
   OR (NEW.attempt_no>4 AND NOT EXISTS (SELECT FROM user_account WHERE id=NEW.requested_by AND enabled AND 'admin'=ANY(roles)))
   THEN RAISE EXCEPTION '渠道尚未失败或没有重发权限' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END$$;
CREATE TRIGGER require_failed_delivery BEFORE INSERT OR UPDATE ON delivery_attempt FOR EACH ROW EXECUTE FUNCTION check_delivery();
CREATE VIEW task_progress AS
 WITH entries AS (
 SELECT b.task_id,count(*) AS processed_count,
 count(*) FILTER (WHERE e.result='accepted') AS accepted_count,
 count(*) FILTER (WHERE e.result='rejected') AS rejected_count,
 count(*) FILTER (WHERE e.result='duplicate') AS duplicate_count,
 count(*) FILTER (WHERE e.result='held') AS held_count,
 count(*) FILTER (WHERE cardinality(e.warnings)>0) AS warning_count,
 count(*) FILTER (WHERE cardinality(e.errors)>0) AS error_count
 FROM processing_batch b JOIN processing_entry e ON e.batch_id=b.id GROUP BY b.task_id
 ), review AS (
 SELECT b.task_id,count(*) AS review_pending FROM processing_batch b JOIN match_candidate c ON c.batch_id=b.id
 WHERE c.decision='pending' GROUP BY b.task_id
 ), sync AS (
 SELECT b.task_id,count(*) AS sync_pending FROM processing_batch b JOIN update_record u ON u.batch_id=b.id
 JOIN index_task it ON it.update_id=u.id WHERE it.state NOT IN ('done','obsolete') GROUP BY b.task_id
 )
 SELECT t.id AS task_id,t.version,t.state,t.retry_count,t.updated_at,t.stop_requested,
 coalesce(e.processed_count,0) AS processed_count,coalesce(e.accepted_count,0) AS accepted_count,
 coalesce(e.rejected_count,0) AS rejected_count,coalesce(e.duplicate_count,0) AS duplicate_count,
 coalesce(e.held_count,0) AS held_count,coalesce(e.warning_count,0) AS warning_count,
 coalesce(e.error_count,0) AS error_count,coalesce(r.review_pending,0) AS review_pending,coalesce(s.sync_pending,0) AS sync_pending
 FROM collection_task t LEFT JOIN entries e ON e.task_id=t.id LEFT JOIN review r ON r.task_id=t.id LEFT JOIN sync s ON s.task_id=t.id;

-- 接口按版本提交控制决定，先区别管理员操作和后台续期。
CREATE FUNCTION control_task(p_task uuid,p_expected bigint,p_actor uuid,p_action text,p_request uuid)
RETURNS bigint LANGUAGE plpgsql SET search_path=scholar,pg_catalog AS $$
DECLARE x collection_task; new_version bigint;
BEGIN
 IF NOT EXISTS(SELECT FROM user_account WHERE id=p_actor AND enabled AND roles && ARRAY['admin','collector']) THEN
  RAISE EXCEPTION 'FORBIDDEN' USING ERRCODE='42501';
 END IF;
 SELECT * INTO x FROM collection_task WHERE id=p_task FOR UPDATE;
 IF NOT FOUND OR x.version IS DISTINCT FROM p_expected OR x.state IN ('success','stopped') OR x.stop_requested THEN RAISE EXCEPTION 'CONFLICT'; END IF;
 IF p_action='start' AND x.state='queued' THEN
  UPDATE collection_task SET next_run_at=least(next_run_at,clock_timestamp()) WHERE id=p_task RETURNING version INTO new_version;
 ELSIF p_action='stop' THEN
  UPDATE collection_task SET stop_requested=true,state=CASE WHEN state='running' THEN state ELSE 'stopped' END,
   finished_at=CASE WHEN state='running' THEN NULL ELSE clock_timestamp() END WHERE id=p_task RETURNING version INTO new_version;
 ELSIF p_action='retry' AND x.state='failed' AND x.retryable AND x.retry_count<3 THEN
  UPDATE collection_task SET state='retry',retry_count=retry_count+1,
   next_run_at=greatest(next_run_at,failed_at+make_interval(secs=>30*(1<<retry_count)),clock_timestamp())
   WHERE id=p_task RETURNING version INTO new_version;
 ELSE RAISE EXCEPTION 'CONFLICT'; END IF;
 INSERT INTO audit_log(request_id,object_type,object_id,operator_id,action,before_ref,after_ref,reason)
 VALUES(p_request,'collection_task',p_task,p_actor,p_action,jsonb_build_object('version',p_expected),
 jsonb_build_object('version',new_version),'管理员提交任务控制请求');
 RETURN new_version;
END$$;
REVOKE EXECUTE ON FUNCTION control_task(uuid,bigint,uuid,text,uuid) FROM PUBLIC;

COMMENT ON TABLE access_session IS '登录会话';
COMMENT ON COLUMN access_session.id IS '内部会话编号';
COMMENT ON COLUMN access_session.account_id IS '登录账号';
COMMENT ON COLUMN access_session.token_digest IS '不透明令牌的摘要';
COMMENT ON COLUMN access_session.issued_at IS '签发时间';
COMMENT ON COLUMN access_session.expires_at IS '会话失效时间';
COMMENT ON COLUMN access_session.revoked_at IS '主动退出或停用时间';
COMMENT ON TABLE request_receipt IS '写入请求与业务回执';
COMMENT ON COLUMN request_receipt.principal IS '账号编号或受保护匿名会话的标识';
COMMENT ON COLUMN request_receipt.operation IS '接口的 operationId';
COMMENT ON COLUMN request_receipt.request_key IS '本次业务意图的幂等键';
COMMENT ON COLUMN request_receipt.request_digest IS '规范请求路径和内容的摘要';
COMMENT ON COLUMN request_receipt.request_id IS '首次受理的请求编号';
COMMENT ON COLUMN request_receipt.result_code IS '已提交的 HTTP 成功状态';
COMMENT ON COLUMN request_receipt.result_ref IS '已脱敏的业务结果或受限回执引用';
COMMENT ON COLUMN request_receipt.created_at IS '登记时间';
COMMENT ON COLUMN request_receipt.completed_at IS '结果确认时间';
COMMENT ON TABLE source_config IS '不可覆盖的来源配置版本';
COMMENT ON COLUMN source_config.source_id IS '来源编号';
COMMENT ON COLUMN source_config.config_version IS '创建任务时选择的版本';
COMMENT ON COLUMN source_config.settings IS '当时的入口、许可、启用状态与频率';
COMMENT ON COLUMN source_config.saved_at IS '配置保存时间';
COMMENT ON TABLE source_import IS '获准导入的来源文件';
COMMENT ON COLUMN source_import.id IS '导入编号';
COMMENT ON COLUMN source_import.source_id IS '所属来源';
COMMENT ON COLUMN source_import.uploader_id IS '上传账号';
COMMENT ON COLUMN source_import.raw_ref IS '来源桶的私有对象名';
COMMENT ON COLUMN source_import.size_bytes IS '文件字节数';
COMMENT ON COLUMN source_import.file_kind IS '读取格式';
COMMENT ON COLUMN source_import.uploaded_at IS '上传时间';
COMMENT ON TABLE task_attempt IS '采集执行与失败历史';
COMMENT ON COLUMN task_attempt.task_id IS '所属任务';
COMMENT ON COLUMN task_attempt.retry_count IS '首次为零，重试依次增加';
COMMENT ON COLUMN task_attempt.lease_id IS '本次执行编号';
COMMENT ON COLUMN task_attempt.started_at IS '本次领取时间';
COMMENT ON COLUMN task_attempt.ended_at IS '本次结束时间';
COMMENT ON COLUMN task_attempt.start_position IS '开始时的已确认位置';
COMMENT ON COLUMN task_attempt.stage IS '最近失败阶段';
COMMENT ON COLUMN task_attempt.error_code IS '本次执行错误码';
COMMENT ON TABLE profile_source IS '学者与机构的公开出处';
COMMENT ON COLUMN profile_source.id IS '关联编号';
COMMENT ON COLUMN profile_source.scholar_id IS '已核实的学者';
COMMENT ON COLUMN profile_source.institution_id IS '已核实的机构';
COMMENT ON COLUMN profile_source.record_id IS '原件版本';
COMMENT ON COLUMN profile_source.display_allowed IS '是否允许公开出处';
COMMENT ON TABLE annual_coverage IS '年度统计覆盖依据';
COMMENT ON COLUMN annual_coverage.scope_digest IS '统计范围和规则的摘要';
COMMENT ON COLUMN annual_coverage.year IS '统计年度';
COMMENT ON COLUMN annual_coverage.data_version IS '核实时公开资料的版本';
COMMENT ON COLUMN annual_coverage.evidence_ref IS '确认已覆盖该年度的依据';
COMMENT ON COLUMN annual_coverage.verified_at IS '核实时间';
COMMENT ON TABLE claim_attachment IS '申请证明文件';
COMMENT ON COLUMN claim_attachment.id IS '私有附件编号';
COMMENT ON COLUMN claim_attachment.application_id IS '所属申请';
COMMENT ON COLUMN claim_attachment.applicant_id IS '提交人';
COMMENT ON COLUMN claim_attachment.raw_ref IS '证明桶中不可覆盖的对象名';
COMMENT ON COLUMN claim_attachment.media_type IS '校验后的媒体类型';
COMMENT ON COLUMN claim_attachment.size_bytes IS '文件字节数';
COMMENT ON COLUMN claim_attachment.uploaded_at IS '上传时间';
COMMENT ON TABLE claim_draft IS '本人可见的未提交证明';
COMMENT ON COLUMN claim_draft.application_id IS '所属申请';
COMMENT ON COLUMN claim_draft.applicant_id IS '草稿所有者';
COMMENT ON COLUMN claim_draft.statement IS '可继续修改的申请说明';
COMMENT ON COLUMN claim_draft.evidence IS '尚未提交的证明引用与身份线索';
COMMENT ON COLUMN claim_draft.version IS '独立草稿版本';
COMMENT ON COLUMN claim_draft.updated_at IS '最近保存时间';
COMMENT ON TABLE submission_attachment IS '正式材料使用的附件';
COMMENT ON COLUMN submission_attachment.application_id IS '所属申请';
COMMENT ON COLUMN submission_attachment.material_version IS '已提交的材料版本';
COMMENT ON COLUMN submission_attachment.position_no IS '此版内的附件次序';
COMMENT ON COLUMN submission_attachment.attachment_id IS '仅可引用本申请的附件';
COMMENT ON TABLE correction_revision IS '纠错拟采用的修订';
COMMENT ON COLUMN correction_revision.id IS '修订编号';
COMMENT ON COLUMN correction_revision.correction_id IS '所属纠错申请';
COMMENT ON COLUMN correction_revision.expected_version IS '被修订对象的预期版本';
COMMENT ON COLUMN correction_revision.handler_id IS '拟定修订的管理人员';
COMMENT ON COLUMN correction_revision.changes IS '待核实的改动及证据';
COMMENT ON COLUMN correction_revision.reason IS '拟采用这些改动的依据';
COMMENT ON COLUMN correction_revision.created_at IS '创建时间';
COMMENT ON COLUMN data_source.config_version IS '当前来源配置版本';
COMMENT ON COLUMN collection_task.name IS '任务显示名称';
COMMENT ON COLUMN collection_task.mode IS '全量、增量或文件导入';
COMMENT ON COLUMN collection_task.version IS '控制请求的并发版本';
COMMENT ON COLUMN collection_task.updated_at IS '最近一次任务变更';
COMMENT ON COLUMN collection_task.scheduled_at IS '首次计划时间';
COMMENT ON COLUMN collection_task.previous_task_id IS '被重新运行的已结束任务';
COMMENT ON COLUMN collection_task.import_id IS '所属来源的导入文件';
COMMENT ON COLUMN collection_task.failure_stage IS '最近错误所在步骤';
COMMENT ON COLUMN collection_task.error_code IS '最近业务错误码';
COMMENT ON COLUMN collection_task.failed_at IS '最近错误时间';
COMMENT ON COLUMN collection_task.retryable IS '最近错误是否允许重试';
COMMENT ON COLUMN collection_task.failed_batch_id IS '已保存但同步失败的批次';
COMMENT ON COLUMN scholar_portal.display_text IS '主页说明';
COMMENT ON COLUMN scholar_portal.updated_at IS '主页最近变更时间';
COMMENT ON COLUMN portal_item.display_text IS '本项在当前门户的说明';
COMMENT ON COLUMN achievement.abstract IS '允许使用的摘要';
COMMENT ON COLUMN achievement.keywords IS '原件中的关键词';
COMMENT ON COLUMN source_record.published_on IS '来源公布日期';
COMMENT ON COLUMN source_record.verified_at IS '最近人工核实时间';
COMMENT ON COLUMN research_project.start_year IS '仅提供年度时的立项年';
COMMENT ON COLUMN research_project.end_year IS '仅提供年度时的结题年';
COMMENT ON COLUMN claim_submission.orcid IS '申请人提交的规范编号';
COMMENT ON COLUMN claim_submission.institution_url IS '可核实的机构个人主页';
COMMENT ON COLUMN claim_submission.doi IS '辅助举证的代表作编号';
COMMENT ON COLUMN claim_submission.consent IS '本次提交的真实性确认';
COMMENT ON COLUMN correction_request.receipt_digest IS '私密回执凭据的摘要';
COMMENT ON COLUMN correction_request.resolution_ref IS '已采纳的修订';
COMMENT ON COLUMN correction_request.updated_at IS '最近办理时间';
COMMIT;
