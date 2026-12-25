"""迁移命令的本机限制与凭据隔离，不连接数据库。"""

import subprocess
import unittest
from unittest.mock import patch

from migrate import connection_env, flyway, migrate


class MigrationTest(unittest.TestCase):
    def setUp(self):
        self.values = dict(
            SF_DB_HOST="127.0.0.1",
            SF_DB_PORT="25432",
            SF_DB_NAME="scholarflow_test",
            SF_DB_SCHEMA="scholar",
            SF_DB_MIGRATION_USER="sf_migration_test",
            SF_DB_MIGRATION_PASSWORD="fixture-only",
            SF_DB_WEB_USER="sf_web_test",
            SF_DB_WORKER_USER="sf_worker_test",
        )

    @patch("migrate.subprocess.run")
    def test_reject_invalid_config_before_connecting(self, run):
        for key, value in (
            ("SF_DB_HOST", "example.org"),
            ("SF_DB_PORT", "65536"),
            ("SF_DB_NAME", "db?currentSchema=public"),
            ("SF_DB_SCHEMA", "public"),
            ("SF_DB_WORKER_USER", self.values["SF_DB_MIGRATION_USER"]),
            ("SF_DB_MIGRATION_PASSWORD", ""),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                migrate({**self.values, key: value})
        run.assert_not_called()

    @patch("migrate.psql", return_value="f")
    @patch("migrate.flyway")
    def test_preflight_failure_stops_before_migration(self, execute, _query):
        with self.assertRaises(ValueError):
            migrate(self.values)
        execute.assert_not_called()

    @patch(
        "migrate.os.environ",
        {
            "FLYWAY_URL": "invalid",
            "SF_DB_WEB_PASSWORD": "unused",
            "PGSERVICE": "other",
            "FLYWAY_BASELINE_ON_MIGRATE": "true",
        },
    )
    @patch("migrate.subprocess.run")
    def test_isolate_connection_and_redact_errors(self, run):
        secret = self.values["SF_DB_MIGRATION_PASSWORD"]
        run.return_value = subprocess.CompletedProcess([], 1, stdout=secret.encode())
        with self.assertRaises(ValueError) as failure:
            flyway(connection_env(self.values))
        env = run.call_args.kwargs["env"]
        self.assertEqual(env["FLYWAY_URL"], "jdbc:postgresql://127.0.0.1:25432/scholarflow_test")
        self.assertEqual(env["FLYWAY_PASSWORD"], secret)
        self.assertNotIn(secret, str(failure.exception))
        self.assertNotIn(secret, str(run.call_args.args))
        for key in ("PGSERVICE", "PGPASSWORD", "SF_DB_WEB_PASSWORD", "FLYWAY_BASELINE_ON_MIGRATE"):
            self.assertNotIn(key, env)
