"""DATA-04 独立模拟原件。生成配对和分组，判断只由复核人填写。"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2] / "tests/fixtures/annotations"
VERSION = "sim-annotations-v1"
SEED = 20261231
KINDS = ("achievement", "scholar")
Row = dict[str, Any]

TOPICS = ("多语种检索", "图数据库", "隐私计算", "医学图像分割", "知识图谱",
          "软件缺陷预测", "传感器网络", "交通流预测", "推荐系统", "分布式存储")
ANGLES = ("时序特征", "稀疏表示", "增量更新", "多尺度建模", "数据漂移",
          "可解释性", "容错机制", "噪声抑制", "协同优化", "迁移学习")
VENUES = ("模拟数据科学学报", "模拟计算机应用研究", "模拟计算机年会", "模拟信息技术论坛")
SCHOOLS = ("青岚", "云川", "明澜", "江浦", "北辰", "长林", "南泽", "东陵", "溪山", "西洲")
DIRECTORIES = ("模拟学术目录甲", "模拟高校资料库乙", "模拟科研档案丙")


def digest(value: str) -> str:
    return sha256(f"{VERSION}/{SEED}/{value}".encode()).hexdigest()


def name(index: int) -> str:
    # 各组主署名互不重用。同名的不同档案只在本组出现。
    surnames = "陈林周许江叶沈程谢罗杨顾李赵夏余宋秦卢邓苏梁钱钟吴孙何魏温王"
    given = ("知远", "若宁", "嘉禾", "明轩", "文清", "雨桐", "安然", "景行", "思源",
             "一鸣", "晓岚", "佳音", "子墨", "云帆", "星野", "青禾", "子涵", "新月",
             "承宇", "泽宇", "书言", "若水", "一凡", "静怡", "浩然", "清和", "言秋")
    return surnames[index % len(surnames)] + given[index // len(surnames)]


def orcid(index: int) -> str:
    """模拟编号采用 ISO 7064 MOD 11-2 校验位，仅作离线格式校验。"""
    digits = f"9999{(index * 739391 + 1299709) % 10**11:011d}"
    total = 0
    for digit in digits:
        total = (total + int(digit)) * 2
    value = digits + "0123456789X"[(12 - total % 11) % 11]
    return "-".join(value[i:i + 4] for i in range(0, 16, 4))


def paper(group: int, view: int, variant: int, missing: bool) -> Row:
    topic, angle = TOPICS[group % 10], ANGLES[group // 10]
    title = (f"面向{topic}的{angle}方法", f"{topic}中的{angle}研究",
             f"{topic}与{angle}的联合评测")[group % 3]
    if view and (group + view) % 3:
        title = title.replace("方法", "方法研究").replace("联合评测", "联合评价")
        if group % 3 == 1:
            title = title.replace("研究", "分析")
    number = group * 3 + variant
    doi = f"10.99999/sim.{digest(f'paper/{number}')[:12]}"
    lead = name(100 + group)
    authors = [lead, name(200 + group), name(300 + group)]
    if variant and (missing or group % 3):
        authors[-1] = name(400 + group)
    if view and (group + view) % 5 == 0:
        authors[0], authors[1] = authors[1], authors[0]
    if view and group % 7 == 0:
        authors.pop()
    year = 2020 + group % 5
    page = 1 + (group * 37 + variant * 13) % 190
    return {
        "type": "paper", "title": title, "authors": authors,
        "year": year + int(view != 0 and group % 4 == 0),
        "venue": VENUES[(group + int(variant > 0 and group % 2 == 0)) % len(VENUES)],
        "pages": f"{page}–{page + 4 + group % 8}" if not view or group % 4 else None,
        "doi": None if missing else (doi, "doi:" + doi, "https://doi.org/" + doi.upper())[view],
    }


def scholar(group: int, view: int, variant: int, missing: bool) -> Row:
    first = group % len(SCHOOLS)
    # 迁校后仍保留任职年月、原署名和共同作者，供复核人核实身份连续性。
    moved = view > 0 and (group + view) % 3 != 0
    school = (first + (variant if variant else int(moved))) % len(SCHOOLS)
    if variant and group % 4 == 0:
        school = first
    start = 2014 + group % 5
    change = start + 6
    return {
        "raw_name": name(group),
        "institution": f"模拟{SCHOOLS[school]}大学",
        "start_on": f"{change if moved else start}-09-01",
        "end_on": None if moved else f"{change}-08-31",
        "coauthors": [name(500 + group), name(700 + group if variant or moved else 600 + group)],
        "domains": [TOPICS[first], ANGLES[(group // 10 + (variant if group % 3 else 0)) % len(ANGLES)]],
        "education": f"模拟{SCHOOLS[(group // 10 + variant) % 10]}理工学院，{start - variant} 年博士毕业",
        "orcid": None if missing else orcid(group * 3 + variant),
    }


def build() -> tuple[list[Row], dict[str, str]]:
    pairs = []
    splits = {}
    for kind in KINDS:
        # 每个来源版本只归属一个对象组。每组两对共用一个原件，整组抽取 30% 留出。
        holdout = set(sorted(range(100), key=lambda g: digest(f"split/{kind}/{g}"))[:30])
        # 各 50 份同对象、不同对象的有标识和缺标识记录，混排后配给两个来源。
        slots = sorted(range(200), key=lambda n: digest(f"sample/{kind}/{n}"))
        make = paper if kind == "achievement" else scholar
        for group in range(100):
            modes = [n % 4 for n in slots[2 * group:2 * group + 2]]
            records = []
            for view in range(3):
                mode = modes[view - 1] if view else 0
                variant = view if mode >= 2 else 0
                missing = bool(mode % 2) if view else all(n % 2 for n in modes)
                source = (group + view) % 3
                record_id = "SIM-" + digest(f"source/{kind}/{group}/{view}")[:16]
                records.append({
                    "source": DIRECTORIES[source], "record_id": record_id,
                    "source_url": f"https://catalog{source}.example.invalid/{record_id}",
                    **make(group, view, variant, missing),
                })
            for other in records[1:]:
                left, right = records[0], other
                pair_id = "P-" + digest(left["record_id"] + right["record_id"])[:16]
                if int(digest(pair_id)[0], 16) % 2:
                    left, right = right, left
                pairs.append({"pair_id": pair_id, "kind": kind, "left": left, "right": right})
                splits[pair_id] = "holdout" if group in holdout else "tuning"
    return sorted(pairs, key=lambda p: p["pair_id"]), splits


def encode(row: Row) -> bytes:
    return (json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def fixtures(pairs: list[Row]) -> dict[str, bytes]:
    content = b"".join(map(encode, pairs))
    manifest = {
        "version": VERSION, "seed": SEED, "simulated": True,
        "license_note": "独立虚构资料，仅供离线模拟标注和测试",
        "counts": Counter(pair["kind"] for pair in pairs),
        "source_records": len({p[side]["record_id"] for p in pairs for side in ("left", "right")}),
        "sha256": {"pairs.jsonl": sha256(content).hexdigest()},
    }
    return {"pairs.jsonl": content, "manifest.json": (
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()}


def check(pairs: list[Row], root: Path) -> None:
    for filename, content in fixtures(pairs).items():
        if (root / filename).read_bytes() != content:
            raise ValueError(f"{filename} 与 {VERSION} 不一致，请核对原件和版本")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只核对版本、输入和摘要")
    args = parser.parse_args()
    samples, _ = build()
    if args.check:
        check(samples, ROOT)
    else:
        for filename, content in fixtures(samples).items():
            (ROOT / filename).write_bytes(content)
    print(f"{VERSION}  {len(samples)} 对模拟样本")
