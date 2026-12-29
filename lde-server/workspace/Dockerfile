# Build only from a clean checkout (git archive), never from a directory with reports.
ARG BASE=python:3.12-slim-trixie
FROM ${BASE} AS engine
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp LDE_VENV=/usr/local LDE_PY=/usr/local/bin/python LDE_NO_RECENT=1 LDE_NO_MCP=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
WORKDIR /app
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources && \
    apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    git fontconfig fonts-dejavu-core texlive-xetex texlive-lang-cyrillic \
    texlive-latex-extra texlive-science tex-gyre fonts-texgyre-math && \
    rm -rf /var/lib/apt/lists/*
COPY toolchain/requirements.txt /tmp/deps.txt
RUN pip install --no-cache-dir --only-binary=:all: -r /tmp/deps.txt matplotlib
FROM engine AS worker
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends fonts-liberation && rm -rf /var/lib/apt/lists/*
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends fonts-texgyre && rm -rf /var/lib/apt/lists/*
COPY bin/lde ./bin/lde
COPY lde ./lde
COPY skill/lde ./skill/lde
COPY template/example ./template/example
COPY lde-server/workspace/worker.py lde-server/workspace/pages.html ./
USER 10002
CMD ["python","worker.py"]

FROM ${BASE} AS gateway
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
WORKDIR /app
COPY lde-server/workspace/gateway.py ./
USER 10001
CMD ["python","gateway.py"]
