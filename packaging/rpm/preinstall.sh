#!/bin/sh
getent group snmpeye >/dev/null || groupadd --system snmpeye
getent passwd snmpeye >/dev/null || useradd --system --gid snmpeye --home-dir /var/lib/snmpeye --no-create-home --shell /sbin/nologin snmpeye
exit 0
