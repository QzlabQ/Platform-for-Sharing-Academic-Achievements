"""DATA-01 离线检查。只读登记草稿和接入样本。"""

import csv
import json
from pathlib import Path
import unittest
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "tests/fixtures/sources"
MOCK = SOURCES / "mock"
API_ENDPOINTS = {
    "D01": "https://api.openalex.org/works",
    "D03": "https://api.crossref.org/works",
}


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class SourceSamples(unittest.TestCase):
    def test_registration_is_disabled_by_default(self):
        drafts = read_json(ROOT / "docs/开发约定/来源登记.json")
        self.assertEqual(set(drafts), {f"D{i:02}" for i in range(1, 9)})
        for code, draft in drafts.items():
            with self.subTest(source=code):
                self.assertTrue(draft["source_name"].startswith(code))
                self.assertIs(draft["enabled"], False)
                self.assertNotIn("verified_at", draft)
                self.assertGreaterEqual(draft["min_interval_ms"], 1000)
                self.assertTrue(draft["license_note"].strip())
                if code in ("D04", "D08"):
                    self.assertTrue(draft["endpoint"].startswith("人工核验"))
                elif code in API_ENDPOINTS:
                    self.assertEqual(draft["endpoint"], API_ENDPOINTS[code])
                else:
                    self.assertTrue(draft["endpoint"].startswith("文件导入"))

    def test_public_extracts_share_doi_and_keep_date_precision(self):
        samples = read_json(SOURCES / "public.json")
        self.assertEqual(set(samples), {"D01", "D03"})
        for code, row in samples.items():
            self.assertTrue(row["license_note"].strip())
            self.assertTrue(row["collected_at"].endswith("Z"))
            self.assertTrue(row["source_url"].startswith(API_ENDPOINTS[code] + "/"))
            query = urlsplit(row["source_url"]).query
            self.assertIn(query, ("", "select=id,doi,title,publication_year,publication_date"))
        work = samples["D01"]["raw"]
        registration = samples["D03"]["raw"]["message"]
        self.assertEqual(work["id"], "https://openalex.org/" + samples["D01"]["source_record_id"])
        self.assertEqual(registration["DOI"], samples["D03"]["source_record_id"])
        self.assertEqual(set(work), {"id", "doi", "title", "publication_year", "publication_date"})
        self.assertEqual(set(registration),
                         {"DOI", "title", "published", "created", "container-title", "type"})
        self.assertEqual(work["doi"], "https://doi.org/" + registration["DOI"])
        self.assertEqual(work["publication_date"], "2021-03-01")
        self.assertEqual(registration["published"]["date-parts"], [[2021, 3]])

    def test_mock_paper_intersection_and_missing_ids(self):
        page = read_json(MOCK / "D01.json")
        first, second = page["results"]
        self.assertEqual(page["meta"]["count"], 2)
        self.assertEqual(len(first["authorships"][0]["institutions"]), 2)
        self.assertIsNone(second["doi"])
        self.assertIsNone(second["authorships"][0]["author"]["id"])
        with (MOCK / "D02.csv").open(encoding="utf-8", newline="") as stream:
            book, = csv.DictReader(stream)
        self.assertEqual(book["source_name"], "模拟D02")
        self.assertEqual(book["file_version"], "sim-v1")
        self.assertEqual(urlsplit(book["source_url"]).hostname, "data.invalid")
        self.assertEqual(book["authors"].split("|"),
                         [a["author"]["display_name"] for a in first["authorships"]])
        message = read_json(MOCK / "D03.json")["message"]
        self.assertEqual(message["container-title"], [book["venue"]])
        self.assertEqual(first["doi"], "https://doi.org/" + message["DOI"])
        self.assertEqual(book["doi"].casefold(), message["DOI"])

    def test_file_versions_and_document_identity(self):
        def rows(code: str) -> list[dict]:
            lines = (MOCK / f"{code}.jsonl").read_text(encoding="utf-8").splitlines()
            records = [json.loads(line) for line in lines]
            for row in records:
                self.assertEqual(row["source_name"], "模拟" + code)
                self.assertEqual(row["file_version"], "sim-v1")
                self.assertEqual(urlsplit(row["source_url"]).hostname, "data.invalid")
            return records

        project, = rows("D05")
        self.assertIsNone(project["start_year"])
        self.assertEqual(project["completion_year"], 2025)
        published, granted = rows("D06")
        for key in ("region", "application_no"):
            self.assertEqual(published[key], granted[key])
        self.assertNotEqual(published["source_record_id"], granted["source_record_id"])
        self.assertEqual([published["document_kind"], granted["document_kind"]], ["A", "B"])
        award, = rows("D07")
        self.assertEqual(award["award_year"], 2023)
        self.assertEqual(award["publication_date"][:4], "2024")
        self.assertEqual(len(award["recipients"]), 2)
        self.assertEqual(len(award["institutions"]), 2)

    def test_public_clues_leave_identity_unverified(self):
        case = read_json(MOCK / "manual.json")
        for code in ("D04", "D08"):
            self.assertEqual(case[code]["name"], case["applicant"])
            self.assertEqual(urlsplit(case[code]["source_url"]).hostname, "data.invalid")
        self.assertEqual(case["D04"]["affiliation"], case["D08"]["affiliation"])
        self.assertIs(case["identity_proof_verified"], False)
        self.assertEqual(case["expected"], "身份待核实")
