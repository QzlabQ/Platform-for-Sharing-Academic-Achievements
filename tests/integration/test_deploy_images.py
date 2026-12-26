"""REL-01 分阶段启动。使用已构建的镜像、临时证书和隔离 PostgreSQL，禁止连接开发服务。"""

import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[2]
SQL = ROOT / "docs/构件设计/数据库设计/sql"


def run(*args, env=None, data=None, timeout=120):
    result = subprocess.run(args, cwd=ROOT, env=env, text=True, input=data,
                            stdout=subprocess.PIPE, timeout=timeout, check=True)
    return result.stdout.strip()


def certificate(directory, name):
    key = directory / f"{name}.key"
    crt = directory / f"{name}.crt"
    run("openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
        "-nodes", "-days", "1", "-subj", f"/CN={name}",
        "-addext", f"subjectAltName=DNS:{name},IP:127.0.0.1",
        "-keyout", key, "-out", crt)
    return crt, key


class DeployImagesTest(unittest.TestCase):
    def setUp(self):
        self.name = "sf110-" + secrets.token_hex(5)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("SF_", "COMPOSE_", "POSTGRES_"))}
        self.tag = os.environ.get("SF_IMAGE_TAG") or run("git", "rev-parse", "HEAD")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.crt, key = certificate(self.tmp, "localhost")
        # 临时目录仅测试进程可访问。容器内 nginx 使用独立的非特权 UID。
        key.chmod(0o644)
        ca, db_key = certificate(self.tmp, "rds")
        self.env.update(
            SF_IMAGE_TAG=self.tag, SF_BIND_IP="127.0.0.1", SF_HTTPS_PORT=str(self.port),
            SF_DB_HOST="rds", SF_DB_NAME="scholarflow_test", SF_DB_CA=str(ca),
            SF_TLS_CERT=str(self.crt), SF_TLS_KEY=str(key),
            SF_REQUEST_HMAC_KEY=secrets.token_hex(32),
            SF_OBS_ENDPOINT="https://obs.example.invalid",
            SF_OBS_SOURCE_BUCKET="fixture-source", SF_OBS_PROOF_BUCKET="fixture-proof",
        )
        for role in ("WEB", "WORKER", "MIGRATION"):
            self.env[f"SF_DB_{role}_USER"] = "test_" + role.lower()
            self.env[f"SF_DB_{role}_PASSWORD"] = secrets.token_hex(24)
        self.env["POSTGRES_PASSWORD"] = secrets.token_hex(24)
        db_vars = ["POSTGRES_PASSWORD", *(k for k in self.env if k.startswith("SF_DB_"))]
        self.db = run(
            "docker", "run", "-d", "--rm", "--name", self.name,
            "--tmpfs", "/var/lib/postgresql/data", "-e", "POSTGRES_DB=scholarflow_test",
            *(arg for name in db_vars for arg in ("-e", name)),
            "-v", f"{ca}:/server.crt:ro", "-v", f"{db_key}:/server.key:ro",
            "postgres:16.16", "sh", "-ec",
            "install -o postgres -m 600 /server.key /tmp/pg.key; "
            "exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=/server.crt "
            "-c ssl_key_file=/tmp/pg.key", env=self.env)
        self.addCleanup(run, "docker", "stop", "-t", "5", self.db)
        run("docker", "exec", self.db, "sh", "-ec",
            "until pg_isready -q -h 127.0.0.1 -U postgres; do sleep 1; done", timeout=40)
        for user, scripts in [
            ("postgres", [ROOT / "deploy/local/roles.sql"]),
            ("test_migration", [*sorted(SQL.glob("0*.sql")), ROOT / "backend/db/permissions.sql"]),
        ]:
            run("docker", "exec", "-i", self.db, "psql", "-Xq", "-v", "ON_ERROR_STOP=1",
                "-U", user, "-d", "scholarflow_test",
                data="\n".join(f.read_text(encoding="utf-8") for f in scripts))

    def compose(self, role, *args):
        return run("docker", "compose", "--env-file", os.devnull,
                   "-p", f"{self.name}-{role}", "-f", f"deploy/{role}/compose.yaml",
                   *args, env=self.env, timeout=160)

    def start(self, role):
        network = f"{self.name}-{role}_default"
        template = ROOT / "deploy" / role / f"{role}.env.example"
        lines = template.read_text(encoding="utf-8").splitlines()
        self.assertIn("SF_OBS_VERSIONING=disabled", lines)
        self.env["SF_OBS_VERSIONING"] = "disabled"
        config = json.loads(self.compose(role, "config", "--format", "json"))
        app_env = config["services"][role]["environment"]
        self.assertEqual(app_env["SPRING_PROFILES_ACTIVE"], "demo")
        for variable in ("SF_DB_MIGRATION_PASSWORD", "SF_DB_WORKER_PASSWORD" if role == "web"
                         else "SF_DB_WEB_PASSWORD"):
            self.assertNotIn(variable, app_env)
        self.assertEqual(app_env["SF_OBS_SOURCE_BUCKET"], "fixture-source")
        self.assertEqual(app_env["SF_OBS_VERSIONING"], "disabled")
        if role == "web":
            self.assertEqual(app_env["SF_OBS_PROOF_BUCKET"], "fixture-proof")
            self.assertFalse(config["services"]["frontend"].get("environment"))
        else:
            self.assertNotIn("SF_OBS_PROOF_BUCKET", app_env)
            self.assertEqual(app_env["SF_COLLECTION_ENABLED"], "false")
        self.addCleanup(self.compose, role, "down", "--timeout", "5")
        self.compose(role, "create")
        run("docker", "network", "connect", "--alias", "rds", network, self.db)
        self.addCleanup(run, "docker", "network", "disconnect", network, self.db)
        self.compose(role, "up", "-d", "--wait", "--wait-timeout", "120")
        for service in self.compose(role, "config", "--services").splitlines():
            cid = self.compose(role, "ps", "-q", service)
            revision = run("docker", "inspect", "-f",
                           '{{index .Config.Labels "org.opencontainers.image.revision"}}', cid)
            self.assertEqual(revision, self.tag)
            if service != "frontend":
                self.assertFalse(run("docker", "port", cid))

    def request(self, path, status, *options):
        output = self.tmp / "response"
        code = run("curl", "--noproxy", "*", "--cacert", self.crt, "-sS", "-o", output,
                   "-w", "%{http_code}", *options, f"https://127.0.0.1:{self.port}{path}")
        self.assertEqual(code, str(status), path)
        return output.read_text(encoding="utf-8")

    def test_web_before_worker_without_css(self):
        self.start("web")
        page = self.request("/", 200)
        self.assertIn('id="root"', page)
        self.assertEqual(self.request("/admin/tasks", 200), page)
        script = page.split('src="')[1].split('"')[0]
        self.assertGreater(len(self.request(script, 200)), 100)
        self.request("/actuator/health", 404)
        rid = str(uuid.uuid4())
        for path in ("/api/v1/search?q=sample", "/api/v1/suggestions?q=sample"):
            body = json.loads(self.request(path, 503, "-H", f"X-Request-Id: {rid}"))
            self.assertEqual(body["request_id"], rid)
            self.assertEqual(body["code"], "SERVICE_UNAVAILABLE")
            self.assertEqual(body["schema_version"], "1.0")
        auto_id = json.loads(self.request("/api/v1/search", 503))["request_id"]
        self.assertEqual(str(uuid.UUID(auto_id)), auto_id)
        self.request("/api/v1/search", 400, "-H", "X-Request-Id: invalid")
        self.start("worker")
        self.compose("worker", "exec", "-T", "worker", "test", "-s", "/tmp/worker.heartbeat")
        connections = run("docker", "exec", self.db, "psql", "-XAt", "-U", "postgres",
                          "-c", "SELECT DISTINCT usename FROM pg_stat_activity JOIN pg_stat_ssl USING(pid) "
                          "WHERE ssl AND datname='scholarflow_test' ORDER BY usename")
        self.assertEqual(connections.splitlines(), ["test_web", "test_worker"])
        self.check_upload_proxy()

    def check_upload_proxy(self):
        # 保留真实入口，在同一临时网络用测试接收端替代尚未实现的文件导入服务。
        self.compose("web", "rm", "-sf", "web")
        probe = ROOT / "tests/integration/upload_probe.conf"
        container = run(
            "docker", "run", "--rm", "-d", "--platform", "linux/amd64",
            "--network", f"{self.name}-web_default", "--network-alias", "web",
            "-v", f"{probe}:/etc/nginx/nginx.conf:ro", f"scholarflow/frontend:{self.tag}")
        self.addCleanup(run, "docker", "stop", "-t", "3", container)
        self.compose("web", "exec", "-T", "frontend", "nginx", "-s", "reload")
        # 等待 Nginx 的 DNS 解析完成。
        for _ in range(30):
            if run("curl", "--noproxy", "*", "--cacert", self.crt, "-so", os.devnull,
                   "-w", "%{http_code}", f"https://127.0.0.1:{self.port}/api/v1/probe") == "403":
                break
            time.sleep(0.5)
        else:
            self.fail("Upload probe did not start")
        sample = self.tmp / "sample.csv"
        with sample.open("wb") as stream:
            stream.truncate(50 * 1024 * 1024)
        path = f"/api/v1/sources/{uuid.uuid4()}/imports?fixture=1"
        rid = str(uuid.uuid4())
        response = self.request(path, 200, "-F", f"file=@{sample}", "-H", "Authorization: Bearer fixture",
                                "-H", f"X-Request-Id: {rid}", "-b", "sample=present")
        target, received_id, length = response.split()
        self.assertEqual((target, received_id), (path, rid))
        self.assertGreater(int(length), sample.stat().st_size)
        with sample.open("ab") as stream:
            stream.truncate(53 * 1024 * 1024)
        problem = json.loads(self.request(path, 413, "-F", f"file=@{sample}", "-H", f"X-Request-Id: {rid}"))
        self.assertEqual(problem["code"], "PAYLOAD_TOO_LARGE")
        self.assertEqual(problem["request_id"], rid)


if __name__ == "__main__":
    unittest.main()
