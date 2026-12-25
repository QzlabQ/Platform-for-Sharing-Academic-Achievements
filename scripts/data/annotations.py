"""DATA-04 双人独立标注、复议和分组导出。仅在本地处理模拟数据。"""

import argparse
from collections import Counter
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from annotation_samples import KINDS, ROOT, VERSION, Row, build, check, digest, encode

DEFAULT = ROOT.parents[2] / ".local/annotations"
BASE = ("样本编号", "类型", "左侧资料", "右侧资料")
REVIEW = (*BASE, "表号", "判断", "依据")
RESOLUTION = (*BASE, "A判断", "A依据", "B判断", "B依据", "复议判断", "复议依据")
DECISIONS = {"same", "different"}


def evidence(record: Row) -> str:
    origin = f"{record['source']} {record['record_id']}"
    if "title" in record:
        pages = record["pages"] + "页" if record["pages"] else "页码缺失"
        return "｜".join((record["title"], "、".join(record["authors"]),
                         f"{record['venue']} {record['year']}年 {pages}",
                         "DOI " + (record["doi"] or "缺失"), origin))
    return "｜".join((record["raw_name"], record["institution"],
                     f"{record['start_on']} 至 {record['end_on'] or '今'}", record["education"],
                     "合著 " + "、".join(record["coauthors"]),
                     "领域 " + "、".join(record["domains"]),
                     "ORCID " + (record["orcid"] or "缺失"), origin))


def display(pair: Row) -> list[str]:
    kind = "模拟成果" if pair["kind"] == "achievement" else "模拟学者"
    return [pair["pair_id"], kind, evidence(pair["left"]), evidence(pair["right"])]


def sheet(header: tuple[str, ...], inputs: list[list[str]]) -> bytes:
    stream = StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(header)
    for row in inputs:
        writer.writerow([*row, "", ""])
    return stream.getvalue().encode("utf-8-sig")


def publish(directory: Path, files: dict[str, bytes]) -> None:
    """每个阶段只发布到新目录，保留复核人已填写的文件。"""
    if directory.exists():
        raise ValueError(f"{directory} 已存在，请保留原记录，改用新目录")
    directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory.parent) as tmp:
        staged = Path(tmp) / "output"
        staged.mkdir()
        for name, content in files.items():
            (staged / name).write_bytes(content)
        staged.rename(directory)


def prepare(directory: Path, pairs: list[Row]) -> None:
    files = {}
    for slot in ("A", "B"):
        order = sorted(pairs, key=lambda pair: digest(slot + pair["pair_id"]))
        rows = [[*display(pair), slot] for pair in order]
        files[f"review-{slot}.csv"] = sheet(REVIEW, rows)
    publish(directory, files)


def read_sheet(path: Path, header: tuple[str, ...], inputs: list[list[str]]) -> dict[str, Row]:
    remaining = {row[0]: row for row in inputs}
    decisions = DECISIONS if header == RESOLUTION else DECISIONS | {"unsure"}
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, None) != list(header):
            raise ValueError(f"{path.name} 表头不符")
        for row in reader:
            where = f"{path.name} 第 {reader.line_num} 行"
            if len(row) != len(header):
                raise ValueError(f"{where} 列数不符")
            pair_id = row[0]
            if pair_id not in remaining:
                raise ValueError(f"{where} 样本编号未知或重复")
            if row[:-2] != remaining.pop(pair_id):
                raise ValueError(f"{where} 原始资料、表号或原判被改动")
            decision, reason = (value.strip() for value in row[-2:])
            if decision not in decisions or not reason:
                raise ValueError(f"{where} 判断或依据缺失或无效")
            # 原判依据还会写入复议表，禁止表格软件把它作为公式执行。
            if reason.startswith(("=", "+", "-", "@")):
                raise ValueError(f"{where} 请用文字说明依据")
            result[pair_id] = {"decision": decision, "reason": reason}
    if remaining:
        raise ValueError(f"{path.name} 缺少 {len(remaining)} 对，首个缺项为 {next(iter(remaining))}")
    return result


def collect(directory: Path, pairs: list[Row]) -> tuple[dict[str, list[Row]], list[list[str]]]:
    sheets = [
        read_sheet(directory / f"review-{slot}.csv", REVIEW,
                   [[*display(pair), slot] for pair in pairs])
        for slot in ("A", "B")
    ]
    reviews, conflicts = {}, []
    for pair in pairs:
        key = pair["pair_id"]
        a, b = reviews[key] = [s[key] for s in sheets]
        if a["decision"] != b["decision"] or a["decision"] == "unsure":
            conflicts.append([*display(pair), a["decision"], a["reason"], b["decision"], b["reason"]])
    return reviews, conflicts


def reviewer_ids(reviewers: list[str]) -> list[str]:
    if not isinstance(reviewers, list) or not all(isinstance(r, str) for r in reviewers):
        raise ValueError("复核人代号无效")
    reviewers = [value.strip() for value in reviewers]
    if len(reviewers) != 2 or not all(reviewers) or reviewers[0].casefold() == reviewers[1].casefold():
        raise ValueError("请按 A、B 顺序提供两位不同复核人的代号")
    return reviewers


def compare(directory: Path, pairs: list[Row], reviewers: list[str]) -> None:
    reviewers = reviewer_ids(reviewers)
    reviews, conflicts = collect(directory, pairs)
    publish(directory / "comparison", {
        "reviews.json": encode({"version": VERSION, "reviewers": reviewers, "reviews": reviews}),
        "disagreements.csv": sheet(RESOLUTION, conflicts),
    })
    print(f"已比对 {len(reviews)} 对，需复议 {len(conflicts)} 对")


def finalize(directory: Path, pairs: list[Row], splits: dict[str, str]) -> None:
    comparison = directory / "comparison"
    reviews, conflicts = collect(directory, pairs)
    snapshot = json.loads((comparison / "reviews.json").read_bytes())
    if not isinstance(snapshot, dict) or snapshot["version"] != VERSION or snapshot["reviews"] != reviews:
        raise ValueError("比对后原判发生变化，请在新目录中重新比对")
    resolved = read_sheet(comparison / "disagreements.csv", RESOLUTION, conflicts)
    outputs: dict[str, list[Row]] = {"tuning": [], "holdout": []}
    locations: dict[str, str] = {}
    for pair in pairs:
        key = pair["pair_id"]
        part = splits[key]
        for side in ("left", "right"):
            record_id = pair[side]["record_id"]
            if locations.setdefault(record_id, part) != part:
                raise ValueError("同一对象的来源记录跨组")
        decision = resolved.get(key, reviews[key][0])["decision"]
        outputs[part].append({**pair, "decision": decision, "reviews": reviews[key],
                              "resolution": resolved.get(key)})
    files = {}
    counts = {}
    for part, rows in outputs.items():
        counts[part] = {}
        for kind in KINDS:
            labels = Counter(row["decision"] for row in rows if row["kind"] == kind)
            if set(labels) != DECISIONS:
                raise ValueError(f"{part} 的 {kind} 缺少匹配或非匹配，需核查样本及判断")
            counts[part][kind] = labels
        files[f"{part}.jsonl"] = b"".join(map(encode, rows))
    manifest = {
        "version": VERSION, "simulated": True, "reviewers": reviewer_ids(snapshot["reviewers"]),
        "counts": counts, "resolved": len(resolved),
        "pairs_sha256": sha256(b"".join(map(encode, pairs))).hexdigest(),
        "sha256": {name: sha256(content).hexdigest() for name, content in files.items()},
    }
    files["manifest.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
    publish(directory / "final", files)
    print(f"已导出调参集 {len(outputs['tuning'])} 对，留出集 {len(outputs['holdout'])} 对")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("prepare", "compare", "finalize"):
        sub = commands.add_parser(command)
        sub.add_argument("--directory", type=Path, default=DEFAULT, help="本轮标注目录")
        if command == "compare":
            sub.add_argument("--reviewers", nargs=2, required=True, metavar=("A", "B"))
    args = parser.parse_args()
    try:
        pairs, splits = build()
        check(pairs, ROOT)
        if args.command == "prepare":
            prepare(args.directory, pairs)
            print(f"两份独立标注表各 {len(pairs)} 对，保存在 {args.directory}")
        elif args.command == "compare":
            compare(args.directory, pairs, args.reviewers)
        else:
            finalize(args.directory, pairs, splits)
    except (OSError, ValueError, csv.Error, KeyError) as error:
        print(f"标注检查失败，{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
