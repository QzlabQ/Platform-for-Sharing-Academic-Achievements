"""按场景另存输入与预期，避免把操作后的状态混入初始公开成果。"""

from hashlib import sha256

from catalog import Catalog, Row, at, raw_bytes


def anomalies(catalog: Catalog, data: Row) -> Row:
    """独立批次保留被拒的输入和重复行，另列两项非公开成果的状态。"""
    work = data["achievements"][0]
    original = work["sources"][0]
    endpoint = next(s["endpoint"] for s in data["sources"] if s["id"] == original["source_id"])
    rows = []
    for case in ("missing_title", "missing_source_url", "duplicate", "pending", "withdrawn"):
        code = f"{catalog.name}-{case}"
        raw = {**original["raw"], "title": f"模拟论文（{case}）", "doi": f"10.99999/sf.{code}"}
        if case == "duplicate":
            code, raw = original["source_record_id"], original["raw"]
        if case == "missing_title":
            raw["title"] = ""
        row: Row = {
            "case": case, "row_no": len(rows) + 1, "source_record_id": code,
            "source_url": "" if case == "missing_source_url" else f"{endpoint}/{code}",
            "raw_ref": f"{catalog.name}/anomalies/{code}.json",
            "raw": raw, "digest": sha256(raw_bytes(raw)).hexdigest(),
        }
        if case in ("missing_title", "missing_source_url"):
            row["expected"] = {"result": "rejected", "errors": ["SCHEMA_INVALID"]}
        elif case == "duplicate":
            row["expected"] = {"result": "duplicate", "record_id": original["id"], "last_seen_at": at(6),
                               "achievement_id": work["id"], "record_version": work["record_version"]}
        else:
            row["achievement"] = {
                "id": catalog.uid("achievement", code), "visibility": "private",
                "review_status": "pending" if case == "pending" else "reviewed",
                "record_version": 1 if case == "pending" else 2,
            }
            row["expected"] = {"result": "accepted", "record_id": catalog.uid("record", code),
                               "searchable": False}
        rows.append(row)
    return {
        "dataset": catalog.name, "simulated": True, "batch_id": catalog.uid("batch", "anomalies"),
        "source_id": original["source_id"], "collected_at": at(6),
        "license_note": original["license_note"], "rows": rows,
        "expected_public_total": len(data["achievements"]),
    }


def claim_race(catalog: Catalog, claim: Row, scenario: str, actors: tuple[str, str]) -> Row:
    attempts = []
    for actor in actors:
        withdraw = actor == "researcher03"
        body = {"expected_version": claim["version"]}
        if not withdraw:
            body.update(decision="approved", evidence_checked=True)
        attempts.append({
            "actor": actor, "operation": "withdraw" if withdraw else "decideClaim",
            "request_key": catalog.uid("request", f"{scenario}/{actor}"), "body": body,
        })
    return {
        "case": scenario, "application_id": claim["id"], "portal_id": claim["portal_id"],
        "requests_in_commit_order": attempts,
        "expected": {"http": [200, 409], "version": claim["version"] + 1,
                     "state": "withdrawn" if actors[0] == "researcher03" else "approved",
                     "owner_id": None if actors[0] == "researcher03" else claim["applicant_id"],
                     "new_notifications": 1},
    }


def scenarios(catalog: Catalog, data: Row) -> dict[str, Row]:
    work, namesakes = data["achievements"][:2]
    first, second = work["sources"]
    portals = [data["portals"][i]["id"] for i in (0, 4)]
    pending_author = namesakes["contributions"][0]
    original_portal_id = next(
        portal["id"] for portal in data["portals"] if portal["scholar_id"] == pending_author["scholar_id"]
    )
    reviewing = data["claims"][2]
    total = len(data["achievements"])
    return {
        "cleaning": {
            "case": "T-02", "record_ids": [first["id"], second["id"]],
            "doi_inputs": [first["raw"]["doi"], second["raw"]["doi"]],
            "expected_doi": work["detail"]["doi"], "after_review_id": work["id"],
            "extra_inputs": [
                {"case": "T-02", "doi": "10.1000/a b", "expected_warning": "INVALID_DOI"},
                {"case": "T-03", "title": "", "expected_result": "rejected"},
                {"case": "T-03", "source_url": "", "expected_result": "rejected"},
            ],
        },
        "matching": {
            "case": "T-28", "achievement_id": namesakes["id"],
            "namesakes": namesakes["contributions"][:2], "expected_distinct_scholars": 2,
            "one_author_two_institutions": namesakes["contributions"][2],
            "before_review": {
                "contribution_id": pending_author["id"],
                "scholar_id": None, "confirmed": False,
                "candidate_ids": [c["scholar_id"] for c in namesakes["contributions"][:2]],
                "remove_portal_item": {
                    "portal_id": original_portal_id,
                    "achievement_id": namesakes["id"],
                },
            },
        },
        "statistics": {
            "case": "T-27", "only_achievement_id": work["id"],
            "source_record_ids": [first["id"], second["id"]],
            "expected": {"works": 1, "scholars": 2, "collaborations": 1,
                         "ranking": [{"institution_id": org, "count": 1, "place": 1}
                                     for org in work["institution_ids"]]},
        },
        "claim": {
            "approved_portal_ids": portals, "rejected_application_id": data["claims"][3]["id"],
            "competing_applicant": {
                "actor": "researcher02", "operation": "newClaim",
                "request_key": catalog.uid("request", "competing-applicant"),
                "body": {"portal_id": reviewing["portal_id"]},
                "expected": {"http": 409, "new_claims": 0, "disclose_applicant": False},
            },
            "independent_runs": [
                claim_race(catalog, reviewing, "T-15", ("reviewer01", "reviewer02")),
                claim_race(catalog, reviewing, "T-22-withdraw-first", ("researcher03", "reviewer01")),
                claim_race(catalog, reviewing, "T-22-approve-first", ("reviewer01", "researcher03")),
            ],
        },
        "search": {
            "case": "T-23", "achievement_id": work["id"], "initial_portal_ids": portals,
            "steps": [
                {"actor": "researcher01", "operation": "saveItem", "portal_id": portals[0],
                 "request_key": catalog.uid("request", "T-23/hide"),
                 "body": {"expected_version": 1, "visibility": "private", "display_text": ""},
                 "expected": {"visible_portal_ids": portals[1:], "public_total": total,
                              "collaborations": 1, "detail_visible": True}},
                {"actor": "admin", "operation": "publish",
                 "request_key": catalog.uid("request", "T-23/withdraw"),
                 "body": {"expected_version": work["record_version"], "review_status": "reviewed",
                          "visibility": "private", "reason": "模拟撤回整篇论文的公开许可"},
                 "expected": {"visible_portal_ids": [], "public_total": total - 1,
                              "record_version": work["record_version"] + 1, "visibility": "private",
                              "collaborations": 0, "detail_visible": False}},
            ],
        },
        "collection": {
            "case": "T-01", "repeat_record_id": first["id"],
            "expected": {"result": "duplicate", "public_total": total, "record_version": 1},
        },
    }
