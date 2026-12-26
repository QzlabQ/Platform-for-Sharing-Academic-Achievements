"""DATA-04 的抽样与双人复核流程。测试判断只在临时目录中使用。"""

from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from annotation_samples import KINDS, ROOT, build, check, fixtures
from annotations import REVIEW, UNTAGGED, compare, finalize, prepare, provisional


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.reader(stream))


def write(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows(rows)


def identifier(record):
    if "doi" in record:
        return re.sub(r"^(https://doi.org/|doi:)", "", (record["doi"] or "").lower())
    return record["orcid"]


class SampleTests(unittest.TestCase):
    def test_pinned_inputs_and_distinct_pairs(self):
        pairs, splits = build()
        check(pairs, ROOT)
        self.assertEqual(len(splits), 400)
        self.assertEqual(Counter(p["kind"] for p in pairs), {"achievement": 200, "scholar": 200})
        unique, records = set(), {}
        for pair in pairs:
            self.assertEqual(set(pair), {"pair_id", "kind", "left", "right"})
            a, b = pair["left"], pair["right"]
            self.assertNotEqual(a["source"], b["source"])
            unique.add(frozenset([a["record_id"], b["record_id"]]))
            for side in (a, b):
                self.assertEqual(records.setdefault(side["record_id"], side), side)
                self.assertTrue(side["source"].startswith("模拟"))
                self.assertIn(".example.invalid/", side["source_url"])
                if side.get("orcid"):
                    digits = side["orcid"].replace("-", "")
                    self.assertRegex(digits, r"^\d{15}[\dX]$")
                    check_digit = 10 if digits[-1] == "X" else int(digits[-1])
                    weighted = sum(int(d) * 2 ** (15 - i) for i, d in enumerate(digits[:-1]))
                    self.assertEqual((weighted + check_digit) % 11, 1)
        self.assertEqual(len(unique), 400)
        self.assertEqual(len(records), 600)
        with TemporaryDirectory() as tmp:
            for filename, content in fixtures(pairs).items():
                (Path(tmp) / filename).write_bytes(content)
            (Path(tmp) / "pairs.jsonl").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "pairs.jsonl"):
                check(pairs, Path(tmp))

    def test_t02_t04_t28_and_no_object_leaks_between_partitions(self):
        pairs, splits = build()
        seen = {}
        for kind in KINDS:
            for part, size in (("tuning", 140), ("holdout", 60)):
                rows = [p for p in pairs if p["kind"] == kind and splits[p["pair_id"]] == part]
                self.assertEqual(len(rows), size)
                features = set()
                for row in rows:
                    a, b = row["left"], row["right"]
                    for record in (a, b):
                        for value in (record["record_id"], identifier(record),
                                      record.get("raw_name"), record.get("title")):
                            if value:
                                self.assertEqual(seen.setdefault(value, part), part)
                    x, y = identifier(a), identifier(b)
                    if not x or not y:
                        features.add("missing")
                    elif x == y:
                        features.add("match")
                    else:
                        features.add("conflict")
                    if kind == "achievement":
                        if a["title"] == b["title"] and x and y and x != y:
                            features.add("same_title")
                        if a["title"] != b["title"] and x and x == y:
                            features.add("near_title")
                    else:
                        if a["raw_name"] == b["raw_name"] and x and y and x != y:
                            features.add("namesake")
                        if a["institution"] != b["institution"] and x and x == y:
                            features.add("moved")
                expected = ({"same_title", "near_title"} if kind == "achievement"
                            else {"namesake", "moved"})
                self.assertEqual(features, expected | {"match", "conflict", "missing"})


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name) / "round"
        self.pairs, self.splits = build()
        prepare(self.directory, self.pairs)
        self.a, self.b = [self.directory / f"review-{slot}.csv" for slot in "AB"]
        self.conflicts = self.directory / "comparison/disagreements.csv"
        self.final = self.directory / "final"

    def fill(self):
        # 用与原件内容无关的测试判断验证表格处理，不生成参考答案。
        marks = {p["pair_id"]: ("same" if i % 2 else "different") for i, p in enumerate(self.pairs)}
        for path in (self.a, self.b):
            rows = read(path)
            for row in rows[1:]:
                row[-2:] = [marks[row[0]], "测试依据，保留原文 " + path.stem]
            write(path, rows)

    def compare(self):
        compare(self.directory, self.pairs, ["first", "second"])

    def finish(self):
        finalize(self.directory, self.pairs, self.splits)

    def mixed_inputs(self):
        rows = read(self.a)[1:]
        tagged = self.directory / "mixed.csv"
        untagged = self.directory / "untagged.csv"
        write(tagged, [list(REVIEW), [*rows[0][:5], "same", "甲依据"],
                       [*rows[0][:4], "B", "different", "乙依据"],
                       [*rows[1][:4], "B", "different", "仅有乙"],
                       [*rows[2][:5], "same", "同意甲"],
                       [*rows[2][:4], "B", "same", "同意乙"]])
        write(untagged, [list(UNTAGGED), [*rows[3][:4], "unsure", "缺少证据"],
                         *[[*row[:4], "same", "人工依据"] for row in rows[4:]]])
        return [tagged, untagged]

    def test_provisional_restores_only_explicit_slots_and_keeps_originals(self):
        inputs = self.mixed_inputs()
        originals = {path: path.read_bytes() for path in [*inputs, self.a, self.b]}
        provisional(self.directory, self.pairs, self.splits, inputs)
        folder = self.directory / "provisional"
        manifest = json.loads((folder / "manifest.json").read_bytes())
        self.assertTrue(manifest["provisional"])
        self.assertEqual(manifest["reviews_by_source"],
                         {"human-A": 2, "human-B": 3, "human-unassigned": 397})
        self.assertEqual(manifest["status_counts"],
                         {"双表一致": 1, "判断不一致": 1, "存疑": 1, "单份判断": 397})
        for path in inputs:
            self.assertEqual(manifest["input_sha256"][path.name], sha256(originals[path]).hexdigest())
        a, b = [read(folder / path.name) for path in (self.a, self.b)]
        self.assertEqual(a[1][-2:], ["same", "甲依据"])
        self.assertEqual(a[2][-2:], ["", ""])
        self.assertEqual(len(read(folder / "unassigned.csv")), 398)
        for row in read(folder / "summary.csv")[1:]:
            left, right = a[int(row[5])-1], b[int(row[6])-1]
            self.assertEqual(left[:4], row[:4])
            self.assertEqual(right[:4], row[:4])
            self.assertEqual(row[7:11], left[-2:] + right[-2:])
            if row[11]:
                self.assertEqual(row[7:11], [""] * 4)
        self.assertEqual({p: p.read_bytes() for p in originals}, originals)
        with self.assertRaisesRegex(ValueError, "判断或依据"):
            compare(folder, self.pairs, ["one", "two"])
        with self.assertRaisesRegex(ValueError, "已存在"):
            provisional(self.directory, self.pairs, self.splits, inputs)

    def test_provisional_preserves_evidence_and_excludes_disagreements(self):
        inputs = self.mixed_inputs()
        provisional(self.directory, self.pairs, self.splits, inputs)
        folder = self.directory / "provisional"
        manifest = json.loads((folder / "manifest.json").read_bytes())
        data = {path: read(path) for path in inputs}
        tagged = {r[0] for r in data[inputs[0]][1:]}
        pending = {read(self.a)[i][0] for i in (1, 4)}
        seen = set()
        for part in ("pending", "tuning", "holdout"):
            content = (folder / f"{part}.jsonl").read_bytes()
            self.assertEqual(sha256(content).hexdigest(), manifest["sha256"][f"{part}.jsonl"])
            for row in map(json.loads, content.splitlines()):
                key = row["pair_id"]
                self.assertNotIn(key, seen)
                seen.add(key)
                self.assertEqual(row["split"], self.splits[key])
                self.assertEqual(key in pending, part == "pending")
                if part == "pending":
                    self.assertIsNone(row["decision"])
                else:
                    self.assertEqual(part, row["split"])
                    self.assertIn(row["decision"], {"same", "different"})
                for entry in row["reviews"].values():
                    source = self.directory / entry["file"]
                    self.assertEqual(entry["file"], inputs[0 if key in tagged else 1].name)
                    self.assertEqual(data[source][entry["line"] - 1][-2:],
                                     [entry["decision"], entry["reason"]])
        self.assertEqual(seen, set(self.splits))
        self.assertFalse(self.final.exists())

    def test_provisional_refuses_missing_duplicate_or_misidentified_rows(self):
        inputs = self.mixed_inputs()
        for file in inputs:
            rows = read(file)
            for bad in (rows[:-2], rows + [rows[1]],
                        [rows[0], [*rows[1][:2], "改动", *rows[1][3:]], *rows[2:]],
                        [rows[0], [*rows[1][:-1], "=1"], *rows[2:]]):
                write(file, bad)
                with self.assertRaises(ValueError):
                    provisional(self.directory, self.pairs, self.splits, inputs)
                self.assertFalse((self.directory / "provisional").exists())
            write(file, rows)
        rows = read(inputs[0])
        rows[1][4] = "X"
        write(inputs[0], rows)
        with self.assertRaisesRegex(ValueError, "表号无效"):
            provisional(self.directory, self.pairs, self.splits, inputs)

    def test_blind_sheets_and_no_overwrite(self):
        a, b = read(self.a), read(self.b)
        self.assertEqual(a[0], list(REVIEW))
        self.assertEqual(len(a), 401)
        self.assertEqual(sorted(row[:4] for row in a), sorted(row[:4] for row in b))
        self.assertNotEqual([row[0] for row in a], [row[0] for row in b])
        self.assertTrue(all(r[-2:] == ["", ""] for r in a[1:] + b[1:]))
        with self.assertRaisesRegex(ValueError, "判断或依据"):
            self.compare()
        self.fill()
        with self.assertRaisesRegex(ValueError, "已存在"):
            prepare(self.directory, self.pairs)
        self.assertTrue(read(self.a)[1][-1])

    def test_rejects_invalid_or_copied_review(self):
        self.fill()
        with self.assertRaisesRegex(ValueError, "不同复核人"):
            compare(self.directory, self.pairs, ["one", " ONE "])
        rows = read(self.b)
        for bad in (rows[:-1], rows + [rows[1]], read(self.a)):
            write(self.b, bad)
            with self.assertRaises(ValueError):
                self.compare()
        for index, value in ((1, "改动"), (2, "改动"), (-2, "yes"), (-1, " "), (-1, "=1")):
            changed = [row.copy() for row in rows]
            changed[1][index] = value
            write(self.b, changed)
            with self.assertRaises(ValueError):
                self.compare()
        self.assertFalse(self.conflicts.exists())

    def test_conflicting_and_uncertain_reviews_need_resolutions(self):
        self.fill()
        a, b = read(self.a), read(self.b)
        by_id = {row[0]: row for row in b[1:]}
        a[1][-2], by_id[a[1][0]][-2] = "same", "different"
        a[2][-2], by_id[a[2][0]][-2] = "unsure", "unsure"
        a[3][-2] = "unsure"
        write(self.a, a)
        write(self.b, b)
        self.compare()
        decisions = read(self.conflicts)
        self.assertEqual({row[0] for row in decisions[1:]}, {row[0] for row in a[1:4]})
        with self.assertRaises(ValueError):
            self.finish()
        self.assertFalse(self.final.exists())
        for row in decisions[1:]:
            row[-2:] = ["different", "测试复议依据"]
        write(self.conflicts, decisions[:-1])
        with self.assertRaisesRegex(ValueError, "缺少"):
            self.finish()
        write(self.conflicts, decisions)
        self.finish()
        manifest = json.loads((self.final / "manifest.json").read_bytes())
        self.assertEqual(manifest["resolved"], 3)
        self.assertEqual(manifest["reviewers"], ["first", "second"])
        outputs = {}
        for part, count in (("tuning", 280), ("holdout", 120)):
            path = self.final / (part + ".jsonl")
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), manifest["sha256"][path.name])
            rows = list(map(json.loads, path.read_bytes().splitlines()))
            self.assertEqual(len(rows), count)
            for row in rows:
                self.assertEqual(self.splits[row["pair_id"]], part)
                outputs[row["pair_id"]] = row
        reviewed = outputs[a[1][0]]
        self.assertEqual([r["decision"] for r in reviewed["reviews"]], ["same", "different"])
        self.assertEqual(reviewed["resolution"]["reason"], "测试复议依据")
        self.assertEqual(reviewed["decision"], "different")
        with self.assertRaisesRegex(ValueError, "已存在"):
            self.finish()

    def test_consensus_and_changes_after_comparison(self):
        self.fill()
        self.compare()
        self.assertEqual(len(read(self.conflicts)), 1)
        before = self.a.read_bytes()
        rows = read(self.a)
        rows[1][-1] = "改写"
        write(self.a, rows)
        with self.assertRaisesRegex(ValueError, "原判发生变化"):
            self.finish()
        self.a.write_bytes(before)
        self.finish()

    def test_rejects_single_class_set(self):
        self.fill()
        for path in (self.a, self.b):
            rows = read(path)
            for row in rows[1:]:
                row[-2] = "same"
            write(path, rows)
        self.compare()
        with self.assertRaisesRegex(ValueError, "缺少匹配或非匹配"):
            self.finish()
        self.assertFalse(self.final.exists())
