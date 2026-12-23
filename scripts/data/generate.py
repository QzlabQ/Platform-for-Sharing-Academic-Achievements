"""生成 #29 的 minimal、development 数据与独立场景。仅写本地 JSON。"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import faker

from catalog import Catalog, LOCALE, SEED, SIZES, VERSION, Row, at
from scenarios import scenarios


ROOT = Path(__file__).resolve().parents[2] / "tests" / "fixtures"


def encode(payload: Row) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def render(name: str) -> dict[str, bytes]:
    catalog = Catalog(name)
    data = catalog.build()
    size = SIZES[name]
    works = data["achievements"]
    total = sum(size.works.values())
    expected = {
        "achievements": total, "contributions": total * 3, "source_records": total + 1,
        "scholars": size.scholars, "portals": size.scholars, "institutions": size.institutions,
        "domains": size.domains, "tasks": size.tasks, "claims": size.claims,
        "corrections": size.corrections, "notifications": size.claims + size.corrections,
        "accounts": size.claims + 6, "sources": 2,
    }
    actual = {key: len(rows) for key, rows in data.items() if isinstance(rows, list)}
    actual["contributions"] = sum(len(w["contributions"]) for w in works)
    actual["source_records"] = sum(len(w["sources"]) for w in works)
    if actual != expected or Counter(w["type"] for w in works) != size.works:
        raise ValueError(f"{name} 样本数量与约定不符：{actual}")

    files = {f"{name}/data.json": encode(data)}
    for topic, case in scenarios(catalog, data).items():
        files[f"scenarios/{topic}/{name}.json"] = encode(case)
    files[f"{name}/manifest.json"] = encode({
        "dataset": name, "version": VERSION, "simulated": True, "seed": SEED,
        "reference_time": at(0), "faker_version": faker.VERSION, "locale": LOCALE,
        "expected_by_type": size.works, "expected_counts": expected,
        "sha256": {path: sha256(content).hexdigest() for path, content in files.items()},
    })
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=[*SIZES, "all"], nargs="?", default="all")
    parser.add_argument("--output-dir", type=Path, default=ROOT, help="样本根目录")
    parser.add_argument("--check", action="store_true", help="重新计算并比对已有文件，不写入")
    args = parser.parse_args()
    failed = False
    for name in SIZES if args.dataset == "all" else [args.dataset]:
        for relative, content in render(name).items():
            path = args.output_dir / relative
            if args.check:
                # 开发集大文件按需生成。即使未生成，也会检查清单中的内容摘要。
                if relative == "development/data.json" and not path.exists():
                    continue
                if not path.is_file() or path.read_bytes() != content:
                    print(f"缺少文件或内容变化：{path}")
                    failed = True
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
        print(f"{name}  {sum(SIZES[name].works.values())} 项成果  {args.output_dir / name}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
