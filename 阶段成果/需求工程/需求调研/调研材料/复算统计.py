from pathlib import Path
import csv,re,collections,json
from decimal import Decimal,ROUND_HALF_UP
base=Path(__file__).resolve().parent
raw=next(base.glob('12-*.csv'))
data=list(csv.DictReader(raw.open(encoding='utf-8-sig')))
def emit(name,head,rows):
    with (base/name).open('w',encoding='utf-8-sig',newline='') as fp:
        w=csv.writer(fp);w.writerow(head);w.writerows(rows)
def pct(x,n): return str((Decimal(100*x)/n).quantize(Decimal('.1'),rounding=ROUND_HALF_UP))+'%' if n else '无适用记录'
N=len(data)
assert N==len({x['respondent_id'] for x in data})==116
qmap={'respondent_id':0,'identity':1,'research_years':2,'research_field':3,'role':4,'lookup_frequency':6}
def qnum(k):return int(re.match(r'q(\d+)',k)[1]) if k.startswith('q') else qmap[k]
qtext={int(i):s.strip() for i,s in re.findall(r'^(\d+)\.(.+?)\s*\[.*?\]',next(base.glob('01-*.txt')).read_text(encoding='utf-8-sig'),re.M)}
qtext[0]='匿名答卷编号'
q11='关键词检索 领域浏览 组合筛选 个人门户 认领审核 纠错 统计 合作网络 热点 推荐'.split()
d=[];summary=[];long=[];issues=[]
def role(x):return {'普通用户':'浏览和检索信息的普通用户','E':'可能承担以上多种角色'}.get(x['role'],x['role'])
for k in data[0]:
    q=qnum(k)
    label=qtext[q]
    typ='单项';note='按原值计数'
    if q==0:typ='编号';note='只用于联结答卷'
    if q==4:note='普通用户并入选项 A，E 并入多种角色'
    if q in [5,8,10,12,13,15,16,18,19,22,24]:typ='多选或整理后条目';note='英文分号分隔，同份同项计一次'
    if q==15:note='合并 ORCID 选项中的空格差异，同份同项计一次'
    if q==5:note='含 Q7 渠道，整列仅保留原值，不用于推断两题频率'
    if q in [9,11]:typ='1 至 5 分'
    if q==11:label=q11.pop(0)
    if q==20:typ='排序';note='原始排序长短不一，统一比较前三位，首选取第一位'
    if q in [23,25]:typ='主题句';note='只作定性参考'
    values=[x[k] for x in data if x[k].strip()]
    d.append([k,'Q'+str(q) if q else '',label,typ,len(values),note])
    if q in [0,5,23,25] or k=='q20_innovation_rank':continue
    co=collections.Counter()
    for x in data:
        v=role(x) if q==4 else x[k]
        for it in dict.fromkeys(z.strip().replace("通过ORCID等","通过 ORCID 等") for z in v.split(';') if z.strip()):
            co[it]+=1
            if ';' in v or typ.startswith('多选') or q==20:long.append([x['respondent_id'],k,it])
    for opt,c in co.most_common():summary.append([k,opt,c,len(values),pct(c,len(values))])
    if q in (9,11):summary.append([k,'均分','','',str((sum(map(Decimal,values))/len(values)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))])
for x in data:
    if x['q20_innovation_rank'].split('>')[:3]!=[x[f'q20_top{i}'] for i in [1,2,3]]:issues.append(x['respondent_id'])
assert not issues,issues
emit('14-答卷列说明.csv',['列名','题号','含义','类型','有值行数','说明'],d)
emit('18-多选与排序明细.csv',['答卷编号','题目列名','选项'],long)
groups=[]
for label,key in [('全体',lambda x:'全部'),('Q4',role),('Q1',lambda x:x['identity'])]:
    for name in dict.fromkeys(key(x) for x in data):
        g=[x for x in data if key(x)==name];n=len(g)
        applicable=sum('不适用' not in x['q14_claim_willingness'] for x in g)
        yes=sum(x['q14_claim_willingness'].startswith('愿意') for x in g)
        groups.append([label,name,n,n-applicable,applicable,yes,pct(yes,n),pct(yes,applicable),sum('成果分散' in x['q8_pain_points'] for x in g),sum(int(x['q9_accuracy_importance'])>=4 for x in g)])
emit('认领意愿分组.csv',['分组题目','组别','总数','不适用','适用','愿意','占全组','占适用者','成果分散','准确性4或5分'],groups)
for key,val in [('愿意占全部',N),('愿意占适用者',groups[0][4])]:summary.append(['Q14',key,groups[0][5],val,pct(groups[0][5],val)])
emit('13-问卷统计摘要.csv',['列名','选项或指标','份数','分母','比例或均分'],summary)
print(groups)
print([r for r in summary if r[1]=='均分' or r[0] in ['q10_features','q15_verification','q12_filters']])
print('Q23-25',[(k,sum(bool(x[k]) for x in data)) for k in list(data[0])[-3:]])




