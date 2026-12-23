import requests,time,json,sys,uuid
from pathlib import Path
s=requests.Session();s.trust_env=False
base='http://127.0.0.1:59246/'
def api(method,path,body=None):
 r=s.request(method,base+path,json=body,timeout=10)
 if not r.ok:raise RuntimeError(r.text[:600])
 return r.json()
for i in range(100):
 try:r=api('GET','');break
 except requests.ConnectionError:time.sleep(1)
else:raise RuntimeError('server did not start')
if r['cluster_name']!='scholar-db-local':raise RuntimeError('仅限独立的本地测试集群')
print(r['version']['number'])
read=lambda n:json.loads((Path(__file__).resolve().parents[1]/'css'/(n+'.json')).read_text(encoding='utf8'))
for t in ['achievement','institution','scholar']:
 idx='test-'+t+'-'+uuid.uuid4().hex[:6]
 m=read(t)
 assert api('PUT',idx,m)['acknowledged']
 settings=api('GET',idx+'/_settings')[idx]['settings']['index']
 assert settings['number_of_shards']=='1' and settings['number_of_replicas']=='0'
 d={t+'_id':'one','review_status':'reviewed','visibility':'public','record_version':1,'year':2025,'institution_ids':['i'],'domain_ids':['a','b']}
 if t=='achievement':d.update(type='paper',title='学术成果检索研究',identifiers=['10.1234/alpha'])
 else:d.update(name='研究中心')
 api('PUT',idx+'/_doc/one',d)
 d[t+'_id']='hidden';d['visibility']='private'
 api('PUT',idx+'/_doc/hidden?refresh=true',d)
 q=read('search-example' if t=='achievement' else t+'-query')
 hits=api('POST',idx+'/_search',q)
 assert hits['hits']['total']['value']==1 and hits['hits']['hits'][0]['_id']=='one'
 if t=='achievement':
  assert len(hits['aggregations']['by_domain']['buckets'])==2
  for facet in hits['aggregations'].values():assert facet['buckets'][0]['doc_count']==1
  q['query']['bool']['should'][0]['multi_match']['query']='unmatched'
  assert api('POST',idx+'/_search',q)['hits']['total']['value']==1
  print([v['token'] for v in api('POST',idx+'/_analyze',{'field':'title','text':'学术成果 C++ Graph'})['tokens']])
 print(t,'PASS')
