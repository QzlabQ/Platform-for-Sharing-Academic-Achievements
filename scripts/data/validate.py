"""只读校验指定目录的模拟资料、独立场景及清单，报告首个错误的位置。"""

import argparse
from collections import Counter, defaultdict
from collections.abc import Iterator
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from unicodedata import normalize
from urllib.parse import urlsplit
from uuid import UUID

from catalog import Catalog, REFERENCE, Row, SIZES, VERSION, raw_bytes
from generate import ROOT, companion_files, counts, expected_counts, manifest


IDENTIFIERS = {
    "paper": ("doi",),
    "patent": ("country_code", "application_no"),
    "project": ("funder", "approval_no"),
    "award": ("issuer", "award_year", "award_no"),
}


def check(ok: bool, path: str, reason: str) -> None:
    if not ok:
        raise ValueError(f"{path} {reason}")


def compare(actual: object, expected: object, path: str) -> None:
    """按路径报告场景、清单及嵌套关联的第一处差异。"""
    check(type(actual) is type(expected), path, f"应为 {type(expected).__name__} 类型")
    if isinstance(expected, dict):
        for key, value in expected.items():
            check(key in actual, f"{path}.{key}", "缺失")
            compare(actual[key], value, f"{path}.{key}")
        check(actual.keys() == expected.keys(), path, f"多出 {sorted(actual.keys() - expected.keys())}")
    elif isinstance(expected, list):
        check(len(actual) == len(expected), path, f"应有 {len(expected)} 项，实际 {len(actual)} 项")
        for i, value in enumerate(expected):
            compare(actual[i], value, f"{path}[{i}]")
    else:
        if actual != expected:
            reason = f"预期 {expected}，实际 {actual}" if isinstance(expected, int) else "与预期值不符"
            raise ValueError(f"{path} {reason}")


def child(row: Row, key: str, path: str) -> Row:
    value = row.get(key)
    check(isinstance(value, dict), f"{path}.{key}", "缺少有效对象")
    return value


def register(value: str, path: str, seen: set[str]) -> None:
    try:
        valid = isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        valid = False
    check(valid, path, f"无效 UUID {value!r}")
    check(value not in seen, path, f"编号重复 {value}")
    seen.add(value)


def records(rows: list[Row], path: str, seen: set[str]) -> Iterator[tuple[str, Row]]:
    check(isinstance(rows, list), path, "应为数组")
    for i, row in enumerate(rows):
        label = f"{path}[{i}]"
        check(isinstance(row, dict), label, "应为对象")
        register(row.get("id"), f"{label}.id", seen)
        label = f"{label} (id={row['id']})"
        yield label, row


def reference(row: Row, key: str, table: dict[str, Row], path: str) -> Row:
    value = row.get(key)
    check(isinstance(value, str) and value in table, f"{path}.{key}", f"找不到对应记录 {value!r}")
    return table[value]


def business_key(kind: str, detail: Row, path: str) -> tuple:
    values = []
    for key in IDENTIFIERS[kind]:
        value = detail.get(key)
        if key == "award_year":
            valid = type(value) is int and value >= 1800
        else:
            valid = isinstance(value, str) and bool(value.strip())
        check(valid, f"{path}.{key}", "缺少有效标识")
        if key == "doi":
            value = re.sub(r"^(?:doi:|https?://(?:dx\.)?doi\.org/)", "", value.strip().lower()).strip()
            check(bool(re.fullmatch(r"10\.[0-9]{4,9}/\S+", value)), f"{path}.doi", "格式无效")
        values.append(value)
    return (kind, *values)


def check_credits(work: Row, path: str, tables: dict[str, dict[str, Row]], seen: set[str]) -> list[Row]:
    authors = []
    assigned = set()
    for label, credit in records(work.get("contributions"), f"{path}.contributions", seen):
        compare(credit.get("position_no"), len(authors) + 1, f"{label}.position_no")
        compare(credit.get("confirmed"), True, f"{label}.confirmed")
        scholar = reference(credit, "scholar_id", tables["scholars"], label)
        compare(credit.get("raw_name"), scholar["name"], f"{label}.raw_name")
        orgs = credit.get("institution_ids")
        # 这三套样本中任职均从 2019 年开始并持续至今，署名单位另与当时的来源原文核对。
        compare(orgs, [a["institution_id"] for a in scholar["affiliations"]], f"{label}.institution_ids")
        assigned.update(orgs)
        authors.append({"name": credit["raw_name"],
                        "institutions": [tables["institutions"][org]["name"] for org in orgs]})
    check(bool(authors), f"{path}.contributions", "缺少署名")
    compare(work.get("institution_ids"), sorted(assigned), f"{path}.institution_ids")
    return authors


class BatchIndex:
    """逐行核销任务范围内的原件，防止重复行抵消缺失行。"""

    def __init__(self, data: Row, tables: dict[str, dict[str, Row]], seen: set[str]):
        self.sources = tables["sources"]
        self.tasks: dict[str, Row] = {}
        self.directories: dict[str, str] = {}
        self.remaining: set[tuple[str, int]] = set()
        self.versions: set[tuple[str, str, str]] = set()
        self.seen = seen
        for i, source in enumerate(data["sources"]):
            label = f"sources[{i}] (id={source['id']})"
            url = urlsplit(source.get("endpoint", ""))
            check(url.scheme in ("http", "https") and bool(url.hostname), f"{label}.endpoint", "无效来源网址")
            for field in ("source_name", "license_note", "config_version"):
                value = source.get(field)
                check(isinstance(value, str) and bool(value.strip()), f"{label}.{field}", "不能为空")
        for i, task in enumerate(data["tasks"]):
            label = f"tasks[{i}] (id={task['id']})"
            register(task.get("batch_id"), f"{label}.batch_id", seen)
            register(task.get("request_key"), f"{label}.request_key", seen)
            source = reference(task, "source_id", self.sources, label)
            # 初始样本为每个来源只保存一份配置，版本号只在该来源内有效。
            check(task.get("config_version") == source["config_version"], f"{label}.config_version",
                  f"与来源 {source['id']} 的配置版本不符")
            reference(task, "created_by", tables["accounts"], label)
            codes = child(task, "scope", label).get("record_ids")
            check(isinstance(codes, list) and 1 <= len(codes) <= 100, f"{label}.scope.record_ids",
                  "每批应有 1 至 100 条")
            for pos, code in enumerate(codes):
                check(isinstance(code, str) and bool(code.strip()), f"{label}.scope.record_ids[{pos}]", "缺少编号")
            self.tasks[task["batch_id"]] = task
            self.directories[task["batch_id"]] = f"{data['dataset']}/{i}"
            self.remaining.update((task["batch_id"], n) for n in range(1, len(codes) + 1))

    def check_record(self, source: Row, label: str) -> Row:
        task = reference(source, "batch_id", self.tasks, label)
        origin = reference(source, "source_id", self.sources, label)
        compare(source["source_id"], task["source_id"], f"{label}.source_id")
        row_no = source.get("row_no")
        location = (source["batch_id"], row_no)
        check(type(row_no) is int and location in self.remaining, f"{label}.row_no", f"行号越界或重复 {row_no}")
        self.remaining.remove(location)
        code = task["scope"]["record_ids"][row_no - 1]
        compare(source.get("source_record_id"), code, f"{label}.source_record_id")
        compare(source.get("source_url"), f"{origin['endpoint']}/{code}", f"{label}.source_url")
        compare(source.get("license_note"), origin["license_note"], f"{label}.license_note")
        compare(source.get("collected_at"), task["started_at"], f"{label}.collected_at")
        compare(source.get("last_seen_at"), source["collected_at"], f"{label}.last_seen_at")
        directory = self.directories[source["batch_id"]]
        compare(source.get("raw_ref"), f"{directory}/{code}.json", f"{label}.raw_ref")
        raw = child(source, "raw", label)
        digest = sha256(raw_bytes(raw)).hexdigest()
        compare(source.get("digest"), digest, f"{label}.digest")
        version = (source["source_id"], code, digest)
        check(version not in self.versions, label, f"同一来源的原件版本重复 {code}")
        self.versions.add(version)
        return raw


def check_sources(
    work: Row, path: str, key: tuple, authors: list[Row], domain: Row, batches: BatchIndex,
) -> None:
    ids = set()
    for label, source in records(work.get("sources"), f"{path}.sources", batches.seen):
        ids.add(source["id"])
        raw = batches.check_record(source, label)
        for field in ("type", "title", "year"):
            compare(raw.get(field), work[field], f"{label}.raw.{field}")
        compare(raw.get("authors"), authors, f"{label}.raw.authors")
        compare(raw.get("domain"), domain["name"], f"{label}.raw.domain")
        check(business_key(work["type"], raw, f"{label}.raw") == key, label, "原件标识与正式成果不符")
    check(work.get("primary_source_id") in ids, f"{path}.primary_source_id", "未指向本成果的原件")


def check_workflows(data: Row, tables: dict[str, dict[str, Row]], seen: set[str]) -> None:
    accounts = tables["accounts"]
    receipts: set[str] = set()
    targets = {
        "achievement": tables["achievements"], "scholar": tables["scholars"],
        "institution": tables["institutions"], "portal": tables["portals"], "contribution": {},
    }
    items = defaultdict(list)
    for work in data["achievements"]:
        for credit in work["contributions"]:
            targets["contribution"][credit["id"]] = credit
            items[credit["scholar_id"]].append(work["id"])
    owners = {}
    events = {}
    for kind in ("claims", "corrections"):
        for i, row in enumerate(data[kind]):
            label = f"{kind}[{i}] (id={row['id']})"
            register(row.get("audit_id"), f"{label}.audit_id", seen)
            register(row.get("request_key"), f"{label}.request_key", seen)
            if kind == "claims":
                portal = reference(row, "portal_id", tables["portals"], label)
                recipient = reference(row, "applicant_id", accounts, label)
                if row["state"] == "approved":
                    owners[portal["id"]] = recipient["id"]
                if row.get("reviewer_id") is not None:
                    reference(row, "reviewer_id", accounts, label)
            else:
                register(row.get("receipt_no"), f"{label}.receipt_no", receipts)
                target_type = row.get("target_type")
                check(isinstance(target_type, str) and target_type in targets,
                      f"{label}.target_type", "缺少有效的纠错目标类型")
                reference(row, "target_id", targets[target_type], f"{label} (target_type={target_type})")
                recipient = reference(row, "reporter_id", accounts, label)
                if row.get("handler_id") is not None:
                    reference(row, "handler_id", accounts, label)
            events[row["audit_id"]] = {"target_id": row["id"], "recipient_id": recipient["id"],
                                       "status": row["state"]}
    for i, portal in enumerate(data["portals"]):
        label = f"portals[{i}] (id={portal['id']})"
        scholar = reference(portal, "scholar_id", tables["scholars"], label)
        check(scholar["id"] in items, f"{label}.scholar_id", "重复门户或缺少署名")
        compare(portal.get("owner_id"), owners.get(portal["id"]), f"{label}.owner_id")
        expected = [{"achievement_id": uid, "visibility": "public", "version": 1}
                    for uid in items.pop(scholar["id"])]
        compare(portal.get("items"), expected, f"{label}.items")
    for i, notice in enumerate(data["notifications"]):
        label = f"notifications[{i}] (id={notice['id']})"
        event = reference(notice, "audit_id", events, label)
        for field, value in event.items():
            compare(notice.get(field), value, f"{label}.{field}")
        del events[notice["audit_id"]]


def validate_data(name: str, data: Row) -> int:
    """核对初始公开快照，返回具有不同正式编号和不同业务标识的成果数。"""
    compare(data.get("dataset"), name, "dataset")
    compare(data.get("version"), VERSION, "version")
    compare(data.get("simulated"), True, "simulated")
    seen: set[str] = set()
    tables = {}
    for kind in expected_counts(name):
        if kind not in ("contributions", "source_records"):
            tables[kind] = {row["id"]: row for _, row in records(data.get(kind), kind, seen)}
    for i, domain in enumerate(data["domains"]):
        label = f"domains[{i}] (id={domain['id']})"
        compare(domain.get("enabled"), True, f"{label}.enabled")
        compare(domain.get("parent_id"), data["domains"][0]["id"] if i else None, f"{label}.parent_id")
    for i, scholar in enumerate(data["scholars"]):
        label = f"scholars[{i}] (id={scholar['id']})"
        compare(scholar.get("is_public"), True, f"{label}.is_public")
        label += ".affiliations"
        orgs = set()
        for path, aff in records(scholar.get("affiliations"), label, seen):
            org = reference(aff, "institution_id", tables["institutions"], path)
            check(org["id"] not in orgs, f"{path}.institution_id", "重复任职单位")
            orgs.add(org["id"])
        check(bool(orgs), label, "缺少任职单位")

    batches = BatchIndex(data, tables, seen)
    keys = {}
    for i, work in enumerate(data["achievements"]):
        path = f"achievements[{i}] (id={work['id']})"
        compare(work.get("review_status"), "reviewed", f"{path}.review_status")
        compare(work.get("visibility"), "public", f"{path}.visibility")
        compare(work.get("record_version"), 1, f"{path}.record_version")
        compare(work.get("classified"), True, f"{path}.classified")
        year = work.get("year")
        check(type(year) is int and 1800 <= year <= REFERENCE.year + 1, f"{path}.year", "年份越界")
        title = work.get("title")
        check(isinstance(title, str) and 0 < len(title.strip()) <= 500, f"{path}.title", "题名无效")
        compare(work.get("title_normalized"), normalize("NFKC", title).casefold(), f"{path}.title_normalized")
        kind = work.get("type")
        check(isinstance(kind, str) and kind in IDENTIFIERS, f"{path}.type", "未知成果类型")
        detail = child(work, "detail", path)
        key = business_key(kind, detail, f"{path}.detail")
        check(key not in keys, f"{path}.detail", f"标识 {key} 与成果 {keys.get(key)} 重复")
        keys[key] = work["id"]
        if kind == "paper":
            compare(detail["doi"], key[1], f"{path}.detail.doi")
        assignment = child(work, "domain_assignment", path)
        domain = reference(assignment, "domain_id", tables["domains"], f"{path}.domain_assignment")
        reference(assignment, "reviewer_id", tables["accounts"], f"{path}.domain_assignment")
        compare(assignment.get("is_primary"), True, f"{path}.domain_assignment.is_primary")
        authors = check_credits(work, path, tables, seen)
        check_sources(work, path, key, authors, domain, batches)
        if i == 0:
            origins = {s["source_id"] for s in work["sources"]}
            check(len(origins) == 2, f"{path}.sources", "首篇论文应保留两处不同来源")

    compare(counts(data), expected_counts(name), "counts")
    compare(dict(Counter(w["type"] for w in data["achievements"])), SIZES[name].works, "achievements.type")
    if batches.remaining:
        batch_id, row_no = min(batches.remaining)
        raise ValueError(f"tasks 批次 {batch_id} 第 {row_no} 行缺少原件")
    check_workflows(data, tables, seen)
    return len(keys)


def validate_dataset(root: Path, name: str) -> int:
    digests = {}

    def read(relative: str) -> Row:
        content = (root / relative).read_bytes()
        try:
            payload = json.loads(content)
        except ValueError as exc:
            raise ValueError(f"{relative} 无法解析 JSON，{exc}") from exc
        check(isinstance(payload, dict), relative, "应为 JSON 对象")
        digests[relative] = sha256(content).hexdigest()
        return payload

    # 先定位损坏的业务关联，再检查整个文件的摘要。
    data = read(f"{name}/data.json")
    total = validate_data(name, data)
    for path, expected in companion_files(Catalog(name), data).items():
        compare(read(path), expected, path)
    path = f"{name}/manifest.json"
    expected_manifest = manifest(name, digests.copy())
    compare(read(path), expected_manifest, path)
    return total


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=[*SIZES, "all"], nargs="?", default="all")
    parser.add_argument("--output-dir", type=Path, default=ROOT, help="已生成的样本根目录")
    args = parser.parse_args()
    for name in SIZES if args.dataset == "all" else [args.dataset]:
        try:
            total = validate_dataset(args.output_dir, name)
        except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError, StopIteration) as exc:
            print(f"{name} 校验失败，{exc}", file=sys.stderr)
            return 1
        print(f"{name} 校验通过，去重后可公开检索的成果共 {total} 项")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
