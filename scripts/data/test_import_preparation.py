"""检查 DBLP 交集筛选、模拟目录隔离和导入文件的版本摘要。"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from import_preparation import (
    DEFAULT_SIMULATED_OUTPUT,
    D02_MD5,
    MAX_FILE_BYTES,
    ROOT,
    prepare_dblp,
    prepare_simulated,
)


SOURCES = ROOT / "tests/fixtures/sources"
IMPORTS = ROOT / "tests/fixtures/imports"


def directory_snapshot(directory: Path) -> dict[str, bytes]:
    return {
        path.name: path.read_bytes()
        for path in directory.iterdir()
        if path.is_file()
    }


class DblpPreparationTests(unittest.TestCase):
    def test_filters_doi_and_resolves_snapshot_entities(self):
        fixture = IMPORTS / "dblp"
        snapshot = fixture / "sample.xml"
        dtd = fixture / "dblp.dtd"
        papers = SOURCES / "public.json"
        expected_md5 = hashlib.md5(snapshot.read_bytes(), usedforsecurity=False).hexdigest()
        expected_dtd_md5 = hashlib.md5(dtd.read_bytes(), usedforsecurity=False).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            archived = output_dir / "snapshot.xml.gz"
            with gzip.open(archived, "wb") as stream:
                stream.write(snapshot.read_bytes())
            expected_archived_md5 = hashlib.md5(
                archived.read_bytes(),
                usedforsecurity=False,
            ).hexdigest()

            manifest = prepare_dblp(
                archived,
                dtd,
                papers,
                output_dir,
                expected_md5=expected_archived_md5,
                expected_dtd_md5=expected_dtd_md5,
            )

            output = (output_dir / "D02-dblp.csv").read_text(encoding="utf-8")
            saved = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))

        self.assertEqual(output.count("\n"), 2)
        self.assertIn("conf/fat/BenderGMS21", output)
        self.assertIn("Müller, Anna|Gebru, Timnit", output)
        self.assertIn("10.1145/3442188.3445922", output)
        self.assertNotIn("journals/not-selected", output)
        d02 = manifest["files"]["D02"]
        self.assertEqual(d02["source_version"], "10.4230/dblp.xml.2024-11-04")
        self.assertIs(d02["simulated"], False)
        self.assertEqual(d02["selection"]["paper_doi_count"], 1)
        self.assertEqual(d02["selection"]["records_scanned"], 2)
        self.assertEqual(d02["output"]["record_count"], 1)
        self.assertEqual(saved, manifest)
        self.assertNotEqual(expected_md5, expected_archived_md5)

    def test_rejects_wrong_snapshot_checksum_before_writing_output(self):
        fixture = IMPORTS / "dblp"
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            with self.assertRaisesRegex(ValueError, "MD5"):
                prepare_dblp(
                    fixture / "sample.xml",
                    fixture / "dblp.dtd",
                    SOURCES / "public.json",
                    output_dir,
                    expected_md5="0" * 32,
                    expected_dtd_md5=hashlib.md5(
                        (fixture / "dblp.dtd").read_bytes(),
                        usedforsecurity=False,
                    ).hexdigest(),
                )
            self.assertEqual(list(output_dir.iterdir()), [])
        self.assertEqual(D02_MD5, "4704eba906c1eb8f745e655d9380ac05")

    def test_rejects_wrong_dtd_checksum_before_writing_output(self):
        fixture = IMPORTS / "dblp"
        snapshot = fixture / "sample.xml"
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            with self.assertRaisesRegex(ValueError, "DTD MD5"):
                prepare_dblp(
                    snapshot,
                    fixture / "dblp.dtd",
                    SOURCES / "public.json",
                    output_dir,
                    expected_md5=hashlib.md5(
                        snapshot.read_bytes(),
                        usedforsecurity=False,
                    ).hexdigest(),
                    expected_dtd_md5="0" * 32,
                )
            self.assertEqual(list(output_dir.iterdir()), [])

    def test_journal_records_use_the_venue_column(self):
        fixture = IMPORTS / "dblp"
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            snapshot = project / "journal.xml"
            snapshot.write_text(
                (fixture / "sample.xml").read_text(encoding="utf-8")
                .replace("inproceedings", "article")
                .replace("booktitle", "journal"),
                encoding="utf-8",
            )
            expected_md5 = hashlib.md5(
                snapshot.read_bytes(),
                usedforsecurity=False,
            ).hexdigest()
            expected_dtd_md5 = hashlib.md5(
                (fixture / "dblp.dtd").read_bytes(),
                usedforsecurity=False,
            ).hexdigest()

            prepare_dblp(
                snapshot,
                fixture / "dblp.dtd",
                SOURCES / "public.json",
                project / "output",
                expected_md5=expected_md5,
                expected_dtd_md5=expected_dtd_md5,
            )

            output = (project / "output" / "D02-dblp.csv").read_text(encoding="utf-8")
            self.assertIn("Proceedings of the 2021 ACM Conference", output)

    def test_committed_approved_output_has_full_snapshot_provenance(self):
        approved = IMPORTS / "approved"
        manifest = json.loads((approved / "manifest.json").read_text(encoding="utf-8"))
        d02 = manifest["files"]["D02"]
        output = approved / "D02-dblp.csv"
        content = output.read_bytes()
        with output.open(encoding="utf-8", newline="") as stream:
            row, = list(csv.DictReader(stream))

        self.assertEqual(manifest["scope"], "approved")
        self.assertIs(d02["simulated"], False)
        self.assertEqual(d02["source_version"], "10.4230/dblp.xml.2024-11-04")
        self.assertEqual(d02["raw_input"]["bytes"], 911_652_042)
        self.assertEqual(d02["raw_input"]["md5"], "4704eba906c1eb8f745e655d9380ac05")
        self.assertEqual(
            d02["raw_input"]["sha256"],
            "5c9d58878909e99dd12f33e3f7be2108ffdf55cf46b8195f82055168a87fe314",
        )
        self.assertEqual(d02["dtd"]["md5"], "96e4283e71886dec2173718957293648")
        self.assertEqual(d02["selection"]["records_scanned"], 7_243_151)
        self.assertEqual(d02["selection"]["paper_doi_count"], 1)
        self.assertEqual(d02["selection"]["rejected"], [])
        self.assertEqual(d02["output"]["record_count"], 1)
        self.assertEqual(len(content), d02["output"]["bytes"])
        self.assertEqual(hashlib.sha256(content).hexdigest(), d02["output"]["sha256"])
        self.assertNotIn(b"\r\n", content)
        self.assertEqual(row["source_record_id"], "conf/fat/BenderGMS21")
        self.assertEqual(
            row["authors"],
            "Emily M. Bender|Timnit Gebru|Angelina McMillan-Major|Shmargaret Shmitchell",
        )
        self.assertEqual(row["doi"], "10.1145/3442188.3445922")


class SimulatedPreparationTests(unittest.TestCase):
    def test_json_lines_and_manifest_use_lf_and_current_hashes(self):
        attributes = (IMPORTS.parent / ".gitattributes").read_text(encoding="utf-8")
        self.assertIn("*.jsonl text eol=lf", attributes)
        self.assertIn("*.csv text eol=lf", attributes)
        manifest = json.loads(
            (IMPORTS / "simulated" / "manifest.json").read_text(encoding="utf-8")
        )
        for path in sorted((SOURCES / "mock").glob("*.jsonl")) + sorted(
            (IMPORTS / "simulated").glob("*.jsonl")
        ):
            with self.subTest(path=path):
                content = path.read_bytes()
                self.assertNotIn(b"\r\n", content)
                self.assertTrue(content.endswith(b"\n"))
        for code, source_name in (("D05", "D05.jsonl"), ("D06", "D06.jsonl"), ("D07", "D07.jsonl")):
            with self.subTest(code=code):
                content = (SOURCES / "mock" / source_name).read_bytes()
                self.assertEqual(
                    manifest["files"][code]["raw_input"]["sha256"],
                    hashlib.sha256(content).hexdigest(),
                )

    def test_prepares_separate_simulated_files_with_checksums(self):
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            manifest = prepare_simulated(SOURCES / "mock", output_dir)

            self.assertEqual(manifest["scope"], "simulated-only")
            self.assertEqual(set(manifest["files"]), {"D05", "D06", "D07"})
            for code, entry in manifest["files"].items():
                self.assertIs(entry["simulated"], True)
                output = output_dir / entry["output"]["file"]
                content = output.read_bytes()
                self.assertEqual(len(content), entry["output"]["bytes"])
                self.assertEqual(hashlib.sha256(content).hexdigest(), entry["output"]["sha256"])
                records = [
                    json.loads(line)
                    for line in content.decode("utf-8").splitlines()
                ]
                self.assertEqual(len(records), entry["output"]["record_count"])
                self.assertTrue(all(row["source_name"].startswith("模拟") for row in records))
                self.assertNotIn("D02", entry["output"]["file"])
                self.assertLessEqual(len(content), MAX_FILE_BYTES)

            d05 = (output_dir / "D05-projects.jsonl").read_text(encoding="utf-8")
            d06 = (output_dir / "D06-patents.jsonl").read_text(encoding="utf-8")
            d07 = (output_dir / "D07-awards.jsonl").read_text(encoding="utf-8")
            self.assertIn('"principal":"模拟林甲"', d05)
            self.assertIn('"inventors":["模拟林甲","模拟周乙"]', d06)
            self.assertIn('"recipients":["模拟林甲","模拟周乙"]', d07)

    def test_rejects_real_person_in_simulated_catalog(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "sources"
            shutil.copytree(SOURCES / "mock", source)
            path = source / "D05.jsonl"
            project = json.loads(path.read_text(encoding="utf-8"))
            project["principal"] = "真实姓名"
            path.write_text(json.dumps(project, ensure_ascii=False) + "\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "fictional person"):
                prepare_simulated(source, Path(directory) / "output")

    def test_rejects_wrong_structures_for_people_organizations_and_identifiers(self):
        cases = (
            ("D05", "principal", {"name": "未标记姓名"}),
            ("D05", "institutions", "模拟大学"),
            ("D06", "inventors", [{"name": "未标记姓名"}]),
            ("D06", "application_no", {"value": "SIM-CN-01"}),
            ("D07", "recipients", {"first": "未标记姓名"}),
            ("D07", "nominator", ["模拟科学协会"]),
        )
        for code, field, value in cases:
            with self.subTest(code=code, field=field), tempfile.TemporaryDirectory() as directory:
                source = Path(directory) / "sources"
                shutil.copytree(SOURCES / "mock", source)
                path = source / f"{code}.jsonl"
                rows = [
                    json.loads(line)
                    for line in path.read_text(encoding="utf-8").splitlines()
                ]
                rows[0][field] = value
                path.write_text(
                    "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                    encoding="utf-8",
                )

                with self.assertRaises((ValueError, TypeError)):
                    prepare_simulated(source, Path(directory) / "output")

    def test_rejects_unknown_nested_person_field(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "sources"
            shutil.copytree(SOURCES / "mock", source)
            path = source / "D05.jsonl"
            project = json.loads(path.read_text(encoding="utf-8"))
            project["collaborator"] = {"name": "未标记姓名"}
            path.write_text(json.dumps(project, ensure_ascii=False) + "\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "missing=.*extra=.*collaborator"):
                prepare_simulated(source, Path(directory) / "output")

    def test_late_validation_failure_preserves_existing_output_and_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "sources"
            output = Path(directory) / "output"
            shutil.copytree(SOURCES / "mock", source)
            prepare_simulated(source, output)
            before = directory_snapshot(output)
            path = source / "D07.jsonl"
            award = json.loads(path.read_text(encoding="utf-8"))
            award["recipients"] = {"first": {"name": "未标记姓名"}}
            path.write_text(json.dumps(award, ensure_ascii=False) + "\n", encoding="utf-8")

            with self.assertRaises(ValueError):
                prepare_simulated(source, output)

            self.assertEqual(directory_snapshot(output), before)

    def test_commit_failure_rolls_back_files_and_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "output"
            prepare_simulated(SOURCES / "mock", output)
            before = directory_snapshot(output)
            original_replace = Path.replace

            def replace_with_manifest_failure(source: Path, target: Path) -> Path:
                if (
                    target.name == "manifest.json"
                    and source.name.startswith(".manifest.json.")
                    and source.name.endswith(".tmp")
                ):
                    raise OSError("simulated manifest replacement failure")
                return original_replace(source, target)

            with patch.object(Path, "replace", new=replace_with_manifest_failure):
                with self.assertRaisesRegex(OSError, "simulated manifest"):
                    prepare_simulated(SOURCES / "mock", output)

            self.assertEqual(directory_snapshot(output), before)

    def test_rejects_file_over_import_limit(self):
        with tempfile.TemporaryDirectory() as directory, patch(
            "import_preparation.MAX_FILE_BYTES",
            32,
        ):
            with self.assertRaisesRegex(ValueError, "between 1 and 32 bytes"):
                prepare_simulated(SOURCES / "mock", Path(directory))

    def test_committed_simulated_outputs_are_current(self):
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            prepare_simulated(SOURCES / "mock", output_dir)
            for name in (
                "D05-projects.jsonl",
                "D06-patents.jsonl",
                "D07-awards.jsonl",
                "manifest.json",
            ):
                self.assertEqual(
                    (output_dir / name).read_bytes(),
                    (DEFAULT_SIMULATED_OUTPUT / name).read_bytes(),
                    name,
                )


if __name__ == "__main__":
    unittest.main()
