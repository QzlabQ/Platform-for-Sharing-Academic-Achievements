"""本机数据库迁移。只传给 Flyway 和 psql 本次需要的配置。"""

import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
WRAPPER = BACKEND / ("mvnw.cmd" if os.name == "nt" else "mvnw")
REQUIRED = (
    "SF_DB_HOST",
    "SF_DB_PORT",
    "SF_DB_NAME",
    "SF_DB_SCHEMA",
    "SF_DB_MIGRATION_USER",
    "SF_DB_MIGRATION_PASSWORD",
    "SF_DB_WEB_USER",
    "SF_DB_WORKER_USER",
)


def connection_env(values: dict[str, str]) -> dict[str, str]:
    missing = [key for key in REQUIRED if not values.get(key, "").strip()]
    if missing:
        raise ValueError("Missing: " + ", ".join(missing))
    if values["SF_DB_HOST"] not in ("localhost", "127.0.0.1"):
        raise ValueError("SF_DB_HOST must be local")
    if (
        not re.fullmatch(r"[0-9]{1,5}", values["SF_DB_PORT"])
        or not 1 <= int(values["SF_DB_PORT"]) <= 65535
    ):
        raise ValueError("Invalid SF_DB_PORT")
    if values["SF_DB_SCHEMA"] != "scholar":
        raise ValueError("Expected SF_DB_SCHEMA=scholar")
    roles = [values[f"SF_DB_{role}_USER"] for role in ("MIGRATION", "WEB", "WORKER")]
    if len(set(roles)) != 3:
        raise ValueError("Migration, web and worker roles must be distinct")
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", values["SF_DB_NAME"]):
        raise ValueError("Invalid SF_DB_NAME")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("SF_", "PG", "FLYWAY_", "MAVEN_ARGS"))
    }
    return dict(
        env,
        PGHOST="127.0.0.1",
        PGPORT=values["SF_DB_PORT"],
        PGDATABASE=values["SF_DB_NAME"],
        PGUSER=roles[0],
        PGPASSWORD=values["SF_DB_MIGRATION_PASSWORD"],
        PGCLIENTENCODING="UTF8",
        PGCONNECT_TIMEOUT="5",
        SF_DB_WEB_USER=roles[1],
        SF_DB_WORKER_USER=roles[2],
    )


def flyway(env: dict[str, str], target: str = "latest") -> None:
    options = dict(env)
    options["FLYWAY_URL"] = f"jdbc:postgresql://127.0.0.1:{env['PGPORT']}/{env['PGDATABASE']}"
    options["FLYWAY_USER"] = options.pop("PGUSER")
    options["FLYWAY_PASSWORD"] = options.pop("PGPASSWORD")
    options["FLYWAY_TARGET"] = target
    result = subprocess.run(
        [str(WRAPPER), "-B", "-ntp", "-N", "flyway:migrate", "flyway:validate"],
        cwd=BACKEND,
        env=options,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if result.returncode:
        if b"V005: invalid or duplicate credential_ref" in result.stdout:
            raise ValueError("V005: invalid or duplicate credential_ref")
        # Maven 的异常可能包含连接配置或业务数据，只转述可用于排查的摘要。
        status = re.search(rb"SQL State\s*:\s*([0-9A-Z]{5})", result.stdout)
        reason = (
            f"SQLSTATE {status[1].decode()}"
            if status
            else "check Maven, connectivity and Flyway history"
        )
        raise ValueError(f"Flyway failed: {reason}")


def psql(env: dict[str, str], sql: str) -> str:
    return subprocess.run(
        ["psql", "-XqwAt", "-v", "ON_ERROR_STOP=1", "-f", "-"],
        input=sql,
        encoding="utf-8",
        stdout=subprocess.PIPE,
        env=env,
        check=True,
    ).stdout.strip()


def migrate(values: dict[str, str]) -> None:
    env = connection_env(values)
    role_allowed = """
        SELECT NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolbypassrls)
            AND has_database_privilege(current_database(), 'CREATE')
            AND has_schema_privilege('public', 'CREATE')
        FROM pg_roles WHERE rolname = current_user;
    """
    if psql(env, role_allowed) != "t":
        raise ValueError("Check migration role privileges")
    history_allowed = """
        SELECT to_regnamespace('scholar') IS NULL
            OR to_regclass('public.flyway_schema_history') IS NOT NULL;
    """
    if psql(env, history_allowed) != "t":
        raise ValueError("Existing scholar schema without Flyway migration history")
    flyway(env)
    psql(env, (BACKEND / "db/permissions.sql").read_text(encoding="utf-8"))
