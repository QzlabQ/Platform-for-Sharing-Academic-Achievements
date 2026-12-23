-- 对成果候选按原位置翻页。传入的数组由应用在同一读取快照中按原查询条件重新核实。
-- p_matching 仅传当前仍满足筛选条件的编号，不能直接使用客户端数据。
BEGIN;
SET LOCAL search_path=scholar,pg_catalog;
CREATE FUNCTION verify_work_page(p_snapshot uuid,p_query_hash text,p_page integer,p_matching uuid[])
RETURNS jsonb LANGUAGE plpgsql STABLE SET search_path=scholar,pg_catalog AS $$
DECLARE snap search_snapshot; response jsonb;
BEGIN
 SELECT * INTO snap FROM search_snapshot
  WHERE id=p_snapshot AND query_hash=p_query_hash AND expires_at>statement_timestamp() AND entity_type='achievement';
 IF NOT FOUND THEN RAISE EXCEPTION 'CONFLICT'; END IF;
 IF p_page IS NULL OR p_page<1 OR p_matching IS NULL THEN RAISE EXCEPTION 'INVALID_INPUT'; END IF;
 WITH visible AS MATERIALIZED (
    SELECT w.id,w.title,w.type,w.year,seq.pos
    FROM unnest(snap.candidate_ids) WITH ORDINALITY seq(id,pos)
    JOIN public_work w ON w.id=seq.id
    WHERE w.id=ANY(p_matching)
 ), bucket AS (
    SELECT type,count(*) AS qty FROM visible GROUP BY type
 ), years AS (
    SELECT coalesce(year::text,'unknown') AS k,count(*) AS qty FROM visible GROUP BY year
 ), orgs AS (
    SELECT i.id,i.name,count(DISTINCT v.id) AS qty FROM visible v JOIN achievement_institution ai ON ai.achievement_id=v.id
    JOIN institution i ON i.id=ai.institution_id WHERE i.is_public GROUP BY i.id
 ), fields AS (
    SELECT d.id,d.name,count(DISTINCT v.id) AS qty FROM visible v JOIN domain_assignment a ON a.achievement_id=v.id
    JOIN domain d ON d.id=a.domain_id WHERE d.enabled GROUP BY d.id
 )
 SELECT jsonb_build_object(
   'page',p_page,'page_size',snap.page_size,'total',count(*),
   'has_next',coalesce(bool_or(pos>p_page::bigint*snap.page_size),false),
   'visibility_changed',coalesce(array_agg(id ORDER BY pos),'{}'::uuid[])<>snap.visible_ids,
   'items',coalesce(jsonb_agg(jsonb_build_object('id',id,'title',title,'year',year,'type',type) ORDER BY pos)
     FILTER(WHERE pos>(p_page::bigint-1)*snap.page_size AND pos<=p_page::bigint*snap.page_size),'[]'::jsonb),
   'entity_type','achievement',
   'facets',jsonb_build_object(
     'type',coalesce((SELECT jsonb_agg(jsonb_build_object('key',type,'label',CASE type WHEN 'paper' THEN '论文' WHEN 'patent' THEN '专利' WHEN 'project' THEN '科研项目' ELSE '获奖' END,'count',qty) ORDER BY type) FROM bucket),'[]'::jsonb),
     'year',coalesce((SELECT jsonb_agg(jsonb_build_object('key',k,'label',CASE WHEN k='unknown' THEN '未知年份' ELSE k END,'count',qty) ORDER BY k) FROM years),'[]'::jsonb),
     'institution_id',coalesce((SELECT jsonb_agg(jsonb_build_object('key',id,'label',name,'count',qty) ORDER BY id) FROM orgs),'[]'::jsonb),
     'domain_id',coalesce((SELECT jsonb_agg(jsonb_build_object('key',id,'label',name,'count',qty) ORDER BY id) FROM fields),'[]'::jsonb)),
   'snapshot_token',snap.id,'index_version',snap.index_version,'updated_at',statement_timestamp()
 ) INTO response FROM visible;
 RETURN response;
END$$;
REVOKE EXECUTE ON FUNCTION verify_work_page(uuid,text,integer,uuid[]) FROM PUBLIC;
COMMIT;
