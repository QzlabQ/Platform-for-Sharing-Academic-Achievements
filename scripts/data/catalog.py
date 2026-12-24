"""离线模拟资料。编号按业务对象生成，和生成顺序、运行时间无关。"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from random import Random
from typing import Any
from unicodedata import normalize
from uuid import NAMESPACE_URL, uuid5

from faker import Faker

from workflows import build_workflows


SEED = 20261231
LOCALE = "zh_CN"
REFERENCE = datetime(2026, 12, 31, tzinfo=timezone.utc)
VERSION = "1.0.0"
Row = dict[str, Any]


@dataclass(frozen=True)
class Size:
    works: dict[str, int]
    scholars: int
    institutions: int
    domains: int
    tasks: int
    claims: int
    corrections: int


SIZES = {
    "minimal": Size(dict(paper=18, patent=4, project=4, award=4), 12, 4, 5, 2, 4, 2),
    "development": Size(dict(paper=300, patent=80, project=80, award=40), 150, 20, 25, 10, 30, 20),
    # 按任务轮流分配原件。102 个批次各有 98 或 99 项，加上第二份出处仍不超过 100 条。
    "performance": Size(dict(paper=7000, patent=1200, project=1200, award=600),
                        1500, 100, 25, 102, 30, 20),
}
TOPICS = (
    "机器学习", "数据管理", "计算机网络", "软件工程", "自然语言处理", "计算机视觉",
    "知识图谱", "推荐系统", "人机交互", "分布式计算", "信息检索", "数据可视化",
    "人工智能", "计算机图形学", "编程语言", "操作系统", "云计算", "并行计算",
    "机器人", "边缘计算", "多媒体", "计算机体系结构", "数据挖掘", "软件测试",
)
TITLES = {
    "paper": "面向{}的评测方法研究", "patent": "一种用于{}的数据处理装置",
    "project": "{}教学实验平台建设", "award": "{}应用创新成果奖",
}


def at(days: int, hours: int = 0) -> str:
    return (REFERENCE - timedelta(days=days) + timedelta(hours=hours)).isoformat().replace("+00:00", "Z")


def raw_bytes(raw: Row) -> bytes:
    """模拟原件使用排序后的紧凑 JSON，无末尾换行。"""
    return json.dumps(raw, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def details(kind: str, code: str, year: int) -> Row:
    if kind == "paper":
        return {"doi": f"10.99999/sf.{code}", "venue": "模拟计算机学报"}
    if kind == "patent":
        return {"country_code": "CN", "application_no": f"SF-{code}", "documents": [
            {"kind_code": "A", "publication_no": f"CN-{code}", "published_on": f"{year}-06-01"}
        ]}
    if kind == "project":
        return {"funder": "模拟科研基金", "approval_no": f"P-{code}",
                "start_on": f"{year}-01-01", "end_on": f"{year + 1}-12-31"}
    if kind == "award":
        return {"issuer": "模拟计算机学会", "award_year": year, "award_no": f"A-{code}", "grade": "二等奖"}
    raise ValueError(kind)


class Catalog:
    def __init__(self, name: str):
        self.name = name
        self.size = SIZES[name]
        self.fake = Faker(LOCALE)
        self.fake.seed_instance(SEED)
        self.accounts = self.make_accounts()
        self.institutions = [
            {"id": self.uid("institution", i), "name": f"模拟理工大学{i + 1:02d}",
             "country_code": "CN", "is_public": True}
            for i in range(self.size.institutions)
        ]
        self.domains = [
            {"id": self.uid("domain", i), "name": name, "code": f"CS{i:02d}",
             "parent_id": self.uid("domain", 0) if i else None, "enabled": True}
            for i, name in enumerate(("计算机科学", *TOPICS[:self.size.domains - 1]))
        ]
        self.scholars = self.make_scholars()
        self.sources = [
            {"id": self.uid("source", i), "source_name": f"模拟学术目录{i + 1}",
             "endpoint": f"https://catalog{i + 1}.example.invalid",
             "license_note": "虚构资料，仅供本地开发与测试", "verified_at": at(45),
             "enabled": True, "config_version": "1", "min_interval_ms": 1000}
            for i in range(2)
        ]
        self.org_names = {org["id"]: org["name"] for org in self.institutions}

    def uid(self, kind: str, key: str | int) -> str:
        # 各套样本中的同一预置账号保持相同编号，其他对象按数据集区分。
        namespace = "shared" if kind == "account" else self.name
        return str(uuid5(NAMESPACE_URL, f"https://scholarflow.invalid/{namespace}/{kind}/{key}"))

    def make_accounts(self) -> dict[str, Row]:
        roles = {"admin": "admin", "collector01": "collector", "reviewer01": "reviewer",
                 "reviewer02": "reviewer", "disabled01": "researcher"}
        # researcher02 尚未申请，其余申请人各有一个独立账号。
        for i in range(1, self.size.claims + 2):
            roles[f"researcher{i:02d}"] = "researcher"
        return {
            login: {"id": self.uid("account", login), "login_name": login, "roles": [role],
                    "enabled": login != "disabled01", "created_at": at(60)}
            for login, role in roles.items()
        }

    def make_scholars(self) -> list[Row]:
        scholars = []
        for i in range(self.size.scholars):
            # 01、05 跨机构合著。02、03 同名不同人。04 同时在两家单位任职。
            orgs = [1 if i == 4 else i % self.size.institutions]
            if i == 3:
                orgs.append(0)
            affiliations = [
                {"id": self.uid("affiliation", f"{i}/{org}"),
                 "institution_id": self.institutions[org]["id"], "start_on": "2019-01-01",
                 "evidence_ref": f"https://scholars.example.invalid/{i + 1}/{org + 1}"}
                for org in orgs
            ]
            scholars.append({
                "id": self.uid("scholar", i), "name": "王宁" if i in (1, 2) else self.fake.name(),
                "is_public": True, "affiliations": affiliations,
            })
        return scholars

    def make_task(self, i: int) -> Row:
        source = self.sources[i % 2]
        # 采集从参考日前 30 天开始，所有批次须在 20 天内完成，之后才有正式成果。
        hours = min(24, 20 * 24 // self.size.tasks)
        return {
            "id": self.uid("task", i), "name": f"模拟目录采集 {i + 1}",
            "source_id": source["id"], "config_version": source["config_version"],
            "created_by": self.accounts["collector01"]["id"], "request_key": self.uid("task-key", i),
            "mode": "full", "scope": {"record_ids": []}, "state": "success", "retry_count": 0,
            "created_at": at(32), "started_at": at(30, i * hours), "finished_at": at(30, (i + 1) * hours),
            "batch_id": self.uid("batch", i),
        }

    def record(self, task_no: int, code: str, raw: Row) -> Row:
        task = self.tasks[task_no]
        source = self.sources[task_no % 2]
        ids = task["scope"]["record_ids"]
        ids.append(code)
        return {
            "id": self.uid("record", f"{task_no}/{code}"), "source_id": source["id"],
            "source_record_id": code, "source_url": f"{source['endpoint']}/{code}",
            "collected_at": task["started_at"], "last_seen_at": task["started_at"],
            "license_note": source["license_note"], "batch_id": task["batch_id"], "row_no": len(ids),
            "raw_ref": f"{self.name}/{task_no}/{code}.json", "raw": raw,
            "digest": sha256(raw_bytes(raw)).hexdigest(),
        }

    def authors(self, i: int) -> list[int]:
        # 前两篇共六处署名。后续保持首作者轮换，确保每位学者有成果。
        if i == 0:
            return [0, 4]
        if i == 1:
            return [1, 2, 3, 5]
        first = (i - 2) % self.size.scholars
        selected = [first]
        while len(selected) < 3:
            candidate = self.rng.randrange(self.size.scholars)
            if candidate in selected or {0, 4}.issubset([*selected, candidate]):
                continue
            selected.append(candidate)
        return selected

    def work(self, i: int, kind: str, number: int) -> Row:
        code = f"{self.name}-{kind}-{number:04d}"
        domain = self.domains[1 + i % (self.size.domains - 1)]
        title = f"{TITLES[kind].format(domain['name'])}（模拟{number:04d}）"
        year = self.rng.randint(2020, REFERENCE.year - 1)
        info = details(kind, code, year)
        contributions = []
        for position, index in enumerate(self.authors(i), 1):
            scholar = self.scholars[index]
            contributions.append({
                "id": self.uid("contribution", f"{code}/{position}"), "position_no": position,
                "raw_name": scholar["name"], "scholar_id": scholar["id"], "confirmed": True,
                "institution_ids": [a["institution_id"] for a in scholar["affiliations"]],
            })
        raw = {
            "title": title, "type": kind, "year": year, **info, "domain": domain["name"],
            "authors": [
                {"name": c["raw_name"], "institutions": [self.org_names[k] for k in c["institution_ids"]]}
                for c in contributions
            ],
        }
        records = [self.record(i % self.size.tasks, code, raw)]
        if i == 0:
            # 已经人工核实的同一篇论文保留两份出处，原始 DOI 写法各自保留。
            records.append(self.record(1, code, {**raw, "doi": f" HTTPS://DOI.ORG/{info['doi'].upper()} "}))
        return {
            "id": self.uid("achievement", code), "type": kind, "title": title, "year": year,
            "title_normalized": normalize("NFKC", title).casefold(),
            "detail": info, "primary_source_id": records[0]["id"], "sources": records,
            "review_status": "reviewed", "visibility": "public", "record_version": 1,
            "updated_at": at(10), "classified": True,
            "domain_assignment": {"domain_id": domain["id"], "is_primary": True,
                                  "reviewer_id": self.accounts["reviewer01"]["id"],
                                  "evidence": "根据模拟目录中的研究方向归类"},
            "contributions": contributions,
            "institution_ids": sorted({org for c in contributions for org in c["institution_ids"]}),
        }

    def build(self) -> Row:
        self.rng = Random(SEED)
        self.tasks = [self.make_task(i) for i in range(self.size.tasks)]
        works = []
        for kind, count in self.size.works.items():
            for number in range(1, count + 1):
                works.append(self.work(len(works), kind, number))
        portals = [
            {"id": self.uid("portal", i), "scholar_id": scholar["id"], "owner_id": None,
             "version": 1, "items": []}
            for i, scholar in enumerate(self.scholars)
        ]
        by_scholar = {portal["scholar_id"]: portal for portal in portals}
        for work in works:
            for credit in work["contributions"]:
                by_scholar[credit["scholar_id"]]["items"].append(
                    {"achievement_id": work["id"], "visibility": "public", "version": 1}
                )
        workflows = build_workflows(self.uid, at, self.accounts, portals, works,
                                    self.size.claims, self.size.corrections)
        return {
            "dataset": self.name, "version": VERSION, "simulated": True,
            "accounts": list(self.accounts.values()), "institutions": self.institutions,
            "domains": self.domains, "scholars": self.scholars, "portals": portals,
            "sources": self.sources, "tasks": self.tasks, "achievements": works, **workflows,
        }
