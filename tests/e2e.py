#!/usr/bin/env python3
"""Black-box tests against a built image. Requires Python 3 and Docker only."""

import argparse
import json
import os
from pathlib import Path
import shutil
import smtplib
import socket
import subprocess
import tempfile
import time
import urllib.request
import uuid


ROOT = Path(__file__).resolve().parents[1]


def command(*args, check=True, timeout=180):
    result = subprocess.run(args, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=timeout)
    if check and result.returncode:
        raise AssertionError(f"Command failed: {' '.join(args)}\n{result.stdout}")
    return result.stdout.strip()


def wait_for(description, predicate, timeout=120):
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            if predicate():
                return
        except (AssertionError, OSError, ValueError) as error:
            last_error = error
        time.sleep(1)
    raise AssertionError(f"Timed out: {description}; last error: {last_error}")


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print(f"PASS {message}", flush=True)


class Suite:
    def __init__(self, image, platform):
        self.image = image
        self.platform = platform
        self.prefix = f"laravel-e2e-{uuid.uuid4().hex[:10]}"
        self.containers = []
        self.volumes = []
        (ROOT / "tmp").mkdir(exist_ok=True)
        self.temp = Path(tempfile.mkdtemp(prefix=self.prefix, dir=ROOT / "tmp"))
        self.project = self.temp / "app"
        # Non-default IDs also exercise remapping; use host IDs for Linux bind mounts.
        self.uid = os.getuid() or 1234
        self.gid = os.getgid() or 1234
        self.environment = {
            "APP_UID": str(self.uid), "APP_GID": str(self.gid),
            "MYSQL_DATABASE": "e2e", "MYSQL_USER": "tester",
            "MYSQL_PASSWORD": "e2e'pass\\word", "MYSQL_ROOT_PASSWORD": "root'e2e\\pass",
            "APP_ENV": "local", "APP_DEBUG": "true",
            "APP_KEY": "base64:YWJjZGVmZ2hpamtsbW5vcHFyc3R1dnd4eXoxMjM0NTY=",
            "DB_CONNECTION": "mysql", "DB_HOST": "127.0.0.1", "DB_PORT": "3306",
            "DB_DATABASE": "e2e", "DB_USERNAME": "tester", "DB_PASSWORD": "e2e'pass\\word",
            "CACHE_STORE": "redis", "REDIS_CLIENT": "phpredis", "REDIS_HOST": "127.0.0.1",
            "QUEUE_CONNECTION": "redis", "SESSION_DRIVER": "array",
            "MAIL_MAILER": "smtp", "MAIL_HOST": "127.0.0.1", "MAIL_PORT": "2525",
            "MAIL_FROM_ADDRESS": "laravel@example.test", "MAIL_FROM_NAME": "E2E",
            "LOG_CHANNEL": "stderr",
        }

    def docker(self, *args, **kwargs):
        return command("docker", *args, **kwargs)

    def volume(self, suffix):
        name = f"{self.prefix}-{suffix}"
        self.docker("volume", "create", name)
        self.volumes.append(name)
        return name

    def start(self, suffix, volume=None, enabled=False, project=True, extra_env=None, mounts=()):
        name = f"{self.prefix}-{suffix}"
        self.containers.append(name)
        args = ["run", "-d", "--platform", self.platform, "--name", name,
                "--stop-timeout", "120"]
        env = dict(self.environment)
        env.update(QUEUE_ENABLED=str(enabled).lower(), SCHEDULER_ENABLED=str(enabled).lower())
        env.update(extra_env or {})
        for key, value in env.items():
            args += ["-e", f"{key}={value}"]
        for port in (8080, 9000, 2525, 3306, 6379):
            args += ["-p", f"127.0.0.1::{port}"]
        if project:
            args += ["--mount", f"type=bind,src={self.project},dst=/var/www/html"]
        if volume:
            mount_type = "bind" if isinstance(volume, Path) else "volume"
            args += ["--mount", f"type={mount_type},src={volume},dst=/var/lib/mysql"]
        for mount in mounts:
            args += ["--mount", mount]
        self.docker(*args, self.image)
        return name

    def exec(self, name, *args, **kwargs):
        return self.docker("exec", name, *args, **kwargs)

    def healthy(self, name):
        def ready():
            state = json.loads(self.docker("inspect", name))[0]["State"]
            if not state["Running"]:
                raise AssertionError(self.docker("logs", name))
            return state.get("Health", {}).get("Status") == "healthy"
        wait_for(f"{name} healthy", ready, timeout=240)

    def url(self, name, port, path):
        address = self.docker("port", name, f"{port}/tcp").splitlines()[0]
        return f"http://{address}{path}"

    def host_port(self, name, port):
        return int(self.docker("port", name, f"{port}/tcp").splitlines()[0].rsplit(":", 1)[1])

    def get(self, name, path, port=8080, as_json=True):
        with urllib.request.urlopen(self.url(name, port, path), timeout=10) as response:
            data = response.read().decode()
        return json.loads(data) if as_json else data

    def rejected(self, name, description):
        wait_for(description, lambda: self.docker(
            "inspect", "--format", "{{.State.Running}}", name) == "false")
        check(self.docker("inspect", "--format", "{{.State.ExitCode}}", name) != "0", description)
        return self.docker("logs", name)

    def stop(self, name):
        self.docker("stop", name)
        code = self.docker("inspect", "--format", "{{.State.ExitCode}}", name)
        check(code == "0", f"{name}: graceful shutdown (exit {code})")
        self.docker("rm", name)
        self.containers.remove(name)

    def prepare(self):
        self.project.mkdir()
        # If run as root in CI, allow the mapped application user to create the fixture.
        os.chmod(self.temp, 0o755)
        if os.getuid() == 0:
            os.chown(self.project, self.uid, self.gid)
        setup = f"{self.prefix}-setup"
        self.containers.append(setup)
        print(f"Creating a real Laravel 13 application ({self.platform})...", flush=True)
        self.docker(
            "run", "--name", setup, "--platform", self.platform,
            "-e", f"APP_UID={self.uid}", "-e", f"APP_GID={self.gid}",
            "--mount", f"type=bind,src={self.project},dst=/var/www/html",
            self.image, "app", "composer", "create-project", "--prefer-dist",
            "--no-interaction", "--no-dev", "--no-scripts",
            "laravel/laravel", ".", "^13.0", timeout=600,
        )
        self.docker("rm", setup)
        self.containers.remove(setup)
        fixtures = ROOT / "tests" / "fixtures"
        shutil.copyfile(fixtures / "routes.php", self.project / "routes/web.php")
        shutil.copyfile(fixtures / "console.php", self.project / "routes/console.php")
        (self.project / "app/Jobs").mkdir(exist_ok=True)
        shutil.copyfile(fixtures / "E2eJob.php", self.project / "app/Jobs/E2eJob.php")
        shutil.copyfile(fixtures / "migration.php",
                        self.project / "database/migrations/2026_01_01_000000_e2e.php")
        (self.project / "public/e2e-static.txt").write_text("static served by Caddy")
        (self.project / "public/e2e-live.php").write_text("<?php echo 'before-edit';")
        (self.project / "package.json").write_text(json.dumps({
            "private": True,
            "dependencies": {"puppeteer": "26.3.0"},
            "scripts": {"build": "node -e \"require('fs').writeFileSync('public/built.txt', 'built')\""},
        }))

    def run(self):
        self.prepare()
        data = self.volume("mysql")
        name = self.start("disabled", data)
        self.healthy(name)
        check(self.exec(name, "php", "-r",
                        'echo implode(",", array_diff(["pdo_mysql","redis","mbstring","xml","curl","zip","bcmath","intl","gd","Zend OPcache"], get_loaded_extensions()));') == "",
              "required PHP extensions installed")
        check(self.exec(name, "app", "id", "-u") == str(self.uid), "application UID remapped")
        check(self.exec(name, "app", "id", "-g") == str(self.gid), "application GID remapped")
        for tool in ("composer", "node", "npm", "jscpd"):
            check(bool(self.exec(name, "app", tool, "--version")), f"{tool} runs as application user")
        check(self.exec(name, "app", "node", "--version").startswith("v26."),
              "Node.js 26 runs as application user")
        check("nodesource" in self.exec(name, "dpkg-query", "-W", "-f=${Version}", "nodejs"),
              "Node.js package comes from NodeSource")
        check(self.exec(name, "dpkg-query", "-S", "/usr/bin/npm").startswith("nodejs:"),
              "npm is provided by the NodeSource nodejs package")
        packages = self.exec(name, "dpkg-query", "-W", "-f=${binary:Package} ${db:Status-Status}\\n")
        ubuntu_node_packages = [
            line.split()[0] for line in packages.splitlines()
            if line.split()[-1] == "installed"
            and (line.split()[0].split(":")[0] in ("npm", "nodejs-doc")
                 or line.split()[0].startswith("libnode"))
        ]
        check(not ubuntu_node_packages,
              f"Ubuntu Node.js/npm packages are absent: {ubuntu_node_packages}")
        check("Chromium" in self.exec(name, "app", "chromium", "--version"),
              "native Chromium runs as application user")
        status = self.exec(name, "supervisorctl", "-c", "/opt/laravel-docker/supervisord.conf",
                           "status", check=False)
        check(all(any(line.startswith(service) and "STOPPED" in line for line in status.splitlines())
                  for service in ("queue", "scheduler")), "workers and scheduler disabled by default")
        check(not (self.project / "public/built.txt").exists(), "startup does not build assets")
        tables = self.exec(name, "app", "php", "-r",
                          '$p=new PDO("mysql:host=127.0.0.1;dbname=e2e","tester",getenv("DB_PASSWORD")); echo count($p->query("SHOW TABLES")->fetchAll());')
        check(tables == "0", "startup does not run Laravel migrations")
        self.exec(name, "app", "php", "artisan", "migrate", "--force")
        self.exec(name, "app", "composer", "require", "spatie/browsershot:5.5.5",
                  "--no-interaction", "--no-scripts", "--update-no-dev", timeout=600)
        self.exec(name, "app", "npm", "install", "--no-audit", "--no-fund")
        self.exec(name, "app", "npm", "run", "build")
        check(self.get(name, "/built.txt", as_json=False) == "built", "manual npm build served over HTTP")
        with urllib.request.urlopen(self.url(name, 8080, "/e2e/pdf"), timeout=90) as response:
            pdf = response.read()
            check(response.headers.get_content_type() == "application/pdf",
                  "Laravel serves a Chromium-generated PDF")
        check(pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF") and len(pdf) > 1000,
              "Browsershot and Puppeteer produce a complete PDF with system Chromium")
        owner = (self.project / "storage/app/e2e.pdf").stat()
        check((owner.st_uid, owner.st_gid) == (self.uid, self.gid),
              "PDF generated through PHP-FPM has configured host ownership")
        check(self.exec(name, "app", "sh", "-c",
                        'test "$PUPPETEER_SKIP_DOWNLOAD" = true && test ! -d "$HOME/.cache/puppeteer" && echo skipped') == "skipped",
              "Puppeteer uses the bundled Chromium without downloading another browser")
        check(self.get(name, "/e2e-static.txt", as_json=False) == "static served by Caddy", "static HTTP serving")
        check(self.get(name, "/e2e-live.php", as_json=False) == "before-edit", "PHP served by FPM")
        (self.project / "public/e2e-live.php").write_text("<?php echo 'after-edit';")
        wait_for("bind-mounted edits reflected", lambda: self.get(name, "/e2e-live.php", as_json=False) == "after-edit")
        check(True, "bind-mounted PHP edits take effect without rebuilding")
        check(self.get(name, "/e2e/write") == {"database": 1, "cache": "cached"},
              "real Laravel HTTP request writes MySQL and Redis and sends email")
        messages = self.get(name, "/api/v1/mailbox/e2e", port=9000)
        check(len(messages) == 1 and messages[0]["subject"] == "Laravel E2E", "Inbucket captured Laravel SMTP mail")
        message = self.get(name, f"/api/v1/mailbox/e2e/{messages[0]['id']}", port=9000)
        check("Laravel end-to-end mail body" in message["body"]["text"], "captured email body matches")
        check("inbucket" in self.get(name, "/", port=9000, as_json=False).lower(), "Inbucket web UI loads")
        with smtplib.SMTP("127.0.0.1", self.host_port(name, 2525), timeout=10) as smtp:
            smtp.sendmail("host@example.test", "host@example.test",
                          "Subject: Host SMTP\r\n\r\nSent through the published port")
        check(len(self.get(name, "/api/v1/mailbox/host", port=9000)) == 1, "published SMTP port captures host mail")
        with socket.create_connection(("127.0.0.1", self.host_port(name, 6379)), timeout=10) as connection:
            connection.sendall(b"*1\r\n$4\r\nPING\r\n")
            check(connection.recv(128) == b"+PONG\r\n", "published Redis port responds")
        with socket.create_connection(("127.0.0.1", self.host_port(name, 3306)), timeout=10) as connection:
            check(connection.recv(256)[4] == 10, "published MySQL port sends a server handshake")
        state = self.get(name, "/e2e/read")
        check(not state["job"] and not state["scheduler"], "optional processes do not execute while disabled")
        check(self.get(name, "/e2e/identity") == {"uid": self.uid, "gid": self.gid},
              "PHP-FPM runs as the configured user")
        owner = (self.project / "storage/app/http-owner.txt").stat()
        check((owner.st_uid, owner.st_gid) == (self.uid, self.gid),
              "PHP-FPM writes mounted files with host user ownership")
        # The scanner must detect actual duplication, not just print a version.
        self.exec(name, "app", "bash", "-c",
                  "mkdir -p storage/duplicates; cp routes/web.php storage/duplicates/a.php; cp routes/web.php storage/duplicates/b.php")
        result = subprocess.run(["docker", "exec", name, "app", "jscpd", "storage/duplicates",
                                 "--threshold", "0"], capture_output=True, text=True, timeout=60)
        check(result.returncode == 1 and "duplicat" in (result.stdout + result.stderr).lower(),
              "Jscpd detects duplicated PHP")
        # Connect through the container network interface, as published host ports do.
        ip = self.docker("inspect", "--format", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", name)
        check(self.exec(name, "redis-cli", "-h", ip, "ping") == "PONG", "Redis accepts non-loopback connections")
        check(self.exec(name, "app", "php", "-r",
                        f'$p=new PDO("mysql:host={ip};dbname=e2e","tester",getenv("DB_PASSWORD")); echo $p->query("SELECT 1")->fetchColumn();') == "1",
              "MySQL accepts non-loopback connections")
        self.stop(name)
        # Enabled processes must wait for a project that is not ready yet, not give up.
        (self.project / "artisan").rename(self.project / "artisan.aside")
        name = self.start("enabled", data, enabled=True, extra_env={
            "MYSQL_DATABASE": "ignored", "MYSQL_USER": "ignored",
            "MYSQL_PASSWORD": "ignored", "MYSQL_ROOT_PASSWORD": "ignored",
        })
        self.healthy(name)
        wait_for("optional processes announce waiting", lambda: all(
            f"{process}: Waiting for a mounted Laravel project" in self.docker("logs", name)
            for process in ("queue", "scheduler")))
        time.sleep(10)  # Longer than Supervisor needs to give up on a process that exits.
        status = self.exec(name, "supervisorctl", "-c", "/opt/laravel-docker/supervisord.conf",
                           "status", check=False)
        check(all(any(line.startswith(service) and "RUNNING" in line for line in status.splitlines())
                  for service in ("queue", "scheduler")),
              "enabled processes wait for an incomplete project")
        (self.project / "artisan.aside").rename(self.project / "artisan")
        state = self.get(name, "/e2e/read")
        check(state["database"] == 1, "MySQL data survives container recreation")
        check(True, "initialization variables do not change existing database credentials")
        check(state["cache"] is None, "Redis data is discarded on container recreation")
        check(self.get(name, "/api/v1/mailbox/e2e", port=9000) == [], "Inbucket memory store is disposable")
        self.get(name, "/e2e/write")
        wait_for("queue worker executes job", lambda: self.get(name, "/e2e/read")["job"])
        wait_for("scheduler executes task", lambda: self.get(name, "/e2e/read")["scheduler"], timeout=100)
        check(True, "opt-in Redis queue worker and Laravel scheduler execute real tasks")
        for filename in ("job.txt", "scheduler.txt"):
            owner = (self.project / "storage/app" / filename).stat()
            check((owner.st_uid, owner.st_gid) == (self.uid, self.gid),
                  f"{filename} has configured ownership")
        # A stopped required service must make the health check fail, then recover.
        self.exec(name, "supervisorctl", "-c", "/opt/laravel-docker/supervisord.conf", "stop", "redis")
        result = subprocess.run(["docker", "exec", name, "healthcheck"], capture_output=True)
        check(result.returncode != 0, "health check detects a failed required service")
        self.exec(name, "supervisorctl", "-c", "/opt/laravel-docker/supervisord.conf", "start", "redis")
        wait_for("health recovers", lambda: subprocess.run(
            ["docker", "exec", name, "healthcheck"], capture_output=True).returncode == 0)
        self.stop(name)
        # Start without a mount: the image has no pre-initialized database directory.
        missing = self.start("missing", project=False)
        self.healthy(missing)
        check("Initializing MySQL data directory" in self.docker("logs", missing),
              "missing MySQL directory is recreated")
        self.stop(missing)
        # A nonempty, invalid directory must be left intact.
        invalid = self.volume("invalid")
        self.docker("run", "--rm", "--platform", self.platform, "--entrypoint", "/bin/sh",
                    "--mount", f"type=volume,src={invalid},dst=/data", self.image,
                    "-c", "echo preserve-me > /data/sentinel")
        rejected = self.start("invalid", invalid, project=False)
        logs = self.rejected(rejected, "invalid nonempty MySQL directory fails startup")
        check("refusing to overwrite" in logs, "invalid storage has useful diagnostics")
        check(self.docker("run", "--rm", "--platform", self.platform, "--entrypoint", "/bin/cat",
                          "--mount", f"type=volume,src={invalid},dst=/data", self.image, "/data/sentinel")
              == "preserve-me", "invalid storage contents are preserved")
        # The host-directory workflow must work as well as a named volume. Incidental
        # files from the host or filesystem do not make a new directory nonempty.
        bind_data = self.temp / "mysql"
        (bind_data / "lost+found").mkdir(parents=True)
        (bind_data / ".DS_Store").write_text("finder")
        # A reserved database name is rejected before anything is written.
        reserved = self.start("reserved", bind_data, project=False, extra_env={"MYSQL_DATABASE": "sys"})
        logs = self.rejected(reserved, "reserved MySQL database name fails startup")
        check("reserved name" in logs, "reserved database name has useful diagnostics")
        check(sorted(entry.name for entry in bind_data.iterdir()) == [".DS_Store", "lost+found"],
              "rejected settings leave the MySQL directory untouched")
        # A failed initialization must not leave the directory unusable.
        broken_init = self.temp / "broken-init.php"
        broken_init.write_text("<?php fwrite(STDERR, 'broken-init'); exit(1);")
        broken = self.start("broken", bind_data, project=False, mounts=[
            f"type=bind,src={broken_init},dst=/opt/laravel-docker/mysql-init.php,readonly"])
        logs = self.rejected(broken, "failed MySQL initialization fails startup")
        check("broken-init" in logs and "removing the incomplete data" in logs,
              "failed initialization has useful diagnostics")
        check(sorted(entry.name for entry in bind_data.iterdir()) == [".DS_Store", "lost+found"],
              "failed initialization removes only the data it created")
        bound = self.start("bind", bind_data, project=False)
        self.healthy(bound)
        check((bind_data / "mysql.ibd").is_file(),
              "bind-mounted MySQL directory is initialized after a failed attempt")
        check((bind_data / ".DS_Store").read_text() == "finder", "incidental files are preserved")
        self.stop(bound)
        # Root-owned MySQL files on Linux need container-side cleanup.
        self.docker("run", "--rm", "--platform", self.platform, "--entrypoint", "/bin/sh",
                    "--mount", f"type=bind,src={bind_data},dst=/data", self.image,
                    "-c", f"find /data -mindepth 1 -delete && chown {self.uid}:{self.gid} /data && chmod 0755 /data")

    def cleanup(self, failed):
        if failed:
            for name in self.containers:
                print(f"\n--- {name} logs ---\n{self.docker('logs', '--tail', '150', name, check=False)}")
            print(f"Failed fixture retained at {self.project}")
        for name in self.containers:
            self.docker("rm", "-f", name, check=False)
        for volume in self.volumes:
            self.docker("volume", "rm", volume, check=False)
        if not failed:
            shutil.rmtree(self.temp)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="laravel-docker:local")
    parser.add_argument("--platform", default="linux/arm64" if os.uname().machine in ("arm64", "aarch64") else "linux/amd64")
    args = parser.parse_args()
    suite = Suite(args.image, args.platform)
    failed = True
    try:
        suite.run()
        failed = False
        print(f"\nAll end-to-end checks passed: {args.platform}", flush=True)
    finally:
        suite.cleanup(failed)
