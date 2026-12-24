"""在临时 Compose 项目中验证建库、TCP 就绪和角色隔离。"""

import os
import secrets
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / "deploy/local"


class LocalPostgresTest(unittest.TestCase):
    def check_database(self, test: bool) -> None:
        prefix = "SF_TEST_DB_" if test else "SF_DB_"
        suffix = "-test" if test else ""
        service = "postgres" + suffix
        environment = {k: v for k, v in os.environ.items() if not k.startswith(("SF_", "COMPOSE_"))}
        if not test:
            environment["SF_DB_NAME"] = "scholarflow"
        for role in ("MIGRATION", "WEB", "WORKER"):
            if not test:
                environment[prefix + role + "_USER"] = "sf_" + role.lower()
            environment[prefix + role + "_PASSWORD"] = secrets.token_hex(24) + "'!"

        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as folder:
            path = Path(folder)
            (path / "delay.sql").write_text("SELECT pg_sleep(16);\n", encoding="utf-8")
            override = path / "override.yaml"
            override.write_text(
                f"services:\n  {service}:\n    ports: !override []\n    volumes:\n"
                f"      - {path}/delay.sql:/docker-entrypoint-initdb.d/20-delay.sql:ro\n",
                encoding="utf-8",
            )
            file = LOCAL / ("compose.test.yaml" if test else "compose.yaml")

            def compose(*args: str) -> str:
                return subprocess.check_output(
                    ["docker", "compose", "-p", project, "--env-file", os.devnull,
                     "-f", file, "-f", override, *args],
                    env=environment, text=True, timeout=100,
                ).strip()

            def query(sql: str) -> str:
                return compose(
                    "exec", "-T", service, "sh", "-ec",
                    'PGPASSWORD="$SF_DB_MIGRATION_PASSWORD" psql -XwAt -v ON_ERROR_STOP=1 '
                    '-h 127.0.0.1 -d "$POSTGRES_DB" -U "$SF_DB_MIGRATION_USER" -c "$1"',
                    "sh", sql,
                )

            project = "sf-check-" + secrets.token_hex(6)
            try:
                self.assertEqual(set(compose("config", "--services").splitlines()),
                                 {service, "search" + suffix})
                start = time.monotonic()
                compose("up", "-d", "--wait", service)
                self.assertGreaterEqual(time.monotonic() - start, 16)
                self.assertEqual(
                    query("SELECT rolname, rolsuper, rolcreatedb, rolcreaterole FROM pg_roles "
                          "WHERE rolname = current_user"),
                    ("sf_migration_test" if test else "sf_migration") + "|f|f|f",
                )
                query("CREATE SCHEMA scholar; CREATE TABLE scholar.probe(id int); "
                      "INSERT INTO scholar.probe VALUES (42)")
                if not test:
                    compose("down")
                    compose("up", "-d", "--wait", service)
                    self.assertEqual(query("SELECT id FROM scholar.probe"), "42")
            finally:
                compose("down", "-v")

    def test_development(self):
        self.check_database(False)

    def test_independent_test_stack(self):
        self.check_database(True)


if __name__ == "__main__":
    unittest.main()
