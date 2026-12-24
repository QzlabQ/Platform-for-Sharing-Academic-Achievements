"""仅验证生成的夹具及场景输入，不替代业务服务或数据库测试。"""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from uuid import UUID

from catalog import Catalog, raw_bytes
from generate import ROOT, render


class FixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = {}
        for name in ("minimal", "development"):
            files = render(name)
            data = json.loads(files[f"{name}/data.json"])
            cases = {path.split("/")[1]: json.loads(body)
                     for path, body in files.items() if path.startswith("scenarios/")}
            cls.samples[name] = data, cases

    def test_reproducible_and_pinned(self):
        for name in self.samples:
            catalog = Catalog(name)
            first = json.dumps(catalog.build(), ensure_ascii=False)
            self.assertEqual(first, json.dumps(catalog.build(), ensure_ascii=False))
            files = render(name)
            manifest = json.loads((ROOT / name / "manifest.json").read_bytes())
            self.assertEqual(manifest["seed"], 20261231)
            self.assertEqual(manifest["reference_time"], "2026-12-31T00:00:00Z")
            self.assertEqual(manifest["locale"], "zh_CN")
            self.assertEqual(manifest["sha256"].keys(), files.keys() - {f"{name}/manifest.json"})
            for path, digest in manifest["sha256"].items():
                self.assertEqual(sha256(files[path]).hexdigest(), digest, path)
                if path != "development/data.json":
                    self.assertEqual((ROOT / path).read_bytes(), files[path], path)

    def test_public_counts(self):
        for name, (data, _) in self.samples.items():
            works = data["achievements"]
            counts = Counter(w["type"] for w in works)
            expected = (18, 4, 4, 4) if name == "minimal" else (300, 80, 80, 40)
            self.assertEqual(tuple(counts[k] for k in ("paper", "patent", "project", "award")), expected)
            self.assertEqual(len({w["id"] for w in works}), sum(expected))
            self.assertTrue(all(w["visibility"] == "public" and w["review_status"] == "reviewed"
                                for w in works))
        dev, _ = self.samples["development"]
        self.assertEqual([len(dev[key]) for key in ("scholars", "portals", "institutions", "domains",
                                                    "claims", "tasks", "corrections", "notifications")],
                         [150, 150, 20, 25, 30, 10, 20, 50])
        self.assertEqual(sum(len(w["contributions"]) for w in dev["achievements"]), 1500)

    def test_references_and_provenance(self):
        for data, _ in self.samples.values():
            scholars = {s["id"]: s for s in data["scholars"]}
            orgs = {o["id"]: o["name"] for o in data["institutions"]}
            domains = {d["id"] for d in data["domains"]}
            tasks = {t["batch_id"]: t for t in data["tasks"]}
            source_ids = {s["id"] for s in data["sources"]}
            records, credits, dois = set(), set(), set()
            for work in data["achievements"]:
                self.assertEqual(str(UUID(work["id"])), work["id"])
                self.assertIn(work["domain_assignment"]["domain_id"], domains)
                self.assertEqual(work["primary_source_id"], work["sources"][0]["id"])
                if work["type"] == "paper":
                    doi = work["detail"]["doi"]
                    self.assertNotIn(doi, dois)
                    dois.add(doi)
                for source in work["sources"]:
                    self.assertNotIn(source["id"], records)
                    records.add(source["id"])
                    self.assertIn(source["source_id"], source_ids)
                    task = tasks[source["batch_id"]]
                    self.assertEqual(task["source_id"], source["source_id"])
                    ids = task["scope"]["record_ids"]
                    self.assertEqual(ids[source["row_no"] - 1], source["source_record_id"])
                    self.assertEqual(sha256(raw_bytes(source["raw"])).hexdigest(), source["digest"])
                raw = work["sources"][0]["raw"]
                assigned = set()
                for position, c in enumerate(work["contributions"], 1):
                    self.assertNotIn(c["id"], credits)
                    credits.add(c["id"])
                    self.assertEqual(position, c["position_no"])
                    self.assertEqual(c["raw_name"], scholars[c["scholar_id"]]["name"])
                    self.assertEqual(raw["authors"][position - 1]["institutions"],
                                     [orgs[k] for k in c["institution_ids"]])
                    assigned.update(c["institution_ids"])
                self.assertEqual(sorted(assigned), work["institution_ids"])
            self.assertEqual(len(records), sum(len(t["scope"]["record_ids"]) for t in tasks.values()))

    def test_cross_institution_and_withdrawal(self):
        # T-21、T-23、T-27、T-28。先核对基线数据，再检查预期变化量。
        for data, cases in self.samples.values():
            works = {w["id"]: w for w in data["achievements"]}
            work = works[cases["search"]["achievement_id"]]
            authors = {a["scholar_id"] for a in work["contributions"]}
            self.assertEqual((len(work["sources"]), len(authors), len(work["institution_ids"])), (2, 2, 2))
            self.assertEqual(sum(authors <= {c["scholar_id"] for c in w["contributions"]}
                                 for w in works.values() if w["type"] == "paper"), 1)
            portals = [p for p in data["portals"] if p["scholar_id"] in authors]
            self.assertEqual({p["id"] for p in portals}, set(cases["claim"]["approved_portal_ids"]))
            self.assertTrue(all(any(i["achievement_id"] == work["id"] and i["visibility"] == "public"
                                    for i in p["items"]) for p in portals))
            hide, withdraw = cases["search"]["steps"]
            self.assertEqual(hide["expected"]["public_total"], len(works))
            self.assertEqual(withdraw["expected"]["public_total"], len(works) - 1)
            a, b = cases["matching"]["namesakes"]
            self.assertEqual(a["raw_name"], b["raw_name"])
            self.assertNotEqual(a["scholar_id"], b["scholar_id"])
            self.assertTrue(set(a["institution_ids"]).isdisjoint(b["institution_ids"]))

    def test_t28_pending_author_loses_only_the_matching_portal_item(self):
        for name, (data, cases) in self.samples.items():
            with self.subTest(dataset=name):
                case = cases["matching"]
                pending = case["before_review"]
                work = next(w for w in data["achievements"] if w["id"] == case["achievement_id"])
                first, second = work["contributions"][:2]
                self.assertEqual(pending["contribution_id"], first["id"])
                self.assertIsNone(pending["scholar_id"])
                self.assertFalse(pending["confirmed"])
                self.assertCountEqual(pending["candidate_ids"], [first["scholar_id"], second["scholar_id"]])

                # 按门户和成果的联合主键重放变更，核对同名合著者和其余展示项。
                portals = {p["scholar_id"]: p["id"] for p in data["portals"]}
                visible = {(p["id"], item["achievement_id"]) for p in data["portals"]
                           for item in p["items"] if item["visibility"] == "public"}
                original_item = (portals[first["scholar_id"]], work["id"])
                self.assertIn(original_item, visible)
                after = visible.copy()
                removal = pending.get("remove_portal_item")
                if removal:
                    after.remove((removal["portal_id"], removal["achievement_id"]))
                self.assertNotIn(original_item, after)
                self.assertIn((portals[second["scholar_id"]], work["id"]), after)
                self.assertEqual(after, visible - {original_item})

    def test_claim_conflicts_and_notifications(self):
        for data, cases in self.samples.values():
            users = {u["login_name"]: u["id"] for u in data["accounts"]}
            claims = {c["applicant_id"]: c for c in data["claims"]}
            self.assertEqual(len(claims), len(data["claims"]))
            self.assertNotIn(users["researcher02"], claims)
            self.assertEqual(claims[users["researcher04"]]["state"], "rejected")
            owners = {p["owner_id"]: p["id"] for p in data["portals"] if p["owner_id"]}
            self.assertEqual(set(owners), {users["researcher01"], users["researcher05"]})
            for owner, portal in owners.items():
                self.assertEqual(claims[owner]["portal_id"], portal)
                self.assertEqual(claims[owner]["state"], "approved")
            reviewing = claims[users["researcher03"]]
            self.assertEqual(reviewing["state"], "reviewing")
            attempt = cases["claim"]["competing_applicant"]
            self.assertEqual(attempt["body"]["portal_id"], reviewing["portal_id"])
            self.assertNotIn(users[attempt["actor"]], claims)
            self.assertEqual(attempt["expected"]["http"], 409)
            for race in cases["claim"]["independent_runs"]:
                self.assertEqual(race["application_id"], reviewing["id"])
                a, b = race["requests_in_commit_order"]
                self.assertNotEqual(a["request_key"], b["request_key"])
                self.assertNotEqual(a["actor"], b["actor"])
                for req in (a, b):
                    self.assertEqual(req["body"]["expected_version"], reviewing["version"])
                self.assertEqual(race["expected"]["http"], [200, 409])
            expected = {(r["audit_id"], r["id"], r.get("applicant_id") or r.get("reporter_id"))
                        for r in data["claims"] + data["corrections"]}
            self.assertEqual(expected, {(n["audit_id"], n["target_id"], n["recipient_id"])
                                        for n in data["notifications"]})
            self.assertNotRegex(json.dumps(data), r'"(password|password_hash|token|credential_ref)"')

    def test_check_detects_an_edit_without_overwriting_it(self):
        with tempfile.TemporaryDirectory() as output:
            command = [sys.executable, str(Path(__file__).with_name("generate.py")),
                       "minimal", "--output-dir", output]
            subprocess.run(command, check=True, capture_output=True)
            subprocess.run([*command, "--check"], check=True, capture_output=True)
            path = Path(output, "minimal/data.json")
            path.write_bytes(b"{}")
            result = subprocess.run([*command, "--check"], capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn(b"data.json", result.stdout)
            self.assertEqual(path.read_bytes(), b"{}")


if __name__ == "__main__":
    unittest.main()
