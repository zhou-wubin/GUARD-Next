FROM python:3.12-slim

# 国内服务器构建慢或失败时，在 deploy/.env 里把 PIP_INDEX_URL 换成国内镜像
ARG PIP_INDEX_URL=https://pypi.org/simple
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_INDEX_URL=${PIP_INDEX_URL}
WORKDIR /app

COPY pyproject.toml README.md ./
COPY qianshao ./qianshao
COPY web ./web
# 用可编辑安装：程序按代码所在目录找 web/ 和 data/，装进 site-packages 会找不到前端页面
RUN pip install -e ".[postgres]"

RUN useradd --create-home --uid 1000 qianshao && mkdir -p /app/data && chown qianshao /app/data
USER qianshao
# 数据库（SQLite）和报表都在这里，由 docker-compose 挂成数据卷，重建镜像不丢数据
VOLUME /app/data

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"
CMD ["qianshao", "serve", "--host", "0.0.0.0", "--port", "8000"]
