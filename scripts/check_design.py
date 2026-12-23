"""在项目根目录运行 python scripts/check_design.py。只读取本地文件。"""
import csv
from pathlib import Path
import re
from urllib.parse import unquote
from xml.etree import ElementTree
import yaml

scripts = Path(__file__).resolve().parent
root = scripts.parent / "docs"
if not root.is_dir():
    raise FileNotFoundError(f"找不到项目文档目录 {root}")
db = root / "构件设计/数据库设计"
api = root / "构件设计/接口设计"

def read(path):
    return path.read_text(encoding="utf-8-sig")

def rows(name):
    with (db / (name + ".csv")).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.reader(file))[1:]

def require(ok, message):
    if not ok:
        raise ValueError(message)

definition = yaml.safe_load(read(api / "openapi.yaml"))
schemas = definition["components"]["schemas"]
operations = {}
for path, routes in definition["paths"].items():
    for method, operation in routes.items():
        name = operation["operationId"]
        require(name not in operations, f"重复操作 {name}")
        successes = [c for c in operation["responses"] if c.startswith("2")]
        require(len(successes) == 1, f"请核对成功状态 {name}")
        operations[name] = (method.upper(),path,operation["x-use-case"],operation["x-access"],successes[0])
catalog = {}
for line in read(api / "接口清单.md").splitlines():
    if line.startswith("| UC-"):
        uc, route, name, _, role, status = [x.strip().strip("`") for x in line.strip("|").split("|")]
        require(name not in catalog, f"清单重复 {name}")
        catalog[name] = (*route.split(),uc,role,status.split()[0])
require(catalog == operations, "操作、路径、用例、权限或状态与清单不同")
require({v[2] for v in operations.values()} == set(re.findall(r"^### .*?（(UC-\d+)）",read(root/"需求/SRS.md"),re.M)), "用例范围不同")
for name in ["SubmitClaim","ReviseDraft"]:
    require({"expected_version","expected_draft_version"} <= set(schemas[name]["required"]), name)
require(schemas["ReviewClaim"]["allOf"][0]["else"]["properties"]["reason"]["minLength"] == 10, "驳回长度")
require(schemas["UploadReceipt"]["properties"]["size_bytes"]["maximum"] == 10485760, "附件大小")
require(schemas["Evidence"]["properties"]["attachment_ids"]["maxItems"] == 5, "附件数量")
sql = "\n".join(read(x) for x in sorted((db/"sql").glob("*.sql")))
constraints = rows("约束清单")
for table, col, model, field in [
        ("collection_task","state","TaskDetail","state"),
        ("collection_task","mode","CreateTask","mode"),
        ("claim_application","state","ClaimReceipt","state"),
        ("correction_request","state","CorrectionReceipt","state"),
        ("achievement","type","Work","type"),
        ("processing_entry","result","Entry","result")]:
    expected = set(schemas[model]["properties"][field]["enum"])
    matches = [set(re.findall("'([^']+)'::text",v)) for t,k,v in constraints
               if t==table and k=="检查" and f"({col} = ANY (ARRAY[" in v]
    require(expected in matches, f"{table}.{col} 与 {model}.{field} 不同")
    require(any(set(re.findall("'([^']+)'",v))==expected for v in
        re.findall(r"\b"+col+r"\s+IN\s*\(([^()]+)\)",sql)),f"SQL 中找不到 {table}.{col} 枚举")
for name in schemas["Counts"]["required"]:
    require(re.search(r"\bAS "+name+r"\b",sql),name)
for name in schemas["Facets"]["required"]:
    require("'"+name+"',coalesce" in read(db/"sql/03_query.sql"),name)
for token in ["10485760","52428800","BETWEEN 1 AND 5","rejection_length","attempt_no>4"]:
    require(token in sql,token)
columns = rows("数据字典")
tables = set(re.findall(r"CREATE TABLE (\w+)",sql))
object_tables = rows("业务对象与关系表")
with (root / "需求/业务对象与约束.csv").open(encoding="utf-8-sig", newline="") as file:
    objects = list(csv.reader(file))[1:]
mapped_objects = [item for item in object_tables if item[0] != "补充"]
require(objects and all(item[0] for item in objects) and len({item[0] for item in objects}) == len(objects), "需求对象编号为空或重复")
require(sorted(item[:3] for item in objects) == sorted(item[:3] for item in mapped_objects),
        "需求与关系表中的业务对象编号、名称或类名不同")
mapping = {n for item in object_tables for n in [item[3], *item[4].split("、")] if n}
require(tables == {r[0] for r in columns} == mapping, "数据字典或业务对象关系表缺少 "+str(tables-mapping))
dbml = read(db/"ScholarFlow.dbml")
pairs = {(t,c) for t,body in re.findall(r"Table scholar\.(\w+) \{(.*?)\n\}",dbml,re.S)
         for c in re.findall(r'^  (\w+) "',body,re.M)}
require(pairs=={(r[0],r[2]) for r in columns},"DBML 与数据字典的列不同")
require(len(re.findall(r"^Ref:",dbml,re.M))==sum(x[1]=="外键" for x in constraints),"外键数量不同")
object_guide = read(root / "需求/业务对象.md")
for target in ("业务对象与约束.csv", "../构件设计/数据库设计/业务对象与关系表.csv"):
    require(f"]({target})" in object_guide, f"业务对象文档缺少清单入口 {target}")
for number,unit in [(len(tables),"张表"),(len(columns),"列"),(len(rows("索引清单")),"个索引"),(len(constraints),"项约束")]:
    require(f"{number} {unit}" in read(db/"数据库设计.md"),"文档计数过期 "+unit)
for p in (db/"sql").glob("*.sql"):
    require(p.name in read(db/"README.md"),f"遗漏初始化步骤 {p}")
ElementTree.parse(db/"概念模型.drawio")
other = root / "构件设计/数据处理与查询"
guide = "\n".join(read(other / f"{name}.md") for name in ("采集与更新", "清洗与匹配", "检索与统计"))
for op in ("startTask", "expediteTask", "stopTask", "retryTask", "getTask", "listBatches",
           "listEntries", "matchDecision", "undoMerge", "prepareResolution", "search",
           "suggest", "statistics", "ranking", "network"):
    require(op in operations and f"`{op}`" in guide, f"构件设计中的接口名称需要核实 {op}")
for table in ("data_source", "processing_entry", "task_attempt", "search_snapshot",
              "match_candidate", "merge_event", "index_task", "annual_coverage", "cache_epoch"):
    require(table in tables and f"`{table}`" in guide, f"构件设计中的表名需要核实 {table}")
for model in ("Statistics", "Network", "Ranking"):
    require("不同成果数" in schemas[model]["properties"]["sample_count"].get("description", ""),
            f"{model} 需说明统计样本的单位")

def check_module_specs():
    folder = root / "specs"
    index = read(folder / "README.md")
    # 需求对应表独立于规范目录，能发现漏掉的模块文件和验收条目。
    trace = re.findall(r"^\| R-\d+ \|[^|]+\|[^|]+\| ([\d、]+) \| ([\d、]+) \|$",
                       read(root / "README.md"), re.M)
    require(trace, "未找到需求、模块与验收对应表")
    modules = {f"MOD-{n}" for ids, _ in trace for n in ids.split("、")}
    listed = {f"T-{n}" for _, ids in trace for n in ids.split("、")}
    require(modules == {p.stem for p in folder.glob("MOD-*.md")}, "模块文件与需求对应表不同")
    entries = re.findall(r"^\| (T-\d+) \| ([^|\n]+) \| ([^|\n]+) \|$",
                         read(folder / "验收场景.md"), re.M)
    scenarios = {code for code, _, _ in entries}
    require(len(entries) == len(scenarios), "验收场景编号重复")
    require(all(action.strip() and result.strip() for _, action, result in entries),
            "验收场景缺少操作或预期结果")
    require(scenarios == listed, f"验收场景与需求对应表不同 {sorted(scenarios ^ listed)}")
    references = set()
    covered = set()
    for name in sorted(modules | {"会话与权限"}):
        path = folder / f"{name}.md"
        require(f"]({path.name})" in index, f"规范与代码对应表缺少 {name}")
        spec = read(path)
        intro, heading, acceptance = spec.partition("\n## 验收\n")
        require(heading and acceptance.strip(), f"{name} 缺少验收条件")
        uses = set(re.findall(r"UC-\d+", intro))
        for op in set(re.findall(r"`(\w+)`", spec)) & operations.keys():
            require(operations[op][2] in uses, f"{name} 的用例与操作 {op} 不符")
            references.add(op)
        cases = set(re.findall(r"\bT-\d+\b", acceptance))
        require(cases and "验收场景.md" in acceptance, f"{name} 未引用验收场景")
        require(cases <= scenarios, f"{name} 引用无效场景 {sorted(cases - scenarios)}")
        covered.update(cases)
    require(references == operations.keys(), f"规范缺少接口操作 {sorted(operations.keys() - references)}")
    require(covered == scenarios, f"模块规范未引用的验收场景 {sorted(scenarios - covered)}")
    print(f"已核对 {len(modules)} 份模块规范及会话与权限规范，共引用 {len(covered)} 个验收场景。")

check_module_specs()
# 从仓库首页检查内部链接，同时检查从首页能否找到每份开发文档。
home = scripts.parent / "README.md"
pages = {home, *root.rglob("*.md")}
content = {p: read(p) for p in pages}
targets = {p: set() for p in pages}
links = 0
for p in pages:
    text=content[p]
    require(text.count("```")%2==0,str(p))
    for url in re.findall(r"\]\(([^)]+)\)",text):
        if url.startswith(("http://","https://")):
            continue
        file,_,anchor=unquote(url).partition("#")
        x=(p.parent/file).resolve() if file else p
        require(x.is_file() and (x.is_relative_to(root) or x.is_relative_to(scripts)),f"{p} 无效引用 {url}")
        if x in pages:
            targets[p].add(x)
        if anchor:
            headings = re.findall(r"^## (.+)$", content[x], re.M)
            require(anchor.lower() in {h.lower().replace(" ", "-") for h in headings},
                    f"{p} 无效标题 {url}")
        links+=1
seen, stack = set(), [home]
while stack:
    page = stack.pop()
    if page not in seen:
        seen.add(page)
        stack.extend(targets[page] - seen)
require(seen == pages, f"从仓库首页无法访问 {sorted(str(p.relative_to(root)) for p in pages - seen)}")
diagrams = root / "需求/diagrams"
sources = {p.stem for p in diagrams.glob("*.puml")}
previews = {p.stem for p in diagrams.glob("*.svg")}
require(sources and sources == previews, f"需求图源文件与预览图不同 {sorted(sources ^ previews)}")
print(f"检查通过，共 {len(operations)} 个接口操作、{len(tables)} 张表、{len(columns)} 列、{len(pages)-1} 份开发文档、{links} 个内部链接。")
