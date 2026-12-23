"""复算说明书中的模拟数据。只读取同目录的 examples.json。"""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import re

data = json.loads(Path(__file__).with_name("examples.json").read_text("utf-8-sig"),
                  parse_float=Decimal)
checks = []


def verify(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label} 的计算值为 {actual}，预期为 {expected}")
    checks.append(label)


def ingestion():
    times = [0]
    for delay, limit in zip((30, 60, 120), data["retry"]["retry_after"], strict=True):
        times.append(times[-1] + max(delay, limit))
    verify("重试时刻", times, data["retry"]["times"])
    batch = data["batches"]
    verify("提交前", batch["sizes"][0], batch["before_failure"])
    verify("提交后", sum(batch["sizes"]), batch["after_failure"])
    verify("批次总数", sum(batch["counts"]), sum(batch["sizes"]))
    window = data["window"]
    ids = [key for when, key in sorted(window["updates"])
           if window["start"] <= when < window["end"]]
    verify("同一时刻的记录顺序及增量范围", ids, window["ordered"])
    seen, kinds = set(), []
    for source, key, body in data["inputs"]:
        raw = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        version = (source, key, sha256(raw.encode()).hexdigest())
        if version in seen:
            kinds.append("duplicate")
        elif key and any(pair[:2] == version[:2] for pair in seen):
            kinds.append("revision")
        else:
            kinds.append("new")
        seen.add(version)
    verify("重读与修订", kinds, data["input_kinds"])
    for raw, expected in data["doi"]:
        value = re.sub(r"^(doi:|https?://(dx\.)?doi\.org/)", "", raw.strip().casefold())
        verify(raw, value if re.fullmatch(r"10\.[0-9]{4,9}/\S+", value) else None, expected)


def similarity(a, b):
    if not a or not b:
        return Decimal(0)

    def pairs(text):
        return {text[i:i+2] for i in range(len(text)-1)} or {text}

    x, y = pairs(a), pairs(b)
    jaccard = Decimal(len(x & y)) / len(x | y)
    prev = list(range(len(b)+1))
    for i, char in enumerate(a, 1):
        row = [i]
        for j, other in enumerate(b, 1):
            row.append(min(row[-1]+1, prev[j]+1, prev[j-1]+(char != other)))
        prev = row
    edit = 1 - Decimal(prev[-1]) / max(len(a), len(b))
    return (jaccard + edit) / 2


def matching():
    title = similarity(*data["titles"])
    verify("题名", title, data["title_score"])
    verify("成果", (45*title+20+20+10)/100, data["work_score"])
    weights = {"work": (45, 20, 20, 10, 5), "author": (35, 25, 20, 10, 10)}
    for kind, features, conflict, expected, action in data["decisions"]:
        low, high = (75, 90) if kind == "work" else (70, 92)
        points = sum(w*Decimal(x) for w, x in zip(weights[kind], features, strict=True))
        level = ("conflict" if conflict else "high" if points >= high else
                 "review" if points >= low else "independent")
        verify(kind, (points/100, level), (expected, action))


def search():
    for hit in data["hits"]:
        b = Decimal(hit["b"])
        year = hit["year"]
        recent = max(0, 10-max(0, data["current_year"]-year-1)) if year else 0
        points = (50*b/(1+b) + 20*hit["exact"] + 15*hit["entity"] +
                  recent + 5*hit["quality"])
        verify("得分 " + hit["id"], points/100, hit["score"])
    for mode in ("relevance", "year_desc"):
        def key(hit):
            pair = (-hit["score"], -(hit["year"] or 0))
            if mode == "year_desc":
                pair = pair[::-1]
            return (-hit["exact"], *pair, hit.get("title", ""), hit["id"])
        verify(mode, [h["id"] for h in sorted(data["hits"], key=key)], data[mode])
    ids, size = data["snapshot"], data["page_size"]
    for hidden, page, expected, total, more in data["pages"]:
        end = page*size
        items = [key for key in ids[end-size:end] if key not in hidden]
        verify("保留原位置", (items, len(set(ids)-set(hidden)), any(
            x not in hidden for x in ids[end:])), (expected, total, more))


def statistics():
    # 输入使用已确认的正式编号，重复行模拟同一成果的两份来源。
    works = {key: (set(authors)-{None}, set(orgs), year)
             for key, authors, orgs, year in data["papers"]}
    for sample in data["stats"]:
        selected = [w for key, w in works.items() if key not in sample["hidden"]]
        institutions = Counter(org for _, orgs, _ in selected for org in orgs)
        ranks = {org: [n, 1+sum(m > n for m in institutions.values())]
                 for org, n in institutions.items()}
        edges = Counter("-".join(pair) for authors, _, _ in selected
                        for pair in combinations(sorted(authors), 2))
        result = dict(hidden=sample["hidden"], count=len(selected), ranking=ranks,
                      scholars=len({s for authors, _, _ in selected for s in authors}),
                      unassigned=sum(not orgs for _, orgs, _ in selected), edges=dict(edges))
        verify("机构与合著", result, sample)
        if sample["hidden"]:
            continue
        for minimum, limit, count, truncated in data["networks"]:
            nodes, kept = set(), []
            for edge, weight in sorted(edges.items(), key=lambda x: (-x[1], x[0])):
                extended = nodes.union(edge.split("-"))
                if weight >= minimum and len(extended) <= limit:
                    nodes = extended
                    kept.append(edge)
            verify("合作图", (len(kept), len(kept) < len(edges)), (count, truncated))
    by_year = Counter(year for _, _, year in works.values())
    verify("年度覆盖", [by_year[y] if y in data["coverage"] else None
                       for y in range(2021, 2026)], data["annual"])


if __name__ == "__main__":
    ingestion()
    matching()
    search()
    statistics()
    print(f"已核对 {len(checks)} 项设计计算，结果与模拟数据的预期一致。")

