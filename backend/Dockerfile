FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# ---------------------------------------------------------
# System dependencies
# ---------------------------------------------------------

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg \
        git \
        build-essential \
        libxml2-dev \
        libxslt1-dev \
        libffi-dev \
        libssl-dev \
        zlib1g-dev \
        curl \
        bash \
    && rm -rf /var/lib/apt/lists/*

# ---------------------------------------------------------
# Existing FastAPI backend environment
# ---------------------------------------------------------

COPY requirements.txt /app/requirements.txt

RUN python -m venv /opt/backend-venv \
    && /opt/backend-venv/bin/pip install --no-cache-dir --upgrade pip \
    && /opt/backend-venv/bin/pip install --no-cache-dir -r requirements.txt

# ---------------------------------------------------------
# Independent SearXNG environment
# ---------------------------------------------------------

ARG SEARXNG_REF=master

RUN python -m venv /opt/searxng-venv \
    && /opt/searxng-venv/bin/pip install --no-cache-dir --upgrade \
        pip setuptools wheel \
    && /opt/searxng-venv/bin/pip install --no-cache-dir \
        pyyaml \
        msgspec \
        typing-extensions \
        pybind11 \
    && git clone --depth 1 \
        --branch "${SEARXNG_REF}" \
        https://github.com/searxng/searxng.git \
        /opt/searxng-source \
    && cd /opt/searxng-source \
    && /opt/searxng-venv/bin/pip install \
        --no-cache-dir \
        --use-pep517 \
        --no-build-isolation \
        -e . \
    && /opt/searxng-venv/bin/pip install \
        --no-cache-dir \
        granian==2.8.9

# ---------------------------------------------------------
# SearXNG configuration
# ---------------------------------------------------------

RUN mkdir -p /etc/searxng \
    && mkdir -p /var/cache/searxng

COPY search/searxng/settings.yml /etc/searxng/settings.yml

ENV SEARXNG_SETTINGS_PATH=/etc/searxng/settings.yml

ENV SEARXNG_HOST=127.0.0.1
ENV SEARXNG_PORT=8080
ENV SEARXNG_URL=http://127.0.0.1:8080

ENV GRANIAN_INTERFACE=wsgi
ENV GRANIAN_HOST=127.0.0.1
ENV GRANIAN_PORT=8080
ENV GRANIAN_BLOCKING_THREADS=4

# ---------------------------------------------------------
# Application
# ---------------------------------------------------------

COPY . /app

ENV PATH="/opt/backend-venv/bin:$PATH"

RUN chmod +x /app/start.sh

EXPOSE 8000

CMD ["/bin/bash", "/app/start.sh"]