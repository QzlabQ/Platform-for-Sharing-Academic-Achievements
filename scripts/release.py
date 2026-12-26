#!/usr/bin/env python3
"""在授权电脑上校验发布包并按网站、采集顺序部署 ScholarFlow。"""

from __future__ import annotations

import argparse
from contextlib import redirect_stderr
import hashlib
from io import StringIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
REPO = "QzlabQ/ScholorFlow"
RELEASE_ROOT = Path("/opt/scholarflow/releases")
INSTALL_ROOT = Path("/opt/scholarflow")
STATE_ROOT = Path("/etc/scholarflow")
IMAGE_KEYS = {"frontend", "web", "worker", "migration", "postgres"}
ROLE_CONFIG = {
    "web": ("deploy/web/compose.yaml", "web"),
    "worker": ("deploy/worker/compose.yaml", "worker"),
}
HEX_40 = re.compile(r"^[0-9a-f]{40}$")
HEX_64 = re.compile(r"^sha256:[0-9a-f]{64}$")
SHA_256 = re.compile(r"^[0-9a-f]{64}$")
HOST = re.compile(r"^[A-Za-z0-9_.@:-]+$")


class ReleaseError(Exception):
    """面向操作者的脱敏失败原因。"""


def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ReleaseError(f"无法读取 JSON 清单：{path.name}") from error
    if not isinstance(value, dict):
        raise ReleaseError(f"JSON 清单必须是对象：{path.name}")
    return value


def validate_manifest(folder: Path) -> dict[str, Any]:
    manifest = load_json(folder / "release.json")
    if manifest.get("schema_version") != 1:
        raise ReleaseError("发布包版本不受支持")
    if not HEX_40.fullmatch(str(manifest.get("commit", ""))):
        raise ReleaseError("发布包提交 SHA 无效")
    if manifest.get("source_branch") != "main" or manifest.get("workflow_path") != ".github/workflows/build.yml":
        raise ReleaseError("发布包必须来自 main 分支的 build.yml")
    if manifest.get("workflow_conclusion") != "success" or not str(manifest.get("run_id", "")).isdigit():
        raise ReleaseError("GitHub Actions 构建未成功或运行编号无效")
    if manifest.get("rollback_compatible") is not True:
        raise ReleaseError("构建报告未证明迁移与上一版本兼容")

    checks = manifest.get("checks")
    if not isinstance(checks, list) or not checks:
        raise ReleaseError("发布包缺少检查结果")
    if any(
        not isinstance(row, dict)
        or set(row) != {"name", "conclusion"}
        or not isinstance(row.get("name"), str)
        or row.get("conclusion") != "success"
        for row in checks
    ):
        raise ReleaseError("构建报告包含未通过的检查")

    images = manifest.get("images")
    if not isinstance(images, dict) or set(images) != IMAGE_KEYS:
        raise ReleaseError("发布包必须包含前端、网站、采集和迁移镜像")
    for name, image in images.items():
        if not isinstance(image, dict) or set(image) != {"reference", "image_id"}:
            raise ReleaseError(f"镜像信息无效：{name}")
        if image.get("reference") != f"scholarflow/{name}:{manifest['commit']}":
            raise ReleaseError(f"镜像版本与提交不一致：{name}")
        if not HEX_64.fullmatch(str(image.get("image_id", ""))):
            raise ReleaseError(f"镜像摘要无效：{name}")

    files = manifest.get("files")
    required = {
        "images.tar", "report.json", "deploy/web/compose.yaml",
        "deploy/worker/compose.yaml", "backend/db/migration/V001__initial_schema.sql",
        "backend/db/migration/V002__business_rules.sql",
        "backend/db/migration/V003__queries.sql",
        "backend/db/migration/V004__api_contract.sql",
        "backend/db/migration/V005__accounts.sql",
        "backend/db/permissions.sql",
        "scripts/release.py",
    }
    if not isinstance(files, dict) or not required.issubset(files):
        raise ReleaseError("发布包缺少镜像、报告、Compose 文件或迁移")
    actual_files = {
        path.relative_to(folder).as_posix()
        for path in folder.rglob("*")
        if path.is_file() and path.relative_to(folder).as_posix() != "release.json"
    }
    if actual_files != set(files):
        raise ReleaseError("发布包文件与校验清单不一致")
    for name, expected in files.items():
        relative = PurePosixPath(name)
        if (relative.is_absolute() or ".." in relative.parts or "\\" in name
                or (relative.parts and ":" in relative.parts[0])
                or not SHA_256.fullmatch(str(expected))):
            raise ReleaseError("发布包文件清单无效")
        path = folder.joinpath(*relative.parts)
        if not path.is_file() or digest(path) != expected:
            raise ReleaseError(f"发布包文件摘要不符：{name}")
    report = load_json(folder / "report.json")
    if set(report) != {"head_sha", "run_id", "rollback_compatible", "checks", "images"}:
        raise ReleaseError("测试报告包含不受支持的内容")
    if report.get("head_sha") != manifest["commit"] or str(report.get("run_id")) != str(manifest["run_id"]):
        raise ReleaseError("测试报告与发布包提交或运行编号不一致")
    if report.get("checks") != manifest["checks"] or report.get("images") != images:
        raise ReleaseError("测试报告中的检查或镜像与发布包清单不一致")
    return manifest


def safe_extract(archive: Path, target: Path) -> None:
    try:
        with tarfile.open(archive, "r:gz") as package:
            members = package.getmembers()
            for member in members:
                relative = PurePosixPath(member.name)
                if (relative.is_absolute() or ".." in relative.parts or "\\" in member.name
                        or (relative.parts and ":" in relative.parts[0])
                        or not (member.isfile() or member.isdir())):
                    raise ReleaseError("发布包包含不安全的路径或文件类型")
            for member in members:
                destination = target.joinpath(*PurePosixPath(member.name).parts)
                if member.isdir():
                    destination.mkdir(parents=True, exist_ok=True)
                else:
                    source = package.extractfile(member)
                    if source is None:
                        raise ReleaseError("发布包文件无法读取")
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with source, destination.open("wb") as output:
                        shutil.copyfileobj(source, output)
    except (tarfile.TarError, OSError) as error:
        raise ReleaseError("无法读取发布包") from error


def pack(args: argparse.Namespace) -> None:
    try:
        run = subprocess.run(
            ["gh", "api", f"repos/{REPO}/actions/runs/{args.run_id}"],
            check=True, text=True, capture_output=True,
        )
        metadata = json.loads(run.stdout)
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError) as error:
        raise ReleaseError("无法从 GitHub 核验构建运行") from error
    if metadata.get("path") != ".github/workflows/build.yml" or metadata.get("head_branch") != "main" or metadata.get("conclusion") != "success":
        raise ReleaseError("指定运行不是 main 上成功完成的 build.yml")
    commit = str(metadata.get("head_sha", ""))
    if not HEX_40.fullmatch(commit):
        raise ReleaseError("GitHub 构建提交 SHA 无效")
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, text=True, capture_output=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, check=True, text=True, capture_output=True).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        raise ReleaseError("无法核验当前源码") from error
    if head != commit or dirty:
        raise ReleaseError("工作区必须干净，且检出 GitHub 构建对应的提交")
    artifact = args.artifact_dir.resolve()
    report_path = artifact / "report.json"
    image_archive = artifact / "images.tar"
    if not report_path.is_file() or not image_archive.is_file():
        raise ReleaseError("构建产物目录需要 report.json 和 images.tar")
    report = load_json(report_path)
    if report.get("head_sha") != commit or str(report.get("run_id")) != str(args.run_id):
        raise ReleaseError("构建报告与 GitHub Actions 运行不一致")
    if report.get("rollback_compatible") is not True or not isinstance(report.get("checks"), list):
        raise ReleaseError("构建报告缺少迁移兼容性或检查结果")

    with tempfile.TemporaryDirectory(prefix="scholarflow-release-") as temp:
        package = Path(temp)
        shutil.copy2(image_archive, package / "images.tar")
        shutil.copy2(report_path, package / "report.json")
        for relative in (
            "deploy/web/compose.yaml", "deploy/worker/compose.yaml",
            "backend/db/migration", "backend/db/permissions.sql", "scripts/release.py",
        ):
            source = ROOT / relative
            destination = package / relative
            if source.is_dir():
                shutil.copytree(source, destination)
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
        images = report.get("images", {})
        manifest = {
            "schema_version": 1,
            "commit": commit,
            "run_id": int(args.run_id),
            "source_branch": metadata["head_branch"],
            "workflow_path": metadata["path"],
            "workflow_conclusion": metadata["conclusion"],
            "workflow_url": metadata.get("html_url", ""),
            "rollback_compatible": True,
            "checks": report["checks"],
            "images": images,
            "files": {
                path.relative_to(package).as_posix(): digest(path)
                for path in sorted(package.rglob("*")) if path.is_file()
            },
        }
        (package / "release.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        validate_manifest(package)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(args.output, "w:gz") as archive:
            for path in sorted(package.rglob("*")):
                archive.add(path, arcname=path.relative_to(package).as_posix(), recursive=False)
    print(f"发布包已创建并校验：{args.output}")


def verify_archive(archive: Path) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="scholarflow-verify-") as temp:
        folder = Path(temp)
        safe_extract(archive, folder)
        return validate_manifest(folder)


def ssh(host: str, command: str, *, capture: bool = False) -> subprocess.CompletedProcess[str]:
    if not HOST.fullmatch(host):
        raise ReleaseError("SSH 主机格式无效")
    try:
        return subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", host, command],
            check=True, text=True, capture_output=capture,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise ReleaseError(f"SSH 操作失败：{host}") from error


def stage(host: str, archive: Path, commit: str) -> str:
    path = f"/tmp/scholarflow-release-{commit}.tar.gz"
    helper = Path(__file__).resolve()
    manifest = verify_archive(archive)
    if digest(helper) != manifest["files"].get("scripts/release.py"):
        raise ReleaseError("部署脚本与发布包版本不一致")
    try:
        subprocess.run(
            ["scp", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", str(archive), f"{host}:{path}"],
            check=True, text=True, capture_output=True,
        )
        subprocess.run(
            ["scp", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", str(helper), f"{host}:/tmp/scholarflow-release.py"],
            check=True, text=True, capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise ReleaseError(f"无法传送发布包到 {host}") from error
    release_dir = f"{RELEASE_ROOT}/{commit}"
    command = (
        f"sudo -n mkdir -p {shlex.quote(release_dir)} && "
        f"sudo -n python3 /tmp/scholarflow-release.py unpack --bundle {shlex.quote(path)} --target {shlex.quote(release_dir)} && "
        f"sudo -n python3 {shlex.quote(release_dir + '/scripts/release.py')} "
        f"host-verify --release {shlex.quote(release_dir)} && "
        f"sudo -n rm -f {shlex.quote(path)} /tmp/scholarflow-release.py"
    )
    ssh(host, command)
    return release_dir


def remote_action(host: str, release_dir: str, action: str) -> str:
    command = (
        f"sudo -n python3 {shlex.quote(release_dir + '/scripts/release.py')} "
        f"host-{action} --release {shlex.quote(release_dir)}"
    )
    return ssh(host, command, capture=True).stdout.strip()


def deploy_sequence(
    web_host: str,
    worker_host: str,
    commit: str,
    stage_host: Any,
    action: Any,
    check_web: Any,
) -> None:
    web_dir = stage_host(web_host, commit)
    worker_dir = stage_host(worker_host, commit)
    action(worker_host, worker_dir, "stop-worker")
    try:
        action(web_host, web_dir, "deploy-web")
    except ReleaseError:
        try:
            action(worker_host, worker_dir, "start-worker")
        except ReleaseError:
            print("网站发布失败，采集仍为旧版且保持停止。请检查主机后再恢复任务领取。", file=sys.stderr)
            raise
        print("网站发布失败，已尝试恢复旧版采集程序。", file=sys.stderr)
        raise
    updated = [(web_host, web_dir, "web")]
    try:
        if check_web(web_host, web_dir) != commit:
            raise ReleaseError("网站主机已部署版本与发布包不一致")
        # SSH 断开时，远端可能已经完成更新。按本次提交核对后再回退。
        updated.append((worker_host, worker_dir, "worker"))
        action(worker_host, worker_dir, "deploy-worker")
    except ReleaseError as failure:
        failed = []
        for host, folder, role in reversed(updated):
            try:
                action(host, folder, "rollback-" + role)
            except ReleaseError:
                failed.append(role)
        result = f"{'、'.join(failed)} 回退未确认" if failed else "已执行回退"
        raise ReleaseError(f"{failure}。{result}，请核对双机状态后再恢复任务领取") from failure


def deploy(args: argparse.Namespace) -> None:
    if not args.worker_drained:
        raise ReleaseError("请先暂停任务领取并确认当前批次已提交或回滚，再传入 --worker-drained")
    manifest = verify_archive(args.bundle)
    commit = manifest["commit"]
    bundle = args.bundle.resolve()
    deploy_sequence(
        args.web_host,
        args.worker_host,
        commit,
        lambda host, tag: stage(host, bundle, tag),
        remote_action,
        lambda host, release_dir: ssh(
            host,
            f"sudo -n python3 {shlex.quote(release_dir + '/scripts/release.py')} host-assert-version",
            capture=True,
        ).stdout.strip(),
    )
    print(f"网站与采集均已验证，版本 {commit}")


def quick_check(args: argparse.Namespace) -> None:
    if args.role == "web":
        script = "cd /opt/scholarflow/current-web && docker compose --env-file /etc/scholarflow/web.env -f deploy/web/compose.yaml ps --format json"
    else:
        script = "cd /opt/scholarflow/current-worker && docker compose --env-file /etc/scholarflow/worker.env -f deploy/worker/compose.yaml ps --format json"
    result = ssh(args.host, script, capture=True)
    try:
        rows = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    except json.JSONDecodeError as error:
        raise ReleaseError("远端 Compose 状态格式无效") from error
    expected_services = {"frontend", "web"} if args.role == "web" else {"worker"}
    services = {row.get("Service") for row in rows}
    if services != expected_services or any(
        row.get("State") != "running" or row.get("Health") != "healthy" for row in rows
    ):
        raise ReleaseError("部署后快速验证失败")
    print(f"{args.role} 主机 Compose 状态通过")


def update_env_tag(path: Path, commit: str) -> str:
    if not path.is_file():
        raise ReleaseError(f"主机环境文件不存在：{path}")
    content = path.read_text(encoding="utf-8")
    matches = re.findall(r"(?m)^SF_IMAGE_TAG=(.*)$", content)
    if len(matches) != 1:
        raise ReleaseError("主机环境文件必须且只能包含一个 SF_IMAGE_TAG")
    previous = matches[0].strip()
    updated = re.sub(r"(?m)^SF_IMAGE_TAG=.*$", f"SF_IMAGE_TAG={commit}", content)
    temp = path.with_name(path.name + ".release-tmp")
    temp.write_text(updated, encoding="utf-8")
    temp.chmod(path.stat().st_mode & 0o777)
    temp.replace(path)
    return previous


def docker_compose(role: str, tag: str, action: list[str]) -> subprocess.CompletedProcess[str]:
    compose, env_name = ROLE_CONFIG[role]
    if tag == "unused":
        # 首次部署尚无 current-worker，此时只查询容器状态。
        current = INSTALL_ROOT / f"current-{role}"
        folder = current.resolve() if current.is_symlink() else ROOT
    elif HEX_40.fullmatch(tag):
        folder = RELEASE_ROOT / tag
    else:
        raise ReleaseError(f"{role} 镜像版本无效")
    if not (folder / compose).is_file():
        raise ReleaseError(f"缺少 {role} 对应版本的 Compose 配置")
    env_file = STATE_ROOT / f"{env_name}.env"
    if not env_file.is_file():
        raise ReleaseError(f"缺少主机配置：{env_file}")
    environment = dict(os.environ, SF_IMAGE_TAG=tag)
    command = ["docker", "compose", "--env-file", str(env_file), "-f", str(folder / compose), *action]
    try:
        return subprocess.run(command, cwd=folder, env=environment, text=True, capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        raise ReleaseError(f"{role} Compose 操作失败") from error


def host_verify(args: argparse.Namespace) -> None:
    manifest = validate_manifest(args.release)
    try:
        subprocess.run(["docker", "load", "-i", str(args.release / "images.tar")], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for image in manifest["images"].values():
            inspect = subprocess.run(["docker", "image", "inspect", image["reference"], "--format", "{{.Id}}"], check=True, text=True, capture_output=True)
            if inspect.stdout.strip() != image["image_id"]:
                raise ReleaseError("主机上的镜像摘要与发布清单不符")
    except (OSError, subprocess.CalledProcessError) as error:
        raise ReleaseError("主机无法加载或核对发布镜像") from error
    print("发布包和五个镜像均已核验")


def host_migrate(release: Path, manifest: dict[str, Any]) -> None:
    env_file = STATE_ROOT / "migration.env"
    if not env_file.is_file() or env_file.stat().st_mode & 0o077:
        raise ReleaseError("迁移配置缺失或权限过宽，要求仅授权账号可读写")
    if not (STATE_ROOT / "rds-ca.crt").is_file():
        raise ReleaseError("RDS TLS CA 证书不存在")
    image = manifest["images"]["migration"]["reference"]
    sql = release / "backend/db/migration"
    command = [
        "docker", "run", "--rm", "--network", "host", "--env-file", str(env_file),
        "-v", "/etc/scholarflow/rds-ca.crt:/rds-ca.crt:ro",
        "-v", f"{sql}:/flyway/sql:ro", image, "migrate",
    ]
    try:
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([
            "docker", "run", "--rm", "--network", "host", "--env-file", str(env_file),
            "-v", "/etc/scholarflow/rds-ca.crt:/rds-ca.crt:ro",
            "-v", f"{sql}:/flyway/sql:ro", image, "validate",
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([
            "docker", "run", "--rm", "--network", "host", "--env-file", str(env_file),
            "-v", "/etc/scholarflow/rds-ca.crt:/rds-ca.crt:ro",
            "-v", f"{release / 'backend/db/permissions.sql'}:/migrations/permissions.sql:ro",
            manifest["images"]["postgres"]["reference"],
            "psql", "-XqwAt", "-v", "ON_ERROR_STOP=1", "-f", "/migrations/permissions.sql",
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError) as error:
        raise ReleaseError("数据库迁移或校验失败，网站与采集均保持旧版本") from error


def host_deploy(args: argparse.Namespace, role: str) -> None:
    manifest = validate_manifest(args.release)
    commit = manifest["commit"]
    active = STATE_ROOT / f"active-{role}-sha"
    previous_file = STATE_ROOT / f"previous-{role}-tag"
    if role == "web":
        host_migrate(args.release, manifest)
    env_file = STATE_ROOT / f"{role}.env"
    prior_tag = update_env_tag(env_file, commit)
    try:
        docker_compose(role, commit, ["config", "--quiet"])
        docker_compose(role, commit, ["up", "-d", "--wait", "--wait-timeout", "180"])
        docker_compose(role, commit, ["ps", "--format", "json"])
    except ReleaseError:
        restored = bool(prior_tag)
        if prior_tag:
            update_env_tag(env_file, prior_tag)
            try:
                docker_compose(role, prior_tag, ["up", "-d", "--wait", "--wait-timeout", "180"])
            except ReleaseError:
                restored = False
        else:
            update_env_tag(env_file, "")
            try:
                docker_compose(role, commit, ["down"])
                restored = True
            except ReleaseError:
                restored = False
        if restored:
            raise ReleaseError(f"{role} 健康验证失败，已恢复原镜像配置或停止未验证服务")
        raise ReleaseError(f"{role} 健康验证失败，未能确认旧版恢复状态")
    previous_file.write_text(prior_tag + "\n", encoding="utf-8")
    previous_file.chmod(0o600)
    current = INSTALL_ROOT / f"current-{role}"
    temporary_link = current.with_name(current.name + ".new")
    temporary_link.unlink(missing_ok=True)
    temporary_link.symlink_to(args.release, target_is_directory=True)
    temporary_link.replace(current)
    active.write_text(commit + "\n", encoding="utf-8")
    active.chmod(0o600)
    if role == "worker":
        (STATE_ROOT / "worker-was-running").unlink(missing_ok=True)
    print(f"{role} 已验证并记录版本 {commit}")


def host_rollback(args: argparse.Namespace, role: str) -> None:
    active_file = STATE_ROOT / f"active-{role}-sha"
    current = INSTALL_ROOT / f"current-{role}"
    # SHA 记录本身可能就是核验失败的原因，优先核对实际发布目录。
    if current.is_symlink():
        installed = current.resolve()
        if installed.parent != RELEASE_ROOT or not HEX_40.fullmatch(installed.name):
            raise ReleaseError(f"{role} 当前发布目录无效")
        active_tag = installed.name
    else:
        active_tag = active_file.read_text(encoding="utf-8").strip() if active_file.is_file() else ""
    # 人工回退从 current-* 调用，自动回退只撤销本次发布。
    automatic = args.release != current
    if automatic and (not HEX_40.fullmatch(args.release.name) or args.release.parent != RELEASE_ROOT):
        raise ReleaseError("自动回退的发布目录无效")
    if automatic and args.release.name != active_tag:
        raise ReleaseError(f"{role} 当前版本与本次发布不符，停止回退")
    previous = STATE_ROOT / f"previous-{role}-tag"
    if not previous.is_file():
        raise ReleaseError(f"没有可恢复的 {role} 版本记录")
    tag = previous.read_text(encoding="utf-8").strip()
    if not tag and automatic:
        docker_compose(role, active_tag, ["down"])
        update_env_tag(STATE_ROOT / f"{role}.env", "")
        current.unlink(missing_ok=True)
        active_file.unlink(missing_ok=True)
        previous.unlink()
        print(f"{role} 首次部署已撤销")
        return
    if not HEX_40.fullmatch(tag):
        raise ReleaseError("先前版本标记无效")
    target = RELEASE_ROOT / tag
    if not target.is_dir():
        raise ReleaseError("先前版本的发布包已不存在")
    update_env_tag(STATE_ROOT / f"{role}.env", tag)
    try:
        docker_compose(role, tag, ["config", "--quiet"])
        docker_compose(role, tag, ["up", "-d", "--wait", "--wait-timeout", "180"])
    except ReleaseError:
        if active_tag and HEX_40.fullmatch(active_tag):
            update_env_tag(STATE_ROOT / f"{role}.env", active_tag)
            try:
                docker_compose(role, active_tag, ["up", "-d", "--wait", "--wait-timeout", "180"])
            except ReleaseError:
                pass
        raise ReleaseError(f"{role} 回退健康检查失败，已尝试恢复当前版本")
    temporary_link = current.with_name(current.name + ".new")
    temporary_link.unlink(missing_ok=True)
    temporary_link.symlink_to(target, target_is_directory=True)
    temporary_link.replace(current)
    active_file.write_text(tag + "\n", encoding="utf-8")
    print(f"{role} 已恢复到 {tag}。数据库迁移不会自动降级")


def host_assert_version() -> None:
    path = STATE_ROOT / "active-web-sha"
    if not path.is_file():
        raise ReleaseError("网站主机尚无可核验的已部署版本")
    commit = path.read_text(encoding="utf-8").strip()
    if not HEX_40.fullmatch(commit):
        raise ReleaseError("网站主机版本记录无效")
    print(commit)


class MockHost:
    def __init__(self, role: str, version: str) -> None:
        self.role = role
        self.version = version
        self.running = True
        self.previous = version


def run_mock() -> dict[str, Any]:
    old = "a" * 40
    new = "b" * 40
    report: dict[str, Any] = {"scenarios": []}

    invalid_events: list[str] = []
    with tempfile.TemporaryDirectory(prefix="scholarflow-mock-invalid-") as temp:
        Path(temp, "release.json").write_text('{"schema_version":0}\n', encoding="utf-8")
        try:
            validate_manifest(Path(temp))
        except ReleaseError:
            report["scenarios"].append({"name": "manifest-mismatch", "passed": not invalid_events, "events": invalid_events})

    for name in (
        "web-failure-keeps-worker-old", "web-version-mismatch-keeps-worker-stopped",
        "staged-open-and-match-version", "worker-failure-rolls-back-both",
        "web-version-read-failure", "worker-reply-lost",
    ):
        web, worker = MockHost("web", old), MockHost("worker", old)
        events: list[str] = []

        def mock_stage(host: str, tag: str) -> str:
            events.append("stage-" + host)
            return "mock/" + host + "/" + tag

        def mock_action(host: str, folder: str, action_name: str) -> str:
            del folder
            events.append(action_name)
            target = web if host == "web" else worker
            if action_name == "stop-worker":
                target.running = False
            elif action_name == "start-worker":
                target.running = True
            elif action_name == "deploy-web":
                if name == "web-failure-keeps-worker-old":
                    raise ReleaseError("simulated web health failure")
                target.previous = target.version
                target.version = new
            elif action_name in ("rollback-web", "rollback-worker"):
                if target.version == new:
                    target.version = target.previous
            elif action_name == "deploy-worker":
                if name == "worker-failure-rolls-back-both":
                    target.previous = target.version
                    target.version = old
                    target.running = True
                    raise ReleaseError("simulated worker update failure and rollback")
                target.previous = target.version
                target.version = new
                target.running = True
                if name == "worker-reply-lost":
                    raise ReleaseError("simulated lost worker response")
            return ""

        def mock_check(host: str, folder: str) -> str:
            del host, folder
            events.append("web-health-check")
            if name == "web-version-read-failure":
                raise ReleaseError("simulated version read failure")
            if name == "web-version-mismatch-keeps-worker-stopped":
                return old
            return web.version

        with redirect_stderr(StringIO()):
            try:
                deploy_sequence("web", "worker", new, mock_stage, mock_action, mock_check)
            except ReleaseError:
                pass
        if name == "web-failure-keeps-worker-old":
            passed = web.version == old and worker.version == old and worker.running
        elif name in ("web-version-mismatch-keeps-worker-stopped", "web-version-read-failure"):
            passed = (web.version == worker.version == old and not worker.running
                      and events[-1] == "rollback-web" and "deploy-worker" not in events)
        elif name == "staged-open-and-match-version":
            passed = web.version == new and worker.version == new and worker.running
        else:
            passed = (web.version == worker.version == old and worker.running
                      and events[-3:] == ["deploy-worker", "rollback-worker", "rollback-web"])
        report["scenarios"].append({"name": name, "passed": passed, "events": events})
    report["passed"] = all(row["passed"] for row in report["scenarios"])
    return report


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="核验与分阶段发布 ScholarFlow，不在 GitHub Actions 保存部署密钥")
    commands = root.add_subparsers(dest="command", required=True)
    verify = commands.add_parser("verify", help="核验发布包及其 SHA-256 清单")
    verify.add_argument("bundle", type=Path)
    package = commands.add_parser("package", help="从 main 上成功的 build.yml 运行生成发布包")
    package.add_argument("--run-id", required=True)
    package.add_argument("--artifact-dir", required=True, type=Path)
    package.add_argument("--output", required=True, type=Path)
    deploy_parser = commands.add_parser("deploy", help="停止采集、迁移、部署网站并验证后部署采集")
    deploy_parser.add_argument("--bundle", required=True, type=Path)
    deploy_parser.add_argument("--web-host", required=True)
    deploy_parser.add_argument("--worker-host", required=True)
    deploy_parser.add_argument("--worker-drained", action="store_true")
    unpack_parser = commands.add_parser("unpack", help=argparse.SUPPRESS)
    unpack_parser.add_argument("--bundle", required=True, type=Path)
    unpack_parser.add_argument("--target", required=True, type=Path)
    check = commands.add_parser("quick-check", help="核对指定主机的 Compose 健康状态")
    check.add_argument("--role", choices=("web", "worker"), required=True)
    check.add_argument("--host", required=True)
    rollback = commands.add_parser("rollback", help="恢复指定主机的上一软件版本")
    rollback.add_argument("--role", choices=("web", "worker"), required=True)
    rollback.add_argument("--host", required=True)
    mock = commands.add_parser("mock", help="运行本地双机发布与失败恢复模拟")
    mock.add_argument("--output", type=Path)
    for name in ("host-verify", "host-stop-worker", "host-start-worker", "host-deploy-web", "host-deploy-worker", "host-rollback-web", "host-rollback-worker"):
        host = commands.add_parser(name, help=argparse.SUPPRESS)
        host.add_argument("--release", type=Path, required=True)
    commands.add_parser("host-assert-version", help=argparse.SUPPRESS)
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "verify":
            manifest = verify_archive(args.bundle)
            print(f"发布包校验通过：提交 {manifest['commit']}，Actions 运行 {manifest['run_id']}")
        elif args.command == "package":
            pack(args)
        elif args.command == "unpack":
            safe_extract(args.bundle, args.target)
            validate_manifest(args.target)
        elif args.command == "deploy":
            deploy(args)
        elif args.command == "quick-check":
            quick_check(args)
        elif args.command == "rollback":
            manifest_dir = "/opt/scholarflow/current-" + args.role
            remote_action(args.host, manifest_dir, "rollback-" + args.role)
        elif args.command == "mock":
            report = run_mock()
            rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(rendered, encoding="utf-8")
            print(rendered, end="")
            if not report["passed"]:
                return 1
        elif args.command == "host-verify":
            host_verify(args)
        elif args.command == "host-stop-worker":
            result = docker_compose("worker", "unused", ["ps", "--status", "running", "--services"])
            marker = STATE_ROOT / "worker-was-running"
            if "worker" in result.stdout.splitlines():
                docker_compose("worker", "unused", ["stop", "--timeout", "90", "worker"])
                marker.write_text("yes\n", encoding="utf-8")
                marker.chmod(0o600)
            else:
                marker.write_text("no\n", encoding="utf-8")
                marker.chmod(0o600)
        elif args.command == "host-start-worker":
            marker = STATE_ROOT / "worker-was-running"
            if marker.is_file() and marker.read_text(encoding="utf-8").strip() == "yes":
                docker_compose("worker", "unused", ["start", "worker"])
            marker.unlink(missing_ok=True)
        elif args.command == "host-deploy-web":
            host_deploy(args, "web")
        elif args.command == "host-deploy-worker":
            host_deploy(args, "worker")
        elif args.command == "host-assert-version":
            host_assert_version()
        elif args.command.startswith("host-rollback-"):
            host_rollback(args, args.command.removeprefix("host-rollback-"))
    except ReleaseError as error:
        print(f"release: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
