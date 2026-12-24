#!/bin/sh
set -eu

# 管理口令只用于空卷初始化。保存在数据库进程专用目录，业务容器不挂载该卷。
if [ ! -s "$PGDATA/PG_VERSION" ]; then
    umask 077
    openssl rand -hex 32 > /run/sf-admin/password
    chown postgres:postgres /run/sf-admin/password
    export POSTGRES_PASSWORD_FILE=/run/sf-admin/password
elif [ ! -s /run/sf-admin/password ]; then
    echo 'Missing bootstrap credential or legacy database. Check the volume before upgrading.' >&2
    exit 1
fi
exec docker-entrypoint.sh "$@"
