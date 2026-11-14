#!/bin/sh
set -eu
cd "$(dirname "$0")"

if [ -x .venv/bin/python ]; then
    python=.venv/bin/python
else
    python=../.venv/bin/python
fi

umask 077
database="$PWD/data/guard-next-local.db"
if [ ! -f "$database" ]; then
    printf '%s\n' '请先准备 GUARD 的本机数据库。' >&2
    exit 1
fi
export QS_DATABASE_URL="sqlite:///$database"
exec "$python" -m qianshao.cli worker --kind newsdata "$@"
