"""用 Python 3.9 或更新版本检查交付物。仅校验材料与样例，不向平台发请求。"""
from pathlib import Path
from decimal import Decimal
import csv, json, re, shutil, subprocess, sys, tempfile, zipfile
from xml.etree import ElementTree as ET

root = Path(__file__).resolve().parent
survey, model, analysis = [root / d for d in ('需求调研','需求建模','需求分析')]
materials = survey / '调研材料'

def read(path):
    return path.read_text(encoding='utf-8-sig')

def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as source:
        return list(csv.reader(source))

def check(condition, message):
    if not condition:
        raise ValueError(message)

answers = rows(next(materials.glob('12-*.csv')))
data = [dict(zip(answers[0], row)) for row in answers[1:]]
check(len(data)==len({r['respondent_id'] for r in data})==116,'答卷编号或数量不符')
check(all(len(row)==len(answers[0]) for row in answers),'答卷列数不符')
q14 = [r['q14_claim_willingness'] for r in data]
check((sum(x.startswith('愿意') for x in q14),sum('不适用' not in x for x in q14))==(61,85),'认领人数')
check(sum('ORCID' in r['q15_verification'] for r in data)==41,'ORCID 选项')
check(sum('合作网络' in r['q20_top1'] for r in data)==54,'合作网络首选')
check(sum(len(r['q20_innovation_rank'].split('>'))==3 for r in data)==58,'三位排序')
check(sum(len(r['q20_innovation_rank'].split('>'))==5 for r in data)==58,'五位排序')
check(sum('成果分散' in r['q8_pain_points'] for r in data)==87,'检索问题')
for line in read(next(materials.glob('02-*.jsonl'))).splitlines():
    if line.strip():
        json.loads(line)
with tempfile.TemporaryDirectory() as folder:
    temp = Path(folder)
    for name in ('01-*.txt','12-*.csv','复算统计.py'):
        shutil.copy2(next(materials.glob(name)), temp)
    subprocess.run([sys.executable,'-X','utf8',str(temp/'复算统计.py')], check=True,stdout=subprocess.PIPE)
    for name in ('13-*.csv','14-*.csv','18-*.csv','认领意愿分组.csv'):
        p = next(materials.glob(name))
        check(rows(p)==rows(temp/p.name),p.name+' 与复算结果不同')
print('116 份答卷和四份派生统计表一致。')

trace = rows(next(materials.glob('08-*.csv')))[1:]
def ids(n):
    return {f'{i:02}' for i in range(1,n+1)}
check(len(trace)==7 and {r[0] for r in trace}=={'R-'+n for n in ids(7)},'需求编号')
texts=[]
for file,cols in [(survey/'需求调研报告.md',[0,1,2,3]),(model/'SRS.md',[0,1,2,3,4]),(model/'SPEC.md',[0,1,4,7]),(analysis/'需求分析报告.md',[0,1,3,5,6])]:
    doc=read(file)
    texts.append(doc)
    for row in trace:
        check('| '+' | '.join(row[i] for i in cols)+' |' in doc, file.name+' 对照表 '+row[0])
    for figure in re.findall(r'!\[.*?\]\(([^)]+)\)',doc):
        check((file.parent/figure).is_file(),figure)
    check(file.with_suffix('.pdf').read_bytes().startswith(b'%PDF'),file.name+' PDF')
    tex=read(file.with_suffix('.tex'))
    for image in re.findall(r'\\includegraphics\[.*?\]\{(.*?)\}',tex):
        check((file.parent/image).is_file(),image)
for col,num in [(3,9),(4,7),(7,30)]:
    check({v for row in trace for v in row[col].split('、')}==ids(num),'追踪表第 '+str(col+1)+' 列覆盖不足')
check(re.findall(r'^\| T-(\d\d) \|',texts[2],re.M)==sorted(ids(30)),'验收场景不完整')
check(set(re.findall(r'UC-(\d\d)',texts[1]))==ids(9),'用例')
check(set(re.findall(r'NFR-(\d\d)',texts[1]))==ids(8),'非功能需求')
check(set(re.findall(r'MOD-(\d\d)',texts[2]))==ids(7),'模块')
objects=rows(analysis/'业务对象与约束.csv')[1:]
check(len(objects)==26,'对象数量')
details='\n'.join(read(p) for p in analysis.glob('G1?-*.puml'))
for code,cn,en,attrs,operations,usage,rule in objects:
    check('| '+code+' | '+cn+' | '+usage+' |' in texts[3],code)
    check(en in details and all(k in details for k in (attrs+';'+operations).split(';')),en)
check('C6 "0..*" -- "0..1" C7' in details,'参与记录的确认人数')
for group,count in [(model,4),(analysis,7)]:
    graphs=list(group.glob('*.puml'))
    check(len(graphs)==count,group.name+'图数')
    for g in graphs:
        check(g.with_suffix('.png').read_bytes().startswith(b'\x89PNG'),g.name)
        svg=g.with_suffix('.svg')
        check(ET.parse(svg).getroot().tag.endswith('svg') and 'Syntax Error' not in read(svg),g.name)
print('四份报告中的需求对应关系、26 个对象、11 张正式图和 30 项验收场景已核对。')

for file,n in [(survey/'需求调研.pptx',5),(model/'需求建模.pptx',6),(analysis/'需求分析.pptx',6),(analysis/'需求分析报告.docx',0)]:
    with zipfile.ZipFile(file) as archive:
        check(archive.testzip() is None,file.name)
        names=archive.namelist()
        for name in names:
            if name.endswith(('.xml','.rels')):
                ET.fromstring(archive.read(name))
        if n:
            check(sum(bool(re.fullmatch(r'ppt/slides/slide\d+\.xml',name)) for name in names)==n,file.name)
            for i in range(1,n+1):
                check('Sources' in archive.read(f'ppt/notesSlides/notesSlide{i}.xml').decode(),file.name+' 讲稿')
        else:
            check(sum(x.startswith('word/media/') for x in names)==7,'Word 插图')
            check(all(r[0] in archive.read('word/document.xml').decode() for r in objects),'Word 中的对象')
print('Word 报告和三份演示共 17 页幻灯片的文件结构完整。')

for key,features in [('score',[1,1,0,1,0]),('author_score',[1,1,0,0.5,1])]:
    formula=re.search('^'+chr(96)+key+r' = (.+?)'+chr(96),texts[2],re.M).group(1)
    weights=list(map(Decimal,re.findall(r'(\d\.\d+) \*',formula)))
    check(len(weights)==5 and sum(weights)==1,key+' 权重')
    check(sum(w*Decimal(str(v)) for w,v in zip(weights,features))==Decimal('0.75'),key+' 样例')
print('成果匹配和人员匹配的两组示例得分均为 0.75。')
