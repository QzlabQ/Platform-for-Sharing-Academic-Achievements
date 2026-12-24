"""验证性能集、异常样本和最小集副本中的错误定位。"""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from catalog import raw_bytes
from generate import ROOT, encode, render
from validate import validate_data, validate_dataset


class PerformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files = render("performance")
        cls.data = json.loads(files["performance/data.json"])
        cls.anomalies = json.loads(files["performance/anomalies.json"])
        cls.manifest = files["performance/manifest.json"]

    def test_public_baseline_and_batches(self):
        self.assertEqual(validate_data("performance", self.data), 10000)
        self.assertEqual(self.manifest, (ROOT / "performance/manifest.json").read_bytes())
        works = self.data["achievements"]
        public = {w["id"]: w["type"] for w in works
                  if w["visibility"] == "public" and w["review_status"] == "reviewed"}
        self.assertEqual(Counter(public.values()), dict(paper=7000, patent=1200, project=1200, award=600))
        self.assertEqual(sum(len(w["contributions"]) for w in works), 30000)
        batches = self.data["tasks"]
        sizes = [len(task["scope"]["record_ids"]) for task in batches]
        self.assertEqual(sum(sizes), 10001)
        self.assertLessEqual(max(sizes), 100)
        self.assertLessEqual(max(t["finished_at"] for t in batches), min(w["updated_at"] for w in works))
        first, second = works[0]["sources"]
        self.assertNotEqual(first["source_id"], second["source_id"])
        normalized = second["raw"]["doi"].strip().lower().removeprefix("https://doi.org/")
        self.assertEqual(first["raw"]["doi"], normalized)

    def test_anomalies_are_separate_and_replayable(self):
        works = self.data["achievements"]
        original = works[0]["sources"][0]
        batch = self.anomalies
        self.assertEqual(batch["expected_public_total"], 10000)
        self.assertNotIn(batch["batch_id"], {t["batch_id"] for t in self.data["tasks"]})
        self.assertEqual(batch["source_id"], original["source_id"])
        rows = batch["rows"]
        for i, row in enumerate(rows, 1):
            self.assertEqual(row["row_no"], i)
            self.assertEqual(row["digest"], sha256(raw_bytes(row["raw"])).hexdigest())
        missing_title, missing_url, replay, pending, withdrawn = rows
        self.assertEqual(missing_title["raw"]["title"], "")
        self.assertEqual(missing_url["source_url"], "")
        for row in (missing_title, missing_url):
            self.assertEqual(row["expected"], {"result": "rejected", "errors": ["SCHEMA_INVALID"]})
        for field in ("source_record_id", "digest", "raw"):
            self.assertEqual(replay[field], original[field])
        self.assertEqual(replay["expected"]["result"], "duplicate")
        self.assertEqual(replay["expected"]["record_id"], original["id"])
        self.assertEqual(replay["expected"]["last_seen_at"], batch["collected_at"])
        public_ids = {w["id"] for w in works}
        for row, status, version in ((pending, "pending", 1), (withdrawn, "reviewed", 2)):
            state = row["achievement"]
            self.assertNotIn(state["id"], public_ids)
            self.assertEqual((state["review_status"], state["visibility"], state["record_version"]),
                             (status, "private", version))
            self.assertFalse(row["expected"]["searchable"])


class ValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = render("minimal")

    def setUp(self):
        self.data = json.loads(self.files["minimal/data.json"])

    def write_sample(self, root: Path) -> None:
        for relative, content in self.files.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

    def write_with_digest(self, root: Path, relative: str, payload: dict) -> None:
        content = encode(payload)
        (root / relative).write_bytes(content)
        manifest = json.loads(self.files["minimal/manifest.json"])
        manifest["sha256"][relative] = sha256(content).hexdigest()
        (root / "minimal/manifest.json").write_bytes(encode(manifest))

    def assert_invalid_record(self, table: str, index: int, field: str, value: object) -> None:
        row = self.data[table][index]
        with tempfile.TemporaryDirectory() as output, patch.dict(row, {field: value}):
            root = Path(output)
            self.write_sample(root)
            self.write_with_digest(root, "minimal/data.json", self.data)
            with self.assertRaises(ValueError) as failure:
                validate_dataset(root, "minimal")
            for detail in (f"{table}[{index}]", row["id"], field):
                self.assertIn(detail, str(failure.exception))

    def test_task_config_version_belongs_to_its_source(self):
        # 两个来源使用不同版本时，另一来源已有的版本也不能用于本任务。
        self.data["sources"][0]["config_version"] = "2"
        self.data["tasks"][0]["config_version"] = "2"
        validate_data("minimal", self.data)
        for version in ("2", "missing", None):
            with self.subTest(version=version):
                self.assert_invalid_record("tasks", 1, "config_version", version)
        self.assert_invalid_record("sources", 0, "config_version", "  ")

    def test_receipt_numbers_are_unique_uuids(self):
        duplicate = self.data["corrections"][0]["receipt_no"]
        for receipt in (duplicate, "invalid", None):
            with self.subTest(receipt=receipt):
                self.assert_invalid_record("corrections", 1, "receipt_no", receipt)

    def test_correction_target_type_matches_target_id(self):
        for kind in ("scholar", "institution", "portal", "contribution", "unknown", None):
            with self.subTest(kind=kind):
                self.assert_invalid_record("corrections", 0, "target_type", kind)
        self.assert_invalid_record("corrections", 0, "target_id", self.data["scholars"][0]["id"])

    def test_supported_correction_targets(self):
        work = self.data["achievements"][0]
        for kind, target in (
            ("achievement", work), ("scholar", self.data["scholars"][0]),
            ("institution", self.data["institutions"][0]), ("portal", self.data["portals"][1]),
            ("contribution", work["contributions"][0]),
        ):
            with self.subTest(kind=kind), patch.dict(self.data["corrections"][0],
                                                     target_type=kind, target_id=target["id"]):
                validate_data("minimal", self.data)

    def test_invalid_identifiers_positions_and_links(self):
        first, second = self.data["achievements"][:2]
        author, coauthor = first["contributions"]
        source, other_source = first["sources"]
        for row, key, value in (
            (first, "id", "bad-uuid"),
            (second, "id", first["id"]),
            (coauthor, "id", author["id"]),
            (coauthor, "position_no", 1),
            (coauthor, "position_no", 3),
            (coauthor, "institution_ids", first["institution_ids"]),
            (first, "institution_ids", author["institution_ids"]),
            (first, "primary_source_id", second["primary_source_id"]),
            (source, "source_id", other_source["source_id"]),
            (source, "row_no", 0),
            (source, "digest", "0" * 64),
            (source, "last_seen_at", "2000-01-01T00:00:00Z"),
            (source, "raw_ref", "  "),
            (first, "review_status", "pending"),
            (first, "visibility", "private"),
            (first, "record_version", 0),
            (first, "year", 2030),
            (self.data["domains"][1], "parent_id", first["id"]),
            (self.data["domains"][1], "enabled", False),
            (self.data["portals"][0]["items"][0], "visibility", "private"),
        ):
            with self.subTest(key=key, value=value), patch.dict(row, {key: value}):
                with self.assertRaises(ValueError):
                    validate_data("minimal", self.data)

    def test_missing_objects_identify_the_work(self):
        work = self.data["achievements"][7]
        for row, field in ((work, "sources"), (work, "detail"), (work["sources"][0], "raw")):
            with self.subTest(field=field), patch.dict(row):
                del row[field]
                with self.assertRaises(ValueError) as failure:
                    validate_data("minimal", self.data)
                self.assertIn(work["id"], str(failure.exception))
                self.assertIn(field, str(failure.exception))

    def test_duplicate_business_identifiers_with_distinct_uuids(self):
        identifiers = {
            "paper": ("doi",), "patent": ("application_no",),
            "project": ("approval_no",), "award": ("award_year", "award_no"),
        }
        for kind, fields in identifiers.items():
            with self.subTest(kind=kind):
                data = json.loads(self.files["minimal/data.json"])
                first, second = [w for w in data["achievements"] if w["type"] == kind][:2]
                source, = second["sources"]
                # 同步原件和摘要，确保错误来自正式编号重复。
                for field in fields:
                    second["detail"][field] = source["raw"][field] = first["detail"][field]
                if kind == "award":
                    second["year"] = source["raw"]["year"] = first["year"]
                source["digest"] = sha256(raw_bytes(source["raw"])).hexdigest()
                with self.assertRaises(ValueError):
                    validate_data("minimal", data)

    def test_missing_achievement(self):
        self.data["achievements"].pop()
        with self.assertRaises(ValueError):
            validate_data("minimal", self.data)

    def test_changed_expectation_with_matching_digest(self):
        with tempfile.TemporaryDirectory() as output:
            root = Path(output)
            self.write_sample(root)
            validate_dataset(root, "minimal")
            relative = "scenarios/search/minimal.json"
            case = json.loads(self.files[relative])
            case["steps"][1]["expected"]["public_total"] = 30
            self.write_with_digest(root, relative, case)
            with self.assertRaises(ValueError):
                validate_dataset(root, "minimal")

    def test_cli_locates_broken_scholar_reference_without_rewriting(self):
        with tempfile.TemporaryDirectory() as output:
            root = Path(output)
            self.write_sample(root)
            work = self.data["achievements"][7]
            work["contributions"][1]["scholar_id"] = self.data["institutions"][0]["id"]
            path = root / "minimal/data.json"
            broken = encode(self.data)
            path.write_bytes(broken)
            result = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(Path(__file__).with_name("validate.py")),
                 "minimal", "--output-dir", output],
                capture_output=True, encoding="utf-8",
            )
            message = result.stdout + result.stderr
            self.assertEqual(result.returncode, 1, message)
            self.assertNotIn("Traceback", message)
            for detail in (work["id"], "contributions[1]", "scholar_id"):
                self.assertIn(detail, message)
            self.assertEqual(path.read_bytes(), broken)


if __name__ == "__main__":
    unittest.main()
