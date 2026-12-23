-- 仅在已执行 01、02、03 的空白测试库运行。执行计划与样本取决于数据库版本和统计信息。
BEGIN;
SET LOCAL search_path=scholar,pg_catalog;
SET LOCAL plpgsql.check_asserts=on;
SELECT set_config('sf.system_actor','sample-generator',true),
       set_config('sf.request_id',gen_random_uuid()::text,true),
       set_config('sf.reason','仅用于查询计划验证',true);
INSERT INTO data_source(id,source_name,endpoint,license_note) VALUES
 ('10000000-0000-0000-0000-000000000001','测试书目','https://example.org/works','模拟资料');
CREATE TEMP TABLE demo ON COMMIT DROP AS
 SELECT n,gen_random_uuid() AS id,gen_random_uuid() AS rid,
   CASE WHEN n%10=0 THEN 'project' ELSE 'paper' END AS kind FROM generate_series(1,10000) n;
INSERT INTO source_record(id,source_id,source_record_id,source_url,collected_at,last_seen_at,license_note,raw_ref,digest)
 SELECT rid,'10000000-0000-0000-0000-000000000001',n::text,'https://example.org/item/'||n,
 '2025-07-01 00:00+00','2025-07-01 00:00+00','模拟资料','demo/'||n,lpad(to_hex(n),64,'0') FROM demo;
INSERT INTO achievement(id,type,title,title_normalized,year,primary_source_id,review_status,visibility)
 SELECT id,kind,'样例成果'||n,'样例成果'||n,2010+n%16,rid,'reviewed','public' FROM demo;
INSERT INTO achievement_source SELECT rid,id FROM demo;
INSERT INTO paper(achievement_id,doi) SELECT id,'10.1234/sample.'||n FROM demo WHERE kind='paper';
INSERT INTO research_project(achievement_id,funder,approval_no) SELECT id,'测试机构',n::text FROM demo WHERE kind='project';
SET CONSTRAINTS ALL IMMEDIATE;
ANALYZE achievement;
ANALYZE paper;
DO $$
BEGIN
 ASSERT (SELECT count(*)=10000 FROM public_work);
 ASSERT (SELECT count(*)=9000 FROM paper);
 ASSERT (SELECT count(*)=1000 FROM research_project);
 ASSERT (SELECT count(*)=10000 FROM index_task);
END$$;
EXPLAIN (ANALYZE,BUFFERS,FORMAT TEXT)
 SELECT id,title,year FROM public_work WHERE type='project'
 ORDER BY year DESC NULLS LAST,id LIMIT 20;
EXPLAIN (ANALYZE,BUFFERS,FORMAT TEXT)
 SELECT achievement_id FROM paper WHERE doi='10.1234/sample.9751';
ROLLBACK;
