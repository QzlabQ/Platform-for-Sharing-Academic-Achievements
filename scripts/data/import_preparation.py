"""把获准 DBLP 书目和模拟项目、专利、奖励目录准备成导入文件。"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import re
import sys
from io import BytesIO, TextIOWrapper
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4
from xml.sax import SAXException, make_parser
from xml.sax.handler import ContentHandler, EntityResolver
from xml.sax.handler import feature_external_ges


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCES = ROOT / "tests/fixtures/sources/mock"
DEFAULT_SIMULATED_OUTPUT = ROOT / "tests/fixtures/imports/simulated"
DEFAULT_PAPER_SAMPLES = ROOT / "tests/fixtures/sources/public.json"
D02_VERSION = "10.4230/dblp.xml.2024-11-04"
D02_FILE_VERSION = "dblp-2024-11-04"
D02_MD5 = "4704eba906c1eb8f745e655d9380ac05"
D02_DTD_VERSION = "10.4230/dblp.xml.dtd.2023-06-28"
D02_DTD_MD5 = "96e4283e71886dec2173718957293648"
D02_LICENSE = "CC0，仅使用 2024-11-04 DBLP XML 快照的书目元数据"
MAX_FILE_BYTES = 52_428_800
DBLP_FIELDS = (
    "source_name",
    "file_version",
    "source_record_id",
    "source_url",
    "title",
    "authors",
    "venue",
    "year",
    "doi",
)
DOI_PREFIX = re.compile(r"^(?:doi:|https?://(?:dx\.)?doi\.org/)", re.I)
DOI_VALUE = re.compile(r"10\.[0-9]{4,9}/\S+")
YEAR_VALUE = re.compile(r"^[0-9]{4}$")
RECORD_TAGS = {"article", "inproceedings"}
TEXT_FIELDS = {"author", "title", "year", "journal", "booktitle", "ee"}
SIMULATED_CATALOGS = {
    "D05": ("D05.jsonl", "D05-projects.jsonl", 1),
    "D06": ("D06.jsonl", "D06-patents.jsonl", 2),
    "D07": ("D07.jsonl", "D07-awards.jsonl", 1),
}
SIMULATED_SCHEMAS = {
    "D05": {
        "fields": {
            "approval_no",
            "completion_year",
            "file_version",
            "funder",
            "institutions",
            "principal",
            "source_name",
            "source_record_id",
            "source_url",
            "start_year",
            "title",
        },
        "person_values": ("principal",),
        "organization_values": ("funder",),
        "organization_lists": ("institutions",),
        "identifiers": ("source_record_id", "approval_no"),
    },
    "D06": {
        "fields": {
            "applicants",
            "application_no",
            "document_kind",
            "file_version",
            "inventors",
            "publication_date",
            "publication_no",
            "region",
            "source_name",
            "source_record_id",
            "source_url",
            "title",
        },
        "person_lists": ("inventors",),
        "organization_lists": ("applicants",),
        "identifiers": ("source_record_id", "application_no", "publication_no"),
    },
    "D07": {
        "fields": {
            "award",
            "award_no",
            "award_year",
            "awarding_body",
            "file_version",
            "institutions",
            "level",
            "nominator",
            "publication_date",
            "recipients",
            "source_name",
            "source_record_id",
            "source_url",
            "title",
        },
        "person_lists": ("recipients",),
        "organization_values": ("awarding_body", "nominator"),
        "organization_lists": ("institutions",),
        "identifiers": ("source_record_id", "award_no"),
    },
}


def file_digests(path: Path) -> tuple[int, str, str]:
    md5 = hashlib.md5(usedforsecurity=False)
    sha256 = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(chunk)
            md5.update(chunk)
            sha256.update(chunk)
    return size, md5.hexdigest(), sha256.hexdigest()


def normalize_doi(value: str) -> str | None:
    normalized = DOI_PREFIX.sub("", value.strip(), count=1).casefold()
    return normalized if DOI_VALUE.fullmatch(normalized) else None


def paper_dois(path: Path) -> tuple[set[str], str]:
    content = path.read_bytes()
    try:
        payload = json.loads(content)
    except ValueError as error:
        raise ValueError(f"{path.name} must contain JSON") from error

    candidates: list[object]
    if isinstance(payload, dict) and "D01" in payload:
        candidates = [payload["D01"]]
    elif isinstance(payload, dict) and isinstance(payload.get("results"), list):
        candidates = payload["results"]
    elif isinstance(payload, list):
        candidates = payload
    else:
        raise ValueError(f"{path.name} does not contain D01 paper samples")

    dois: set[str] = set()
    for item in candidates:
        if not isinstance(item, dict):
            continue
        raw = item.get("raw")
        value = raw.get("doi") if isinstance(raw, dict) else item.get("doi")
        if isinstance(value, str):
            normalized = normalize_doi(value)
            if normalized:
                dois.add(normalized)
    if not dois:
        raise ValueError(f"{path.name} contains no valid DOI")
    return dois, hashlib.sha256(content).hexdigest()


class LocalDtdResolver(EntityResolver):
    def __init__(self, dtd: Path):
        self.dtd = dtd

    def resolveEntity(self, public_id: str | None, system_id: str | None):
        if system_id and (system_id.endswith("dblp.dtd") or system_id.endswith(self.dtd.name)):
            return BytesIO(self.dtd.read_bytes())
        raise SAXException(f"unexpected external entity: {system_id or public_id or 'unknown'}")


def _text(value: str) -> str:
    return " ".join(value.split())


class DblpHandler(ContentHandler):
    def __init__(self, allowed_dois: set[str]):
        super().__init__()
        self.allowed_dois = allowed_dois
        self.rows: list[dict[str, str | int]] = []
        self.rejected: list[dict[str, str]] = []
        self.scanned = 0
        self.record_tag: str | None = None
        self.record: dict[str, object] | None = None
        self.depth = 0
        self.field: str | None = None
        self.text: list[str] = []
        self.selected_keys: set[str] = set()

    def startElement(self, name, attrs):
        if self.record is None:
            if name in RECORD_TAGS:
                key = _text(str(attrs.get("key", "")))
                if not key:
                    raise ValueError("DBLP record key is missing")
                self.record_tag = name
                self.record = {"key": key, "authors": [], "ees": []}
                self.depth = 1
            return
        self.depth += 1
        if self.depth == 2 and name in TEXT_FIELDS:
            self.field = name
            self.text = []

    def characters(self, content):
        if self.field is not None:
            self.text.append(content)

    def endElement(self, name):
        if self.record is None:
            return
        if self.depth == 2 and name == self.field:
            value = _text("".join(self.text))
            if name == "author":
                self.record["authors"].append(value)
            elif name == "ee":
                self.record["ees"].append(value)
            elif name in ("booktitle", "journal"):
                if not self.record.get("venue"):
                    self.record["venue"] = value
            else:
                self.record[name] = value
            self.field = None
            self.text = []
        if self.depth == 1 and name == self.record_tag:
            self.scanned += 1
            self._finish()
            self.record = None
            self.record_tag = None
        self.depth -= 1

    def _finish(self):
        assert self.record is not None
        ees = self.record["ees"]
        matched_dois = [
            doi
            for value in ees
            if isinstance(value, str)
            for doi in [normalize_doi(value)]
            if doi in self.allowed_dois
        ]
        if not matched_dois:
            return
        key = str(self.record["key"])
        if key in self.selected_keys:
            raise ValueError(f"matching DBLP record key is duplicated: {key}")
        self.selected_keys.add(key)
        title = self.record.get("title")
        authors = self.record["authors"]
        venue = self.record.get("venue")
        year_text = self.record.get("year")
        valid_year = isinstance(year_text, str) and bool(YEAR_VALUE.fullmatch(year_text))
        year = int(year_text) if valid_year else 0
        reason = None
        if not isinstance(title, str) or not title:
            reason = "missing_title"
        elif not authors or not all(isinstance(author, str) and author for author in authors):
            reason = "missing_author"
        elif not isinstance(venue, str) or not venue:
            reason = "missing_venue"
        elif not 1800 <= year <= 2025:
            reason = "invalid_year"
        if reason:
            self.rejected.append({"source_record_id": key, "reason": reason})
            return
        selected_doi = matched_dois[0]
        self.rows.append(
            {
                "source_name": "D02 DBLP 计算机书目",
                "file_version": D02_FILE_VERSION,
                "source_record_id": key,
                "source_url": f"https://dblp.org/rec/{key}",
                "title": title,
                "authors": "|".join(authors),
                "venue": venue,
                "year": year,
                "doi": selected_doi,
            }
        )


def _xml_stream(path: Path):
    return gzip.open(path, "rb") if path.suffix == ".gz" else path.open("rb")


def _manifest_bytes(manifest: dict[str, object]) -> bytes:
    return (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def _commit_files(output_dir: Path, contents: dict[str, bytes]) -> None:
    for name, content in contents.items():
        if not 0 < len(content) <= MAX_FILE_BYTES:
            raise ValueError(f"{name} must be between 1 and {MAX_FILE_BYTES} bytes")
    output_dir.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    staged: dict[Path, Path] = {}
    backups: dict[Path, Path] = {}
    installed: list[Path] = []
    try:
        for name, content in contents.items():
            target = output_dir / name
            temporary = output_dir / f".{name}.{token}.tmp"
            staged[target] = temporary
            temporary.write_bytes(content)
        for target, temporary in staged.items():
            backup = output_dir / f".{target.name}.{token}.bak"
            if target.exists():
                target.replace(backup)
                backups[target] = backup
            temporary.replace(target)
            installed.append(target)
    except Exception:
        for target in installed:
            if target.exists():
                target.unlink()
        for target, backup in backups.items():
            if backup.exists():
                backup.replace(target)
        for temporary in staged.values():
            if temporary.exists():
                temporary.unlink()
        raise
    else:
        for backup in backups.values():
            if backup.exists():
                backup.unlink()


def prepare_dblp(
    snapshot: Path,
    dtd: Path,
    papers: Path,
    output_dir: Path,
    expected_md5: str = D02_MD5,
    expected_dtd_md5: str = D02_DTD_MD5,
) -> dict[str, object]:
    if not snapshot.is_file() or not dtd.is_file():
        raise ValueError("DBLP snapshot and companion DTD are required")
    snapshot_size, snapshot_md5, snapshot_sha256 = file_digests(snapshot)
    if snapshot_md5 != expected_md5:
        raise ValueError("DBLP snapshot MD5 does not match the approved version")
    dtd_size, dtd_md5, dtd_sha256 = file_digests(dtd)
    if dtd_md5 != expected_dtd_md5:
        raise ValueError("DBLP companion DTD MD5 does not match the approved version")
    allowed, paper_sha256 = paper_dois(papers)

    handler = DblpHandler(allowed)
    parser = make_parser()
    parser.setFeature(feature_external_ges, True)
    parser.setEntityResolver(LocalDtdResolver(dtd))
    parser.setContentHandler(handler)
    with _xml_stream(snapshot) as stream:
        parser.parse(stream)
    if not handler.rows:
        raise ValueError("approved DBLP snapshot contains no record matching the paper samples")

    output = output_dir / "D02-dblp.csv"
    stream = BytesIO()
    text = TextIOWrapper(stream, encoding="utf-8", newline="")
    writer = csv.DictWriter(text, fieldnames=DBLP_FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(handler.rows)
    text.flush()
    content = stream.getvalue()
    output_sha256 = hashlib.sha256(content).hexdigest()

    manifest: dict[str, object] = {
        "format_version": "1.0",
        "scope": "approved",
        "files": {
            "D02": {
                "source_name": "D02 DBLP 计算机书目",
                "source_version": D02_VERSION,
                "license_note": D02_LICENSE,
                "simulated": False,
                "raw_input": {
                    "file": snapshot.name,
                    "bytes": snapshot_size,
                    "md5": snapshot_md5,
                    "sha256": snapshot_sha256,
                },
                "dtd": {
                    "file": dtd.name,
                    "version": D02_DTD_VERSION,
                    "bytes": dtd_size,
                    "md5": dtd_md5,
                    "sha256": dtd_sha256,
                },
                "selection": {
                    "paper_sample": papers.name,
                    "paper_sample_sha256": paper_sha256,
                    "paper_doi_count": len(allowed),
                    "records_scanned": handler.scanned,
                    "rejected": handler.rejected,
                },
                "output": {
                    "file": output.name,
                    "file_kind": "csv",
                    "bytes": len(content),
                    "sha256": output_sha256,
                    "record_count": len(handler.rows),
                },
            }
        },
    }
    contents = {output.name: content, "manifest.json": _manifest_bytes(manifest)}
    _commit_files(output_dir, contents)
    return manifest


def _read_jsonl(path: Path) -> tuple[list[dict[str, object]], str, str]:
    records = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError as error:
            raise ValueError(f"{path.name} line {line_number} is not valid JSON") from error
        if not isinstance(record, dict):
            raise ValueError(f"{path.name} line {line_number} must be a JSON object")
        records.append(record)
    if not records:
        raise ValueError(f"{path.name} contains no records")
    versions = {record.get("file_version") for record in records}
    if len(versions) != 1 or not all(isinstance(value, str) and value for value in versions):
        raise ValueError(f"{path.name} must use one non-empty file_version")
    return records, versions.pop(), hashlib.sha256(path.read_bytes()).hexdigest()


def _required_text(value: object, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{path} must be a non-empty string")
    return value


def _required_text_list(value: object, path: str) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{path} must be a non-empty list of strings")
    result = []
    for index, item in enumerate(value):
        result.append(_required_text(item, f"{path}[{index}]"))
    return result


def _validate_simulated(code: str, records: list[dict[str, object]]) -> None:
    schema = SIMULATED_SCHEMAS[code]
    seen: set[str] = set()
    for index, record in enumerate(records):
        label = f"{code}[{index}]"
        missing = schema["fields"] - record.keys()
        extra = record.keys() - schema["fields"]
        if missing or extra:
            raise ValueError(
                f"{label} fields differ from the simulated catalog schema; "
                f"missing={sorted(missing)}, extra={sorted(extra)}"
            )
        record_id = _required_text(record["source_record_id"], f"{label}.source_record_id")
        if not record_id.startswith("SIM-"):
            raise ValueError(f"{label}.source_record_id must use the SIM- prefix")
        if record_id in seen:
            raise ValueError(f"{label}.source_record_id is duplicated")
        seen.add(record_id)
        if not _required_text(record["source_name"], f"{label}.source_name").startswith("模拟"):
            raise ValueError(f"{label}.source_name must be marked as simulated")
        url_text = _required_text(record["source_url"], f"{label}.source_url")
        try:
            url = urlsplit(url_text)
        except ValueError as error:
            raise ValueError(f"{label}.source_url is invalid") from error
        if url.scheme != "https" or not (url.hostname or "").endswith(".invalid"):
            raise ValueError(f"{label}.source_url must use an invalid test domain")
        for field in schema.get("person_values", ()):
            value = _required_text(record[field], f"{label}.{field}")
            if not value.startswith("模拟"):
                raise ValueError(f"{label}.{field} must identify a fictional person")
        for field in schema.get("person_lists", ()):
            for position, value in enumerate(
                _required_text_list(record[field], f"{label}.{field}")
            ):
                if not value.startswith("模拟"):
                    raise ValueError(
                        f"{label}.{field}[{position}] must identify a fictional person"
                    )
        for field in schema.get("organization_values", ()):
            value = _required_text(record[field], f"{label}.{field}")
            if not value.startswith("模拟"):
                raise ValueError(f"{label}.{field} must identify a fictional organization")
        for field in schema.get("organization_lists", ()):
            for position, value in enumerate(
                _required_text_list(record[field], f"{label}.{field}")
            ):
                if not value.startswith("模拟"):
                    raise ValueError(
                        f"{label}.{field}[{position}] must identify a fictional organization"
                    )
        for field in schema["identifiers"]:
            value = _required_text(record[field], f"{label}.{field}")
            if not value.startswith("SIM-"):
                raise ValueError(f"{label}.{field} must use the SIM- prefix")


def prepare_simulated(source_dir: Path, output_dir: Path) -> dict[str, object]:
    files: dict[str, object] = {}
    contents: dict[str, bytes] = {}
    for code, (source_name, output_name, expected_count) in SIMULATED_CATALOGS.items():
        source = source_dir / source_name
        if not source.is_file():
            raise ValueError(f"{source_name} is missing")
        records, file_version, input_sha256 = _read_jsonl(source)
        if len(records) != expected_count:
            raise ValueError(f"{source_name} must contain {expected_count} records")
        _validate_simulated(code, records)
        content = "".join(
            json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
            for record in records
        ).encode("utf-8")
        if not 0 < len(content) <= MAX_FILE_BYTES:
            raise ValueError(
                f"{output_name} must be between 1 and {MAX_FILE_BYTES} bytes"
            )
        contents[output_name] = content
        files[code] = {
            "source_name": str(records[0]["source_name"]),
            "source_version": file_version,
            "simulated": True,
            "raw_input": {
                "file": source.name,
                "sha256": input_sha256,
            },
            "output": {
                "file": output_name,
                "file_kind": "jsonl",
                "bytes": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
                "record_count": len(records),
            },
        }
    manifest: dict[str, object] = {
        "format_version": "1.0",
        "scope": "simulated-only",
        "files": files,
    }
    contents["manifest.json"] = _manifest_bytes(manifest)
    _commit_files(output_dir, contents)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    dblp = commands.add_parser("dblp", help="筛选已核准的 DBLP 快照")
    dblp.add_argument("--snapshot", type=Path, required=True)
    dblp.add_argument("--dtd", type=Path, required=True)
    dblp.add_argument("--papers", type=Path, default=DEFAULT_PAPER_SAMPLES)
    dblp.add_argument("--output-dir", type=Path, required=True)
    simulated = commands.add_parser("simulated", help="准备独立的模拟目录文件")
    simulated.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCES)
    simulated.add_argument("--output-dir", type=Path, default=DEFAULT_SIMULATED_OUTPUT)
    arguments = parser.parse_args(argv)

    try:
        if arguments.command == "dblp":
            manifest = prepare_dblp(
                arguments.snapshot,
                arguments.dtd,
                arguments.papers,
                arguments.output_dir,
            )
            output = manifest["files"]["D02"]["output"]
        else:
            manifest = prepare_simulated(arguments.source_dir, arguments.output_dir)
            output = manifest["files"]
    except (OSError, ValueError, SAXException) as error:
        print(f"导入文件准备失败：{error}", file=sys.stderr)
        return 1
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
