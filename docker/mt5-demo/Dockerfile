# Experimental MT5/Wine demo monitor. The XM installer is supplied separately
# at runtime; it and all credentials are excluded from the build context.
FROM python:3.14.10-slim-trixie

ENV DEBIAN_FRONTEND=noninteractive \
    WINEDEBUG=-all \
    WINEARCH=win64 \
    WINEDLLOVERRIDES="mscoree,mshtml=;winemenubuilder.exe=d" \
    PYTHONDONTWRITEBYTECODE=1

# Debian trixie's Wine 10 lacks ucrtbase.crealf (needed by recent NumPy) and
# does not support direct syscalls used by some current MT5 terminal builds.
# Pin WineHQ devel; it is experimental and requires host-side validation.
ARG WINE_VERSION=11.19~trixie-1
RUN dpkg --add-architecture i386 \
    && apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && mkdir -p /etc/apt/keyrings \
    && curl --fail --silent --show-error --location \
       https://dl.winehq.org/wine-builds/winehq.key -o /etc/apt/keyrings/winehq.asc \
    && echo 'd965d646defe94b3dfba6d5b4406900ac6c81065428bf9d9303ad7a72ee8d1b8  /etc/apt/keyrings/winehq.asc' | sha256sum -c - \
    && printf '%s\n' \
       'Types: deb' \
       'URIs: https://dl.winehq.org/wine-builds/debian' \
       'Suites: trixie' \
       'Components: main' \
       'Architectures: amd64 i386' \
       'Signed-By: /etc/apt/keyrings/winehq.asc' \
       > /etc/apt/sources.list.d/winehq.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
       "winehq-devel=$WINE_VERSION" "wine-devel=$WINE_VERSION" \
       "wine-devel-amd64=$WINE_VERSION" "wine-devel-i386=$WINE_VERSION" \
       procps util-linux xvfb xauth \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 atos \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin atos \
    && mkdir -p /tmp/.X11-unix && chmod 1777 /tmp/.X11-unix

# Pin and verify the official embeddable Windows Python archive. The MetaTrader5
# package is Windows-only; Linux Python cannot talk to the Wine terminal.
RUN curl --fail --silent --show-error --location \
       https://www.python.org/ftp/python/3.14.10/python-3.14.10-embed-amd64.zip \
       --output /tmp/python-win.zip \
    && echo '90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159  /tmp/python-win.zip' | sha256sum -c - \
    && mkdir -p /opt/winpython/Lib/site-packages \
    && python -m zipfile -e /tmp/python-win.zip /opt/winpython \
    && printf '\nLib/site-packages\n' >> /opt/winpython/python314._pth \
    && rm /tmp/python-win.zip

COPY docker/mt5-demo/requirements-win.txt /tmp/requirements-win.txt
RUN python -m pip download --disable-pip-version-check --no-cache-dir --require-hashes --no-deps \
       --only-binary=:all: --platform win_amd64 --implementation cp --python-version 3.14 --abi cp314 \
       -r /tmp/requirements-win.txt --dest /tmp/wheels \
    && for wheel in /tmp/wheels/*.whl; do \
         python -m zipfile -e "$wheel" /opt/winpython/Lib/site-packages; \
       done \
    && rm -rf /tmp/wheels /tmp/requirements-win.txt

COPY backend/atos/mt5_demo_gateway.py /opt/atos/mt5_demo_gateway.py
COPY docker/mt5-demo/entrypoint.sh /opt/atos/entrypoint.sh
COPY docker/mt5-demo/run.sh /opt/atos/run.sh
RUN chmod 0555 /opt/atos/entrypoint.sh /opt/atos/run.sh

EXPOSE 8766
ENTRYPOINT ["/opt/atos/entrypoint.sh"]
