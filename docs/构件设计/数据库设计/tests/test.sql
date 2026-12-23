-- 仅在隔离的空白测试库运行。成功和异常均不应保留样例。
BEGIN;
SET LOCAL search_path=scholar,pg_catalog;
SET LOCAL plpgsql.check_asserts=on;
DO $$
DECLARE
 a uuid:=gen_random_uuid(); b uuid:=gen_random_uuid(); c uuid:=gen_random_uuid();
 org uuid:=gen_random_uuid(); org2 uuid:=gen_random_uuid(); d uuid:=gen_random_uuid(); e uuid:=gen_random_uuid();
 u uuid:=gen_random_uuid(); v uuid:=gen_random_uuid(); admin_id uuid:=gen_random_uuid();
 p uuid:=gen_random_uuid(); q uuid:=gen_random_uuid(); claim uuid; rec uuid; w uuid; works uuid[]:='{}';
 src uuid:=gen_random_uuid(); req uuid:=gen_random_uuid(); t uuid:=gen_random_uuid(); lease uuid:=gen_random_uuid();
 batch uuid:=gen_random_uuid(); snap uuid; answer jsonb; prev bigint; k text; n integer;
BEGIN
 INSERT INTO user_account(id,login_name,credential_ref,roles) VALUES
  (u,'author1','sample','{researcher}'),(v,'author2','sample','{researcher}'),(admin_id,'administrator','sample','{admin}');
 INSERT INTO scholar(id,name,is_public) VALUES (a,'张三',true),(b,'李四',true),(c,'张三',true);
 INSERT INTO institution(id,name,is_public) VALUES(org,'甲校',true),(org2,'乙校',true);
 INSERT INTO affiliation(scholar_id,institution_id,evidence_ref) VALUES(a,org,'任职1'),(a,org2,'任职2');
 INSERT INTO domain(id,name,code) VALUES(d,'信息科学','A'),(e,'视觉计算','B');
 UPDATE domain SET parent_id=d WHERE id=e;
 BEGIN UPDATE domain SET parent_id=e WHERE id=d;
  RAISE EXCEPTION '未拦住领域循环'; EXCEPTION WHEN check_violation THEN NULL; END;
 INSERT INTO data_source(id,source_name,endpoint,license_note,verified_at,enabled)
 VALUES(src,'本地样例','https://example.org','测试专用',now(),true);
 INSERT INTO collection_task(id,source_id,config_version,request_key,name,mode,scope) VALUES(t,src,'1','demo','示例任务','full','{"year_from":2020}');
 UPDATE collection_task SET state='running',lease_id=lease,lease_until=now()+interval '1 hour',started_at=now() WHERE id=t;
 INSERT INTO processing_batch(id,task_id,source_id,batch_no,next_position) VALUES(batch,t,src,1,'next-page');
 PERFORM set_config('sf.actor_id',admin_id::text,true),set_config('sf.reason','导入样例',true),
   set_config('sf.request_id',req::text,true),set_config('sf.batch_id',batch::text,true);
 FOR n IN 1..5 LOOP
  k:=(ARRAY['paper','paper','project','patent','award'])[n];
  w:=gen_random_uuid();rec:=gen_random_uuid();works:=array_append(works,w);
  INSERT INTO source_record(id,source_id,source_record_id,source_url,collected_at,last_seen_at,license_note,raw_ref,digest)
   VALUES(rec,src,NULL,'https://example.org/item',now(),now(),'测试','obj/'||n,lpad(n::text,64,'0'));
  INSERT INTO processing_entry(batch_id,row_no,source_id,record_id,raw_ref,result,rule_version)
   VALUES(batch,n,src,rec,'obj/'||n,'accepted','v1');
  INSERT INTO achievement(id,type,title,title_normalized,year,primary_source_id,review_status,visibility)
   VALUES(w,k,'示例'||n,'示例'||n,2024,rec,'reviewed','public');
  INSERT INTO achievement_source VALUES(rec,w);
  CASE k
   WHEN 'paper' THEN INSERT INTO paper(achievement_id,doi) VALUES(w,'10.1234/demo'||n);
   WHEN 'patent' THEN INSERT INTO patent(achievement_id,country_code,application_no) VALUES(w,'CN','001');
   WHEN 'project' THEN INSERT INTO research_project(achievement_id,funder,approval_no) VALUES(w,'研究基金','001');
   WHEN 'award' THEN INSERT INTO award(achievement_id,issuer,award_year,award_no) VALUES(w,'学会',2024,'001');
  END CASE;
 END LOOP;
 SET CONSTRAINTS ALL IMMEDIATE;
 ASSERT (SELECT accepted=5 FROM batch_summary WHERE batch_id=batch);
 BEGIN INSERT INTO source_record(source_id,source_url,collected_at,last_seen_at,license_note,raw_ref,digest)
   SELECT source_id,source_url,collected_at,last_seen_at,license_note,raw_ref,digest FROM source_record WHERE id=rec;
   RAISE EXCEPTION '无编号重放未拒绝'; EXCEPTION WHEN unique_violation THEN NULL; END;
 BEGIN INSERT INTO patent(achievement_id,country_code) VALUES(works[1],'CN');
   RAISE EXCEPTION '详情类型错误'; EXCEPTION WHEN foreign_key_violation THEN NULL; END;
 BEGIN DELETE FROM paper WHERE achievement_id=works[1];RAISE EXCEPTION '允许删除唯一详情'; EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN UPDATE paper SET doi='10.1234/demo1' WHERE achievement_id=works[2];RAISE EXCEPTION 'DOI 重复'; EXCEPTION WHEN unique_violation THEN NULL; END;
 INSERT INTO domain_assignment(achievement_id,domain_id,is_primary,reviewer_id,evidence) VALUES(works[1],d,true,admin_id,'题名');
 UPDATE achievement SET classified=true,record_version=2 WHERE id=works[1];
 BEGIN INSERT INTO domain_assignment(achievement_id,domain_id,is_primary,reviewer_id,evidence) VALUES(works[1],e,true,admin_id,'正文');
   RAISE EXCEPTION '允许两个主领域'; EXCEPTION WHEN unique_violation THEN NULL; END;
 BEGIN DELETE FROM domain_assignment WHERE achievement_id=works[1]; RAISE EXCEPTION '已归类但缺少主领域'; EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN PERFORM confirm_batch(t,gen_random_uuid(),batch,NULL);
   RAISE EXCEPTION '旧执行权未拒绝'; EXCEPTION WHEN raise_exception THEN IF SQLERRM<>'CONFLICT' THEN RAISE; END IF; END;
 ASSERT (SELECT checkpoint IS NULL FROM collection_task WHERE id=t);
 PERFORM confirm_batch(t,lease,batch,NULL);
 BEGIN UPDATE collection_task SET state='success',finished_at=now(),lease_id=NULL,lease_until=NULL WHERE id=t;
   RAISE EXCEPTION '同步前报成功'; EXCEPTION WHEN check_violation THEN NULL; END;
 UPDATE index_task SET state='done' WHERE update_id IN (SELECT id FROM update_record WHERE batch_id=batch);
 UPDATE collection_task SET state='success',finished_at=now(),lease_id=NULL,lease_until=NULL WHERE id=t;
 RAISE NOTICE 'PASS 采集恢复、重放、分类、四类成果与类型约束';
 INSERT INTO contribution(achievement_id,raw_name,position_no,scholar_id,confirmed) VALUES
 (works[1],'张三',1,a,true),(works[1],'李四',2,b,true),(works[1],'张三',3,c,true),
 (works[1],'王五',4,NULL,false),(works[2],'张三',1,a,true),(works[2],'李四',2,b,true);
 INSERT INTO achievement_institution VALUES(works[1],org),(works[1],org2);
 ASSERT (SELECT count(*)=3 AND sum(weight)=4 FROM collaboration);
 ASSERT (SELECT count(*)=2 AND min(place)=1 AND max(place)=1 FROM institution_ranking);
 INSERT INTO scholar_portal(id,scholar_id) VALUES(p,a),(q,b);
 INSERT INTO portal_item(portal_id,achievement_id,visibility) VALUES(p,works[1],'public'),(q,works[1],'public');
 FOR n IN 1..3 LOOP
   claim:=gen_random_uuid();
   INSERT INTO claim_application(id,portal_id,applicant_id,statement) VALUES(claim,CASE WHEN n=1 THEN p ELSE q END,CASE WHEN n=1 THEN u ELSE v END,'共同论文');
   INSERT INTO claim_submission SELECT claim,applicant_id,1,claim::text,'共同论文',ARRAY['https://example.org/person'],now(),NULL,'https://example.org/person','10.1234/demo1',true FROM claim_application WHERE id=claim;
   UPDATE claim_application SET state='submitted',version=2 WHERE id=claim;
   UPDATE claim_application SET state='verifying',version=3 WHERE id=claim;
   UPDATE claim_application SET state='reviewing',version=4 WHERE id=claim;
   IF n=2 THEN
    PERFORM decide_claim(claim,4,v,'withdrawn','本人撤回',req);
    BEGIN PERFORM decide_claim(claim,4,admin_id,'approved','过期批准',req);
     RAISE EXCEPTION '旧决定未拒绝'; EXCEPTION WHEN raise_exception THEN IF SQLERRM<>'CONFLICT' THEN RAISE; END IF; END;
   ELSE
    BEGIN PERFORM decide_claim(claim,4,admin_id,'approved','',req);
     RAISE EXCEPTION '空理由未回滚'; EXCEPTION WHEN check_violation THEN NULL; END;
    ASSERT (SELECT owner_id IS NULL FROM scholar_portal WHERE id=CASE WHEN n=1 THEN p ELSE q END);
    PERFORM decide_claim(claim,4,admin_id,'approved','材料已核实',req);
   END IF;
 END LOOP;
 ASSERT (SELECT count(*)=2 FROM scholar_portal WHERE owner_id IN (u,v));
 ASSERT (SELECT count(*)=3 FROM notification_event WHERE recipient_id IN (u,v));
 UPDATE portal_item SET visibility='private' WHERE portal_id=p;
 ASSERT (SELECT count(*)=1 FROM public_portal_item);
 INSERT INTO search_snapshot(entity_type,query_hash,page_size,index_version,candidate_ids,visible_ids)
 VALUES('achievement','test-filter',2,'v1',works,works) RETURNING id INTO snap;
 SELECT version INTO prev FROM cache_epoch WHERE namespace='public';
 UPDATE achievement SET visibility='private',record_version=3 WHERE id=works[1];
 ASSERT (SELECT version>prev FROM cache_epoch WHERE namespace='public');
 ASSERT NOT EXISTS(SELECT FROM public_portal_item);
 ASSERT (SELECT count(*)=1 AND max(weight)=1 FROM collaboration);
 ASSERT EXISTS(SELECT FROM update_record r JOIN index_task it ON it.update_id=r.id
  WHERE entity_id=works[1] AND to_version=3 AND action='remove');
 BEGIN DELETE FROM audit_log WHERE request_id=req; RAISE EXCEPTION '操作记录可删除'; EXCEPTION WHEN check_violation THEN NULL; END;
 UPDATE achievement SET visibility='private',record_version=2 WHERE id=works[5];
 answer:=verify_work_page(snap,'test-filter',1,works);
 ASSERT answer->>'total'='3' AND answer->>'has_next'='true' AND answer->>'visibility_changed'='true';
 ASSERT jsonb_array_length(answer->'items')=1 AND answer#>>'{items,0,id}'=works[2]::text;
 answer:=verify_work_page(snap,'test-filter',2,works);
 ASSERT jsonb_array_length(answer->'items')=2 AND answer->>'has_next'='false';
 ASSERT answer#>'{facets,type}' @> '[{"key":"paper","count":1}]'::jsonb;
 -- 验证错误的跨类型合并和未经复核的候选即使存在也不能改变正式归属。
 INSERT INTO match_candidate(id,entity_type,left_id,right_id,evidence_level,evidence_ref,algorithm_version)
 VALUES(req,'achievement',works[2],works[5],'manual','sample','v1');
 BEGIN
  INSERT INTO merge_event(candidate_id,master_id,absorbed_id,decision_log_id,before_ref,provenance,algorithm_version)
    SELECT req,works[2],works[5],id,'private/demo','{}','v1' FROM audit_log WHERE object_id=works[5] LIMIT 1;
  RAISE EXCEPTION '未复核的候选被合并';
 EXCEPTION WHEN check_violation THEN NULL; END;
 UPDATE match_candidate SET decision='accepted',reviewer_id=admin_id WHERE id=req;
 BEGIN
  INSERT INTO merge_event(candidate_id,master_id,absorbed_id,decision_log_id,before_ref,provenance,algorithm_version)
    SELECT req,works[2],works[5],id,'private/demo','{}','v1' FROM audit_log WHERE object_id=works[5] LIMIT 1;
  RAISE EXCEPTION '论文与获奖被合并';
 EXCEPTION WHEN check_violation THEN NULL; END;
 RAISE NOTICE 'PASS 旧查询凭据与当前可见范围、分面和页码';
 RAISE NOTICE 'PASS 共同作者、门户认领、撤回竞态、失败回滚、公开与缓存版本';
END$$;
ROLLBACK;
