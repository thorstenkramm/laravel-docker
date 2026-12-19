# Contributing to Laravel Docker

This guide covers local image builds, implementation changes, tests, and
publishing. For using the published image, see [README.md](README.md).

## Requirements

- Git.
- Docker with Buildx and Docker Compose.
- Python 3 for the end-to-end test runner.
- Internet access to Ubuntu, NodeSource, XtraDeb/Launchpad, the Ubuntu keyserver,
  GitHub, Composer, and npm package sources.
- Native x86-64 and ARM64 runners, or suitable emulation for cross-platform work.

Examples use a macOS/Linux shell.

## Get the source

```sh
git clone https://github.com/thorstenkramm/laravel-docker.git
cd laravel-docker
```

## Repository layout

| Path | Purpose |
| --- | --- |
| `Dockerfile` | Ubuntu base, packages, pinned tools, image defaults, entrypoint, and health check |
| `.dockerignore` | Limits the image context to the Dockerfile and `docker/` |
| `docker/bin/entrypoint` | Application IDs, MySQL initialization, and Supervisor startup |
| `docker/bin/app` | Runs application commands as the mapped `app` user |
| `docker/bin/laravel-process` | Readiness checks and optional queue/scheduler startup |
| `docker/bin/healthcheck` | Checks required services and enabled Laravel processes |
| `docker/mysql-init.php` | Creates the initial database and user and sets the root password |
| `docker/supervisord.conf` | Process management, logging, restarts, and shutdown |
| `docker/Caddyfile` | HTTP serving and PHP-FPM routing |
| `docker/php-fpm.conf`, `docker/php-development.ini` | PHP process and development settings |
| `docker/mysql.cnf`, `docker/redis.conf` | Database and cache service settings |
| `compose.yaml`, `.env.example` | Repository-local development configuration |
| `tests/e2e.py` | Black-box tests against a built image |
| `tests/fixtures/` | Laravel routes, job, schedule, and migration used by the tests |
| `.github/workflows/image.yaml` | Native architecture tests and multi-platform publishing |

The README's standalone Compose example consumes the published image and uses
two host-directory mounts. The repository's `compose.yaml` also has a `build`
section and defaults to a Docker-managed MySQL volume.

## Build locally

Build and load an image for your host architecture:

```sh
docker buildx build --load -t laravel-docker:local .
```

The image uses Ubuntu 26.04's packaged PHP, MySQL, Caddy, Redis, and Composer.
Node.js 26 comes from `https://deb.nodesource.com/node_26.x`, with npm bundled in
the NodeSource `nodejs` package. Ubuntu's Node.js and separate npm package are
not installed. Package versions follow their repositories at build time, with
Node.js constrained to major version 26.

Chromium comes from the signed XtraDeb PPA for Ubuntu 26.04, because Ubuntu's
`chromium-browser` package redirects to Snap. The image verifies the PPA signing
key fingerprint and limits its APT preference to `chromium`, `chromium-common`,
and `chromium-sandbox`. Other dependencies and fonts come from Ubuntu.

To refresh the base image and reinstall packages rather than reuse cached layers:

```sh
docker buildx build --pull --no-cache --load -t laravel-docker:local .
```

Check installed versions without starting the services:

```sh
docker run --rm laravel-docker:local app php --version
docker run --rm laravel-docker:local app composer --version
docker run --rm laravel-docker:local app node --version
docker run --rm laravel-docker:local app jscpd --version
docker run --rm laravel-docker:local app chromium --version
```

## Run a local build with your application

Create the repository environment file if it is missing:

```sh
test -f .env || cp .env.example .env
id -u
id -g
```

Set `APP_PATH` to an existing Laravel project and `APP_UID`/`APP_GID` to your host
user's numeric IDs. Refer to the README for Laravel's own `.env` settings.

Create `compose.local.yaml` in the repository to give local builds their own tag:

```yaml
services:
  app:
    image: laravel-docker:local
```

Build and start with both files:

```sh
docker compose -f compose.yaml -f compose.local.yaml up -d --build --wait
docker compose -f compose.yaml -f compose.local.yaml exec app app composer install
docker compose -f compose.yaml -f compose.local.yaml logs -f
```

Use the same `-f` arguments for subsequent commands:

```sh
docker compose -f compose.yaml -f compose.local.yaml exec app app bash
docker compose -f compose.yaml -f compose.local.yaml down
```

The default repository setup preserves MySQL in its named volume.

### Test a host-directory MySQL mount

Create an empty local directory:

```sh
mkdir -p data/mysql
```

Use this expanded `compose.local.yaml`:

```yaml
services:
  app:
    image: laravel-docker:local
    volumes:
      - type: bind
        source: ./data/mysql
        target: /var/lib/mysql
        bind:
          create_host_path: false
```

Compose merges volumes by container target, replacing the default MySQL mount
while retaining the application mount. Relative paths resolve from the base
`compose.yaml`. Switching mounts does not copy data from the old volume.

## Make implementation changes

### Packages and bundled tools

- Add or change Ubuntu packages in the Dockerfile's installation step. Check
  availability and behavior on both architectures.
- Keep Node.js on the signed NodeSource 26.x repository, with its scoped keyring
  and APT origin preference. Do not add Ubuntu's `nodejs` or `npm` to the Ubuntu
  package installation step. The build verifies the Node.js major version and
  NodeSource package version.
- Update `JSCPD_VERSION` when upgrading Jscpd, and verify compatibility with
  Node.js 26 and actual duplicate detection.
- Update `INBUCKET_VERSION` **and both architecture-specific SHA-256 checksums**
  when upgrading Inbucket. Confirm the archive layout still matches extraction
  with `--strip-components=1` and contains the web UI files.
- The default PHP-FPM binary is discovered from the installed PHP version;
  preserve this behavior rather than hard-coding a PHP minor version.
- Keep Chromium available as `/usr/bin/chromium` on both architectures. Do not
  replace it with Ubuntu's Snap transition package or an AMD64-only browser.
  Keep the XtraDeb key fingerprint, scoped keyring, and package allowlist in sync
  with any repository changes.
- Keep `PUPPETEER_EXECUTABLE_PATH` and `PUPPETEER_SKIP_DOWNLOAD` aligned with the
  system browser. PHP-FPM needs `HOME=/home/app` so browser subprocesses can
  write configuration/cache files as the application user.

### Service configuration

Edit the relevant files under `docker/`. Keep these connections consistent:

- Caddy serves `/var/www/html/public` over port `8080`.
- PHP-FPM listens internally on `127.0.0.1:9001`.
- Inbucket uses SMTP `2525` and HTTP `9000`.
- MySQL uses `/var/lib/mysql`, port `3306`, and its runtime Unix socket.
- Redis uses port `6379` without persistent storage.

When adding or changing a service, update Supervisor, the health check, exposed
ports, Compose examples, documentation, and end-to-end coverage as appropriate.
Configuration files are copied into the image; rebuild and recreate the
container to exercise edits:

```sh
docker compose -f compose.yaml -f compose.local.yaml up -d --build --wait
```

### Startup and data handling

Preserve the following behavior:

- Match the application user to the configured UID/GID without recursively
  changing ownership of the project mount.
- Initialize MySQL only when storage is empty or missing.
- Preserve existing databases and credentials on later starts.
- Reject unrecognized nonempty storage and interrupted initialization instead of
  silently deleting or reinitializing data. Dot-files and `lost+found` do not
  count as data.
- After a failed initialization, remove only what that run created.
- Let enabled queue and scheduler processes wait for the project and its
  dependencies instead of exiting.
- Keep dependency installation, migrations, frontend asset preparation, and
  Laravel cache generation manual.
- Keep queue workers and the scheduler disabled unless explicitly enabled.
- Provide service logs, health failures, and graceful shutdown.

Use `tests/fixtures/` for test-only application behavior, not the distributable
image. Do not include an application's dependencies or database files in the
image context.

## Validate changes

### Basic checks

```sh
docker compose config --quiet
for file in docker/bin/*; do bash -n "$file"; done
python3 -m py_compile tests/e2e.py
git diff --check
```

After building the image, validate its PHP and server configuration:

```sh
docker run --rm laravel-docker:local php -l /opt/laravel-docker/mysql-init.php
docker run --rm laravel-docker:local caddy validate \
  --config /opt/laravel-docker/Caddyfile --adapter caddyfile
docker run --rm laravel-docker:local php-fpm --test \
  --fpm-config /opt/laravel-docker/php-fpm.conf
```

### End-to-end tests

Run the suite against the local image:

```sh
python3 tests/e2e.py --image laravel-docker:local
```

The suite creates a real Laravel 13 application with Composer and runs the image
as a complete development environment. Network access is required.

It checks:

- Required extensions and development tools.
- Node.js 26, NodeSource package provenance, bundled npm, and absence of Ubuntu's
  separate Node.js/npm packages.
- A real PDF response generated by Laravel/PHP-FPM through Browsershot,
  Puppeteer, and system Chromium, including PDF structure and host file
  ownership. Puppeteer must not download a second browser.
- HTTP routing, PHP-FPM, static files, and live source-code edits.
- Manual dependency/asset commands and migrations.
- MySQL initialization, configured credentials, and persistence across container
  recreation.
- Missing, empty, bind-mounted, and invalid MySQL storage.
- Redis caching, disposable data, and real queued jobs.
- Laravel SMTP delivery to Inbucket and access through published ports.
- Optional workers and scheduled tasks, both disabled and enabled.
- Application file ownership.
- Actual PHP duplicate detection with Jscpd.
- Health-check failures and recovery, plus graceful shutdown.

Tests create uniquely named containers and volumes, use loopback-bound ephemeral
ports, and place temporary Laravel projects under `tmp/`. Containers and test
volumes are removed afterward. Failed application fixtures are retained for
diagnosis, and container logs are included in failure output.

To save a test log while retaining the test's exit status, use Bash:

```sh
mkdir -p tmp
set -o pipefail
python3 tests/e2e.py --image laravel-docker:local 2>&1 | tee tmp/e2e.log
```

## Validate both architectures

Build and test each target separately:

```sh
docker buildx build --platform linux/arm64 --load -t laravel-docker:test-arm64 .
python3 tests/e2e.py --image laravel-docker:test-arm64 --platform linux/arm64

docker buildx build --platform linux/amd64 --load -t laravel-docker:test-amd64 .
python3 tests/e2e.py --image laravel-docker:test-amd64 --platform linux/amd64
```

Prefer native runners. A successful cross-platform build alone does not prove
the services work at runtime.

Chromium's launcher checks `/proc/cpuinfo`, which can report the host's ARM
features during an emulated AMD64 build. The Dockerfile checks the installed
executables; browser execution and PDF generation are verified by the native
end-to-end jobs. A local `chromium --version` under that emulation may report
missing SSE3 even though the AMD64 package is installed correctly.

### Local emulation limitation

In local validation on December 19, 2026, the ARM64 suite passed all 44 checks.
The AMD64 image built on an ARM Mac, but QEMU crashed Ubuntu's Caddy with
`taggedPointerPack` and Redis with a segmentation fault during startup.
These match upstream [Go runtime](https://github.com/golang/go/issues/69255) and
[jemalloc](https://github.com/jemalloc/jemalloc/issues/3040) emulation issues.
That local run did not validate native AMD64 behavior.

Use the native CI jobs for architecture verification rather than disabling
services or weakening assertions to accommodate an emulator failure.

## CI and publishing

`.github/workflows/image.yaml` runs the following:

1. Build on native `ubuntu-24.04` (AMD64) and `ubuntu-24.04-arm` (ARM64) runners.
2. Validate configuration and run the complete end-to-end suite on each.
3. Upload each architecture's test log.
4. On eligible pushes, publish a multi-platform image after both test jobs pass.
5. Verify the published manifests contain `linux/amd64` and `linux/arm64`.

Triggers and tags:

| Event | Behavior |
| --- | --- |
| Pull request | Build and test; no publication |
| Manual workflow dispatch | Build and test; no publication |
| Push to `main` | Build, test, and publish `latest` |
| Push a tag matching `v*` | Build, test, and publish the matching image tag |

The destination is `ghcr.io/thorstenkramm/laravel-docker`. Publishing uses the
workflow's `GITHUB_TOKEN` with `packages: write`. GHCR package visibility is
managed in GitHub.

For a release, push the intended version tag, such as `v1.0.0`, after reviewing
the changes. Confirm both test jobs and manifest verification succeed.

## Submit a change

Keep changes consistent with the existing scripts and configuration. Include a
short explanation of the behavior being changed and the checks you ran.
Add or adjust end-to-end coverage for meaningful runtime changes.

Update `README.md` for user-facing settings or behavior, and this guide for build,
test, or maintenance changes. Keep local `.env` files, application source,
database directories, and test artifacts out of commits.
