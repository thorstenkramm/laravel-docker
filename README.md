# Laravel Docker

A single container for **local Laravel development**, available from GitHub
Container Registry:

```text
ghcr.io/thorstenkramm/laravel-docker:latest
```

The image supports **x86-64 and ARM64** and includes:

- Ubuntu 26.04 with its packaged PHP, PHP-FPM, and MySQL.
- Caddy for HTTP serving and Redis for caching and queues.
- Inbucket for capturing development email.
- Composer, Node.js 26 from [NodeSource](https://deb.nodesource.com/), its bundled
  npm, and Jscpd.
- Chromium and Liberation/Noto fonts for generating PDFs with headless Chrome.
- PHP extensions for MySQL, Redis, mbstring, XML, cURL, ZIP, BCMath, Intl, GD,
  SQLite, PCNTL, and OPcache.

Mount your Laravel project and a local MySQL data directory to keep code and
database files on your computer.

## Contents

- [Requirements](#requirements)
- [Quick start with Docker Compose](#quick-start-with-docker-compose)
- [Configure Laravel](#configure-laravel)
- [Source code and file permissions](#source-code-and-file-permissions)
- [MySQL data and persistence](#mysql-data-and-persistence)
- [Services and ports](#services-and-ports)
- [Environment variables](#environment-variables)
- [Daily use](#daily-use)
- [Generate PDFs from Laravel](#generate-pdfs-from-laravel)
- [Run with Docker directly](#run-with-docker-directly)
- [Troubleshooting](#troubleshooting)

## Requirements

- Docker with Docker Compose, or Docker Desktop.
- An existing Laravel project compatible with Ubuntu 26.04's PHP version.
- Internet access to download the image and application dependencies.

Examples use a macOS/Linux shell. On Windows, use WSL2 and Linux paths.
PHP, Composer, Node.js, and MySQL do not need to be installed on your host.

## Quick start with Docker Compose

Create a separate directory for your local environment. You do not need to clone
this image's source repository.

### 1. Prepare the directories

This example uses the following layout:

```text
projects/
├── my-laravel-app/       # Existing Laravel project
│   ├── artisan
│   ├── composer.json
│   ├── .env             # Laravel settings
│   └── public/
└── laravel-local/        # Container settings and database storage
    ├── compose.yaml
    ├── .env             # Compose settings
    └── mysql-data/
```

From your `projects` directory:

```sh
mkdir -p laravel-local/mysql-data
cd laravel-local
id -u
id -g
```

### 2. Create the Compose environment file

Create `.env` inside `laravel-local`:

```dotenv
APP_PATH=../my-laravel-app
MYSQL_DATA_PATH=./mysql-data
APP_UID=1000
APP_GID=1000

MYSQL_DATABASE=laravel
MYSQL_USER=laravel
MYSQL_PASSWORD=laravel
MYSQL_ROOT_PASSWORD=root

QUEUE_ENABLED=false
SCHEDULER_ENABLED=false

HTTP_PORT=8080
MYSQL_PORT=3306
REDIS_PORT=6379
SMTP_PORT=2525
INBUCKET_PORT=9000
```

Replace `APP_UID` and `APP_GID` with the numbers printed by `id -u` and `id -g`.
Both must be greater than zero. Write the numbers directly into `.env`; shell
expressions such as `$(id -u)` are not evaluated there.

`APP_PATH` must point to the existing Laravel project root. Both paths can be
absolute, for example `/home/alice/projects/my-laravel-app` and
`/home/alice/databases/my-app`. Quote values containing spaces:

```dotenv
APP_PATH="/home/alice/My Projects/my-laravel-app"
```

### 3. Create `compose.yaml`

Save this complete configuration next to the Compose `.env` file:

```yaml
services:
  app:
    image: ghcr.io/thorstenkramm/laravel-docker:latest
    environment:
      APP_UID: ${APP_UID:-1000}
      APP_GID: ${APP_GID:-1000}
      MYSQL_DATABASE: ${MYSQL_DATABASE:-laravel}
      MYSQL_USER: ${MYSQL_USER:-laravel}
      MYSQL_PASSWORD: ${MYSQL_PASSWORD:-laravel}
      MYSQL_ROOT_PASSWORD: ${MYSQL_ROOT_PASSWORD:-root}
      QUEUE_ENABLED: ${QUEUE_ENABLED:-false}
      SCHEDULER_ENABLED: ${SCHEDULER_ENABLED:-false}
    volumes:
      - type: bind
        source: ${APP_PATH:-../my-laravel-app}
        target: /var/www/html
        bind:
          create_host_path: false
      - type: bind
        source: ${MYSQL_DATA_PATH:-./mysql-data}
        target: /var/lib/mysql
        bind:
          create_host_path: false
    ports:
      - "127.0.0.1:${HTTP_PORT:-8080}:8080"
      - "127.0.0.1:${MYSQL_PORT:-3306}:3306"
      - "127.0.0.1:${REDIS_PORT:-6379}:6379"
      - "127.0.0.1:${SMTP_PORT:-2525}:2525"
      - "127.0.0.1:${INBUCKET_PORT:-9000}:9000"
    stop_grace_period: 2m
```

The mounts connect:

| Your computer | Inside the container |
| --- | --- |
| Laravel project directory | `/var/www/html` |
| Local MySQL data directory | `/var/lib/mysql` |

Relative paths are resolved from the directory containing `compose.yaml`.
Both host directories must exist. Keep the MySQL data directory and local
environment files out of version control.

### 4. Download and start

Run these commands from `laravel-local`:

```sh
docker compose pull
docker compose up -d --wait
docker compose ps
```

On the first start, the container initializes the empty MySQL directory and
creates the configured database and user. Subsequent starts reuse that data.

Confirm the mounts if needed:

```sh
docker inspect "$(docker compose ps -q app)" \
  --format '{{range .Mounts}}{{println .Type .Source "->" .Destination}}{{end}}'
```

Both entries should have type `bind`.

### 5. Install application dependencies

```sh
docker compose exec app app composer install
```

In `docker compose exec app app …`, the first `app` is the Compose service.
The second is a helper that runs your command as the configured application user.

Complete the Laravel setup below, then open:

- **Application:** http://localhost:8080
- **Email inbox:** http://localhost:9000

## Configure Laravel

The two `.env` files have different purposes:

| File | Purpose |
| --- | --- |
| `laravel-local/.env` | Container settings, mount paths, credentials, and host ports |
| `my-laravel-app/.env` | Laravel application settings |

If the application's `.env` is missing:

```sh
docker compose exec app app sh -c 'test -f .env || cp .env.example .env'
```

Set these values in **the Laravel application's `.env`**:

```dotenv
APP_ENV=local
APP_URL=http://localhost:8080

DB_CONNECTION=mysql
DB_HOST=127.0.0.1
DB_PORT=3306
DB_DATABASE=laravel
DB_USERNAME=laravel
DB_PASSWORD=laravel

CACHE_STORE=redis
REDIS_CLIENT=phpredis
REDIS_HOST=127.0.0.1
REDIS_PASSWORD=null
REDIS_PORT=6379
QUEUE_CONNECTION=redis

MAIL_MAILER=smtp
MAIL_SCHEME=smtp
MAIL_HOST=127.0.0.1
MAIL_PORT=2525
MAIL_USERNAME=null
MAIL_PASSWORD=null
MAIL_ENCRYPTION=null
MAIL_FROM_ADDRESS=laravel@example.test
MAIL_FROM_NAME=Laravel
```

Use your configured database name, user, and password if they differ from these
defaults. All services are inside the same container, so Laravel connects to
`127.0.0.1` using the **container** ports.

Retain an existing `APP_KEY`. If it is empty, generate one:

```sh
docker compose exec app app php artisan key:generate
```

Run the application setup commands manually:

```sh
docker compose exec app app php artisan config:clear
docker compose exec app app php artisan migrate
docker compose exec app app npm install
docker compose exec app app npm run build
```

Follow your application's instructions for any additional setup, such as seeding
or `php artisan storage:link`. Container startup does not install dependencies,
run migrations, generate keys, or prepare frontend assets automatically.

## Source code and file permissions

Mount the **whole Laravel project**, containing `artisan` and `composer.json`,
at `/var/www/html`. Caddy serves its `public/` directory.

Your editor works on the host files. PHP edits are visible immediately, and
commands run inside the container write into the same project. This includes
`vendor/`, `node_modules/`, logs, uploaded files, and generated assets.

PHP-FPM workers, Laravel workers, and commands invoked through `app` use
`APP_UID` and `APP_GID`. Match these to your host user:

```sh
docker compose exec app app id
```

The image does not recursively change ownership of the source mount. Ensure the
configured user can write to `storage/` and `bootstrap/cache/`. Correct any
previously root-owned application files on the host.

MySQL data uses a separate `mysql` system user; its ownership is independent of
the application UID/GID.

## MySQL data and persistence

### Initialization

The local MySQL directory should be empty when creating a new database. Dot-files
such as `.DS_Store` and a filesystem's `lost+found` directory are ignored.
The image initializes it and applies `MYSQL_DATABASE`, `MYSQL_USER`,
`MYSQL_PASSWORD`, and `MYSQL_ROOT_PASSWORD` once.

When storage is already initialized, its databases and credentials are preserved.
Editing the `MYSQL_*` settings does **not** reset an existing database or password.
Use the existing credentials, or change them through SQL.

Nonempty unrecognized storage is rejected without deleting files. If
initialization fails, the image removes the incomplete data it created, so you
can correct the settings and start again. If the container is killed during
initialization, a `.initializing` marker remains; inspect the logs before
recovery. Removing that marker alone does not repair an incomplete database.

### Stopping and restarting

```sh
docker compose down
docker compose up -d --wait
```

Your source and `mysql-data` directories remain on the host and are mounted
again. Removing the container does not delete them. Even
`docker compose down --volumes` does not delete bind-mounted host directories.

Redis caches, queued Redis jobs, and captured Inbucket messages are disposable
and disappear when their respective services stop.

### Backups and a fresh database

Use a SQL dump for moving or backing up application data rather than copying
MySQL files while the server is running. Each running MySQL server needs its own
data directory.

To start fresh while retaining the old directory, stop the container and move
the old data aside:

```sh
docker compose down
mv mysql-data "mysql-data.saved-$(date +%Y%m%d-%H%M%S)"
mkdir -p mysql-data
docker compose up -d --wait
docker compose exec app app php artisan migrate
```

Use the actual path from `MYSQL_DATA_PATH` if it differs. The new directory is
initialized with your current `MYSQL_*` settings.

## Services and ports

All example host ports are bound to `127.0.0.1`.

| Service | Default host address | Port used inside the container |
| --- | --- | --- |
| Application HTTP | `http://localhost:8080` | `8080` |
| MySQL | `127.0.0.1:3306` | `3306` |
| Redis | `127.0.0.1:6379` | `6379` |
| Inbucket SMTP | `127.0.0.1:2525` | `2525` |
| Inbucket inbox | `http://localhost:9000` | `9000` |

Inbucket captures outgoing application email; it does not deliver it externally.
HTTP is used without local HTTPS.

If a host port is occupied, set its `*_PORT` variable in the Compose `.env` and
run `docker compose up -d`. For example, `MYSQL_PORT=3307` makes host tools connect
to `127.0.0.1:3307`, while Laravel still uses `127.0.0.1:3306`.
If you change `HTTP_PORT`, update Laravel's `APP_URL` to match.

Host database tools use the application database credentials. For an
administrative MySQL shell inside the container:

```sh
docker compose exec app mysql --socket=/run/mysqld/mysqld.sock -uroot -p
```

Enter the root password set during initial database creation.

## Environment variables

### Container settings

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_UID`, `APP_GID` | `1000`, `1000` | Application user and group IDs |
| `MYSQL_DATABASE` | `laravel` | Initial application database |
| `MYSQL_USER` | `laravel` | Initial application database user |
| `MYSQL_PASSWORD` | `laravel` | Initial application database password |
| `MYSQL_ROOT_PASSWORD` | `root` | Initial local root password |
| `QUEUE_ENABLED` | `false` | Start the Laravel queue worker |
| `SCHEDULER_ENABLED` | `false` | Start the Laravel scheduler |
| `PUPPETEER_EXECUTABLE_PATH` | `/usr/bin/chromium` | Bundled browser for Puppeteer |
| `PUPPETEER_SKIP_DOWNLOAD` | `true` | Use the installed browser instead of downloading Chrome during npm installation |

Boolean values must be `true` or `false`. Database names accept 1–64 letters,
digits, or underscores, except the reserved names `mysql`, `sys`,
`information_schema`, and `performance_schema`. Usernames accept 1–32 of those characters and cannot be
`root`. Initial passwords must be nonempty.

### Settings used by the Compose example

These control the example configuration, not the image itself:

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_PATH` | `../my-laravel-app` | Existing source directory |
| `MYSQL_DATA_PATH` | `./mysql-data` | Existing local MySQL directory |
| `HTTP_PORT` | `8080` | Host application port |
| `MYSQL_PORT` | `3306` | Host database port |
| `REDIS_PORT` | `6379` | Host Redis port |
| `SMTP_PORT` | `2525` | Host mail-capture SMTP port |
| `INBUCKET_PORT` | `9000` | Host inbox port |

After editing container settings, apply them with `docker compose up -d`.

## Daily use

### Commands and shell access

Run commands from the directory containing your `compose.yaml`:

```sh
docker compose exec app app php artisan about
docker compose exec app app composer install
docker compose exec app app npm run build
docker compose exec app app jscpd app
docker compose exec app app bash
```

The working directory is `/var/www/html`. The example serves frontend assets
through Caddy. A separate frontend development server requires its own published
port and a suitable bind address.

### Queue worker and scheduler

Once application dependencies are installed, enable these in the Compose `.env`:

```dotenv
QUEUE_ENABLED=true
SCHEDULER_ENABLED=true
```

Apply the settings:

```sh
docker compose up -d
```

If the project or its Composer dependencies are missing, both processes wait and
start as soon as `artisan` and `vendor/autoload.php` exist.

The queue worker uses Laravel's configured queue connection and processes one
job at a time, with three attempts and a 60-second timeout. Set
`QUEUE_CONNECTION=redis` in Laravel to use the bundled Redis.

After editing queue-job code, restart the long-running worker:

```sh
docker compose exec app app php artisan queue:restart
```

Supervisor starts a replacement worker. The scheduler runs
`php artisan schedule:work` using the schedules defined in your application.

### Logs and health

```sh
docker compose ps
docker compose logs -f
docker compose exec app healthcheck
docker compose exec app supervisorctl -c /opt/laravel-docker/supervisord.conf status
```

Health checks verify the bundled services and any enabled Laravel workers.
A healthy container does not guarantee that your application's routes,
dependencies, or database migrations are ready.

### Use a newer published image

```sh
docker compose pull
docker compose up -d --wait
```

The host directories remain in place. Use a published version tag instead of
`latest` when you want to keep a particular release. Back up important database
data before upgrading.

## Generate PDFs from Laravel

Chromium is installed at **`/usr/bin/chromium`** on both AMD64 and ARM64.
Liberation, Noto Core, and Noto Color Emoji fonts are included.

For example, install Browsershot and Puppeteer in your Laravel project:

```sh
docker compose exec app app composer require spatie/browsershot
docker compose exec app app npm install puppeteer
```

The image sets `PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium` and
`PUPPETEER_SKIP_DOWNLOAD=true`, so Puppeteer uses the bundled browser. These
application dependencies remain part of your mounted project.

Generate a PDF from application-rendered HTML:

```php
use Spatie\Browsershot\Browsershot;

$html = '<!doctype html><meta charset="utf-8"><h1>Invoice</h1><p>Total: 42 €</p>';
$path = storage_path('app/invoice.pdf');

Browsershot::html($html)
    ->setChromePath('/usr/bin/chromium')
    ->noSandbox()
    ->addChromiumArguments(['disable-dev-shm-usage'])
    ->format('A4')
    ->savePdf($path);
```

Use your rendered Blade view as `$html` for application documents. The PDF is
saved in your mounted project's `storage/app` directory with the configured
application user's ownership. PHP-FPM has a writable home directory at
`/home/app` for the browser's configuration and cache.

The example disables Chromium's sandbox for container compatibility; use it for
trusted application HTML. `disable-dev-shm-usage` avoids depending on Docker's
small default shared-memory allocation.

## Run with Docker directly

If you prefer `docker run`, set your existing project path and MySQL directory:

```sh
SOURCE_DIR="/absolute/path/to/my-laravel-app"
MYSQL_DATA_DIR="$PWD/mysql-data"
mkdir -p "$MYSQL_DATA_DIR"

docker pull ghcr.io/thorstenkramm/laravel-docker:latest
docker run -d \
  --name laravel-dev \
  --stop-timeout 120 \
  --mount "type=bind,source=$SOURCE_DIR,target=/var/www/html" \
  --mount "type=bind,source=$MYSQL_DATA_DIR,target=/var/lib/mysql" \
  -e APP_UID="$(id -u)" \
  -e APP_GID="$(id -g)" \
  -e MYSQL_DATABASE=laravel \
  -e MYSQL_USER=laravel \
  -e MYSQL_PASSWORD=laravel \
  -e MYSQL_ROOT_PASSWORD=root \
  -p 127.0.0.1:8080:8080 \
  -p 127.0.0.1:3306:3306 \
  -p 127.0.0.1:6379:6379 \
  -p 127.0.0.1:2525:2525 \
  -p 127.0.0.1:9000:9000 \
  ghcr.io/thorstenkramm/laravel-docker:latest
```

Configure Laravel as described above. Use these commands for the named container:

```sh
docker exec laravel-dev app composer install
docker exec laravel-dev app php artisan migrate
docker exec -it laravel-dev app bash
docker logs -f laravel-dev
docker stop laravel-dev
docker rm laravel-dev
```

Both host directories remain after the container is removed.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Bind source path does not exist | Check `APP_PATH` and `MYSQL_DATA_PATH`; create the database directory before starting. |
| Docker Desktop cannot mount a directory | Ensure both host directories are available through Docker Desktop's file sharing. |
| HTTP 404 or missing `index.php` | Mount the project root and confirm it contains `public/index.php`. |
| Missing `vendor/autoload.php` | Run Composer installation through the `app` helper. |
| Missing application key | Generate a key only if Laravel's `APP_KEY` is empty. |
| Permission denied in `storage` or `bootstrap/cache` | Check application IDs, host ownership, and write permissions. |
| `APP_UID is already used` | Use a non-root UID that is not assigned to a different system account in the image. |
| Database access denied after editing settings | Initialized storage retains its original credentials. |
| Connection refused from Laravel | Use `127.0.0.1` and internal ports; inspect the service logs. |
| Host port already allocated | Set a different host `*_PORT` value and recreate the container. |
| Queue worker or scheduler fails | Confirm Composer dependencies, `artisan`, and Laravel configuration are present. |
| PDF generation cannot find Chrome | Use `/usr/bin/chromium` and install the project's Browsershot/Puppeteer dependencies. |
| Chromium reports no usable sandbox | Use the documented `noSandbox()` configuration for trusted application HTML. |
| PDF output cannot be written | Ensure the destination under `storage/` is writable by the configured application user. |
| Old Laravel settings remain active | Run `php artisan config:clear` through `app` and restart long-lived workers. |
| Invalid or interrupted MySQL initialization | Inspect the logs and preserve needed data before replacing the directory. |

Useful diagnostics:

```sh
docker compose config
docker compose logs --tail=200
docker compose exec app healthcheck
```

For contributing to the image, see [CONTRIBUTE.md](CONTRIBUTE.md).
