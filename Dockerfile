# syntax=docker/dockerfile:1
FROM ubuntu:26.04

ARG TARGETARCH
ARG INBUCKET_VERSION=3.2.0
ARG JSCPD_VERSION=5.4.4

LABEL org.opencontainers.image.source="https://github.com/thorstenkramm/laravel-docker" \
      org.opencontainers.image.description="Single-container Laravel local development environment"

# Prevent package post-install scripts from starting services during the build.
RUN printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d \
    && chmod +x /usr/sbin/policy-rc.d \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       ca-certificates curl gnupg unzip git tini supervisor caddy \
       php-cli php-fpm php-mysql php-redis php-mbstring php-xml php-curl \
       php-zip php-bcmath php-intl php-gd php-sqlite3 composer libfcgi-bin \
       mysql-server redis-server \
    && rm -rf /var/lib/apt/lists/* /var/lib/mysql /var/log/mysql/* \
    && ln -s "/usr/sbin/php-fpm$(php -r 'echo PHP_MAJOR_VERSION.".".PHP_MINOR_VERSION;')" /usr/local/sbin/php-fpm \
    && if id ubuntu >/dev/null 2>&1; then userdel -r ubuntu; fi \
    && groupadd --gid 1000 app \
    && useradd --uid 1000 --gid app --create-home --shell /bin/bash app \
    && mkdir -p /var/www/html /opt/inbucket \
    && chown app:app /var/www/html

# NodeSource's Node.js 26 package includes npm; do not install Ubuntu's nodejs/npm.
RUN set -eux; \
    mkdir -p /etc/apt/keyrings; \
    curl -fsSL --retry 3 https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key -o /tmp/nodesource.asc; \
    gpg --dearmor -o /etc/apt/keyrings/nodesource.gpg /tmp/nodesource.asc; \
    chmod 0644 /etc/apt/keyrings/nodesource.gpg; \
    rm /tmp/nodesource.asc; \
    printf 'Types: deb\nURIs: https://deb.nodesource.com/node_26.x\nSuites: nodistro\nComponents: main\nArchitectures: %s\nSigned-By: /etc/apt/keyrings/nodesource.gpg\n' \
        "$(dpkg --print-architecture)" > /etc/apt/sources.list.d/nodesource.sources; \
    printf 'Package: nodejs\nPin: origin deb.nodesource.com\nPin-Priority: 600\n' > /etc/apt/preferences.d/nodejs; \
    apt-get update; \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends nodejs; \
    node -e 'if (process.versions.node.split(".")[0] !== "26") process.exit(1)'; \
    case "$(dpkg-query -W -f='${Version}' nodejs)" in \
      *nodesource*) ;; \
      *) echo "Node.js must come from NodeSource" >&2; exit 1 ;; \
    esac; \
    npm --version; \
    rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    case "$TARGETARCH" in \
      amd64) checksum=0d7d76ed7e66b0700c38aeef7ad1f086e4a159ce554abd92c95052d0838e0e24 ;; \
      arm64) checksum=0d9070eaee5b3f4182d10b9bac7feefbac7762e04cec2484e5679e5ebabd7e68 ;; \
      *) echo "Unsupported architecture: $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    curl -fsSL --retry 3 "https://github.com/inbucket/inbucket/releases/download/v${INBUCKET_VERSION}/inbucket_${INBUCKET_VERSION}_linux_${TARGETARCH}.tar.gz" -o /tmp/inbucket.tar.gz; \
    echo "$checksum  /tmp/inbucket.tar.gz" | sha256sum -c -; \
    tar -xzf /tmp/inbucket.tar.gz --strip-components=1 -C /opt/inbucket; \
    rm /tmp/inbucket.tar.gz; \
    npm install --global "jscpd@${JSCPD_VERSION}"; \
    npm cache clean --force; \
    jscpd --version

# Ubuntu's chromium-browser requires Snap. Use native Chromium packages for both
# architectures, allowing only Chromium packages from the XtraDeb PPA.
RUN set -eux; \
    curl -fsSL --retry 3 'https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x5301FA4FD93244FBC6F6149982BB6851C64F6880' -o /tmp/xtradeb.asc; \
    test "$(gpg --show-keys --with-colons /tmp/xtradeb.asc | awk -F: '$1 == "fpr" { print $10; exit }')" = '5301FA4FD93244FBC6F6149982BB6851C64F6880'; \
    gpg --dearmor -o /etc/apt/keyrings/xtradeb.gpg /tmp/xtradeb.asc; \
    chmod 0644 /etc/apt/keyrings/xtradeb.gpg; \
    rm /tmp/xtradeb.asc; \
    printf 'Types: deb\nURIs: https://ppa.launchpadcontent.net/xtradeb/apps/ubuntu\nSuites: resolute\nComponents: main\nArchitectures: %s\nSigned-By: /etc/apt/keyrings/xtradeb.gpg\n' \
        "$(dpkg --print-architecture)" > /etc/apt/sources.list.d/xtradeb.sources; \
    printf 'Package: chromium chromium-common chromium-sandbox\nPin: release o=LP-PPA-xtradeb-apps\nPin-Priority: 600\n\nPackage: *\nPin: release o=LP-PPA-xtradeb-apps\nPin-Priority: -1\n' \
        > /etc/apt/preferences.d/xtradeb; \
    apt-get update; \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        chromium chromium-sandbox fonts-liberation fonts-noto-core fonts-noto-color-emoji; \
    test -x /usr/bin/chromium; \
    test -x /usr/lib/chromium/chromium; \
    rm -rf /var/lib/apt/lists/*

COPY docker/ /opt/laravel-docker/
RUN chmod +x /opt/laravel-docker/bin/* \
    && ln -s /opt/laravel-docker/bin/app /usr/local/bin/app \
    && ln -s /opt/laravel-docker/bin/healthcheck /usr/local/bin/healthcheck \
    && cp /opt/laravel-docker/php-development.ini /etc/php/$(php -r 'echo PHP_MAJOR_VERSION.".".PHP_MINOR_VERSION;')/mods-available/laravel-development.ini \
    && phpenmod laravel-development

ENV APP_UID=1000 APP_GID=1000 \
    PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium PUPPETEER_SKIP_DOWNLOAD=true \
    MYSQL_DATABASE=laravel MYSQL_USER=laravel MYSQL_PASSWORD=laravel MYSQL_ROOT_PASSWORD=root \
    QUEUE_ENABLED=false SCHEDULER_ENABLED=false \
    INBUCKET_SMTP_ADDR=0.0.0.0:2525 INBUCKET_WEB_ADDR=0.0.0.0:9000 \
    INBUCKET_POP3_ADDR=127.0.0.1:1100 \
    INBUCKET_WEB_UIDIR=/opt/inbucket/ui/dist \
    INBUCKET_WEB_GREETINGFILE=/opt/inbucket/ui/greeting.html \
    INBUCKET_STORAGE_TYPE=memory

WORKDIR /var/www/html
EXPOSE 8080 3306 6379 2525 9000
HEALTHCHECK --interval=10s --timeout=5s --start-period=120s --retries=3 CMD ["healthcheck"]
ENTRYPOINT ["/usr/bin/tini", "--", "/opt/laravel-docker/bin/entrypoint"]
CMD ["serve"]
