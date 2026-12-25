"""发布包核验及部署失败保护的离线检查。"""

import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from scripts import release


def put(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def make_release(folder: Path) -> dict:
    commit = "b" * 40
    contents = {
        "images.tar": b"test image archive",
        "deploy/web/compose.yaml": b"web compose",
        "deploy/worker/compose.yaml": b"worker compose",
        "scripts/release.py": b"release tool",
        "backend/db/permissions.sql": b"select 1;",
    }
    for version, name in enumerate((
        "V001__initial_schema.sql", "V002__business_rules.sql", "V003__queries.sql",
        "V004__api_contract.sql", "V005__accounts.sql",
    ), 1):
        contents[f"backend/db/migration/{name}"] = f"-- migration {version}".encode()
    for name, content in contents.items():
        put(folder / name, content)
    report = {
        "head_sha": commit,
        "run_id": 12345,
        "rollback_compatible": True,
        "checks": [{"name": "isolated-deploy", "conclusion": "success"}],
    }
    put(folder / "report.json", (json.dumps(report) + "\n").encode())
    images = {
        name: {
            "reference": f"scholarflow/{name}:{commit}",
            "image_id": "sha256:" + f"{index:064x}",
        }
        for index, name in enumerate(sorted(release.IMAGE_KEYS), 1)
    }
    report["images"] = images
    put(folder / "report.json", (json.dumps(report) + "\n").encode())
    manifest = {
        "schema_version": 1,
        "commit": commit,
        "run_id": 12345,
        "source_branch": "main",
        "workflow_path": ".github/workflows/build.yml",
        "workflow_conclusion": "success",
        "rollback_compatible": True,
        "checks": report["checks"],
        "images": images,
        "files": {
            name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
            for name in contents | {"report.json": b""}
        },
    }
    put(folder / "release.json", (json.dumps(manifest) + "\n").encode())
    return manifest


class ReleaseTests(unittest.TestCase):
    def test_manifest_accepts_complete_successful_release(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            make_release(folder)
            manifest = release.validate_manifest(folder)
            self.assertEqual(manifest["commit"], "b" * 40)
            self.assertEqual(set(manifest["images"]), release.IMAGE_KEYS)

    def test_release_archive_round_trip(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "tree"
            archive = Path(temp) / "release.tar.gz"
            make_release(folder)
            with tarfile.open(archive, "w:gz") as package:
                for path in sorted(folder.rglob("*")):
                    package.add(path, arcname=path.relative_to(folder).as_posix(), recursive=False)
            self.assertEqual(release.verify_archive(archive)["commit"], "b" * 40)

    def test_changed_migration_is_rejected_before_deployment(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            make_release(folder)
            (folder / "backend/db/migration/V002__business_rules.sql").write_text("changed")
            with self.assertRaisesRegex(release.ReleaseError, "摘要不符"):
                release.validate_manifest(folder)

    def test_unknown_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            make_release(folder)
            put(folder / "operator-secret.txt", b"private")
            with self.assertRaisesRegex(release.ReleaseError, "文件与校验清单不一致"):
                release.validate_manifest(folder)

    def test_archive_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "unsafe.tar.gz"
            with tarfile.open(archive, "w:gz") as package:
                info = tarfile.TarInfo("../outside")
                info.size = 1
                package.addfile(info, io.BytesIO(b"x"))
            with self.assertRaisesRegex(release.ReleaseError, "不安全"):
                release.safe_extract(archive, Path(temp) / "out")

    def test_failed_web_health_restores_old_tag_and_keeps_worker_out_of_scope(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            package = root / "release"
            manifest = make_release(package)
            state = root / "etc/scholarflow"
            state.mkdir(parents=True)
            (state / "web.env").write_text("SF_IMAGE_TAG=" + "a" * 40 + "\nSECRET=not-read\n")
            args = type("Args", (), {"release": package})()
            actions = []

            def fake_compose(role, tag, action):
                actions.append((role, tag, action[0]))
                if tag == manifest["commit"] and action[0] == "up":
                    raise release.ReleaseError("simulated health failure")

            with patch.object(release, "STATE_ROOT", state), \
                 patch.object(release, "INSTALL_ROOT", root / "opt/scholarflow"), \
                 patch.object(release, "RELEASE_ROOT", root / "opt/scholarflow/releases"), \
                 patch.object(release, "host_migrate") as migrate, \
                 patch.object(release, "docker_compose", side_effect=fake_compose):
                with self.assertRaisesRegex(release.ReleaseError, "已恢复"):
                    release.host_deploy(args, "web")
            migrate.assert_called_once()
            self.assertEqual((state / "web.env").read_text().splitlines()[0], "SF_IMAGE_TAG=" + "a" * 40)
            self.assertFalse((state / "active-web-sha").exists())
            self.assertEqual([row[0] for row in actions], ["web"] * 3)
            self.assertEqual(actions[-1][1], "a" * 40)

    def test_migration_failure_leaves_web_config_untouched(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            package = root / "release"
            make_release(package)
            state = root / "etc/scholarflow"
            state.mkdir(parents=True)
            (state / "web.env").write_text("SF_IMAGE_TAG=" + "a" * 40 + "\n")
            args = type("Args", (), {"release": package})()
            with patch.object(release, "STATE_ROOT", state), \
                 patch.object(release, "host_migrate", side_effect=release.ReleaseError("migration failed")), \
                 patch.object(release, "docker_compose") as compose:
                with self.assertRaisesRegex(release.ReleaseError, "migration failed"):
                    release.host_deploy(args, "web")
            compose.assert_not_called()
            self.assertEqual((state / "web.env").read_text(), "SF_IMAGE_TAG=" + "a" * 40 + "\n")

    def test_failed_first_deploy_clears_tag_and_stops_unverified_service(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            package = root / "release"
            make_release(package)
            state = root / "etc/scholarflow"
            state.mkdir(parents=True)
            env_file = state / "worker.env"
            env_file.write_text("SF_IMAGE_TAG=\n")
            args = type("Args", (), {"release": package})()
            operations = []

            def fail_new_version(role, tag, action):
                operations.append((tag, action[0]))
                if tag != "b" * 40 or action[0] != "down":
                    raise release.ReleaseError("simulated failed deployment")

            with patch.object(release, "STATE_ROOT", state), \
                 patch.object(release, "INSTALL_ROOT", root / "opt/scholarflow"), \
                 patch.object(release, "RELEASE_ROOT", root / "opt/scholarflow/releases"), \
                 patch.object(release, "docker_compose", side_effect=fail_new_version):
                with self.assertRaisesRegex(release.ReleaseError, "已恢复"):
                    release.host_deploy(args, "worker")
            self.assertEqual(env_file.read_text(), "SF_IMAGE_TAG=\n")
            self.assertEqual(operations[-1], ("b" * 40, "down"))
            self.assertFalse((state / "active-worker-sha").exists())

    def test_failed_rollback_restores_active_version_configuration(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            state = root / "etc/scholarflow"
            release_root = root / "opt/scholarflow/releases"
            state.mkdir(parents=True)
            (release_root / ("a" * 40)).mkdir(parents=True)
            (state / "worker.env").write_text("SF_IMAGE_TAG=" + "b" * 40 + "\n")
            (state / "previous-worker-tag").write_text("a" * 40 + "\n")
            (state / "active-worker-sha").write_text("b" * 40 + "\n")
            args = type("Args", (), {})()
            operations = []

            def fail_old(role, tag, action):
                operations.append((tag, action[0]))
                if tag == "a" * 40 and action[0] == "up":
                    raise release.ReleaseError("simulated health failure")

            with patch.object(release, "STATE_ROOT", state), \
                 patch.object(release, "INSTALL_ROOT", root / "opt/scholarflow"), \
                 patch.object(release, "RELEASE_ROOT", release_root), \
                 patch.object(release, "docker_compose", side_effect=fail_old):
                with self.assertRaisesRegex(release.ReleaseError, "恢复当前版本"):
                    release.host_rollback(args, "worker")
            self.assertEqual((state / "worker.env").read_text(), "SF_IMAGE_TAG=" + "b" * 40 + "\n")
            self.assertEqual(operations[-1], ("b" * 40, "up"))
            self.assertEqual((state / "active-worker-sha").read_text(), "b" * 40 + "\n")

    def test_mock_exercises_staging_and_failure_cases(self):
        report = release.run_mock()
        self.assertTrue(report["passed"])
        self.assertEqual(len(report["scenarios"]), 5)
        self.assertTrue(all(row["passed"] for row in report["scenarios"]))


if __name__ == "__main__":
    unittest.main()
