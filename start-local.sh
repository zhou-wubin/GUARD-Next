#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -x .venv/bin/python ]; then
    python=.venv/bin/python
elif [ -x ../.venv/bin/python ]; then
    python=../.venv/bin/python
else
    if ! command -v uv >/dev/null 2>&1; then
        printf '%s\n' '请先准备 uv，再运行此脚本。' >&2
        exit 1
    fi
    uv sync --locked
    python=.venv/bin/python
fi

umask 077
mkdir -p data
export QS_WEB_DIR="$PWD/web" QS_COOKIE_SECURE=false QS_WEBHOOK_URL=
port="${GUARD_NEXT_PORT:-8765}"
case "${1:-}" in
    --demo) database=guard-next-demo.db ;;
    ""|--local)
        database=guard-next-local.db
        if [ ! -f "data/$database" ]; then
            if [ "${1:-}" = "--local" ]; then
                printf '%s\n' '请先导入旧版数据库。' >&2
                exit 1
            fi
            database=guard-next-demo.db
        fi ;;
    *) printf '%s\n' '用法：./start-local.sh [--local | --demo]' >&2; exit 1 ;;
esac
export QS_DATABASE_URL="sqlite:///$PWD/data/$database"
if [ "$database" = "guard-next-demo.db" ]; then
    export QS_LLM_ENABLED=false
    "$python" -m qianshao.cli next-demo --login-file "$PWD/data/demo-login.txt"
fi
printf '打开 http://127.0.0.1:%s/ （仅本机）\n' "$port"
exec "$python" -m qianshao.cli serve --host 127.0.0.1 --port "$port"
