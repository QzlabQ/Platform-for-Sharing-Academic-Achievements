"""检查 DBLP 交集筛选、模拟目录隔离和导入文件的版本摘要。"""

from __future__ import annotations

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


class SimulatedPreparationTests(unittest.TestCase):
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
