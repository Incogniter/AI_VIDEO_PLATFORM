FROM searxng/searxng:latest

USER root

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        python3 \
        python3-venv \
        python3-pip \
        ffmpeg \
        bash \
        curl \
    && rm -rf /var/lib/apt/lists/*

RUN python3 -m venv /opt/backend-venv

ENV PATH="/opt/backend-venv/bin:$PATH"
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /etc/searxng \
    && mkdir -p /var/cache/searxng

COPY search/searxng/settings.yml /etc/searxng/settings.yml

ENV SEARXNG_SETTINGS_PATH=/etc/searxng/settings.yml
ENV SEARXNG_HOST=127.0.0.1
ENV SEARXNG_PORT=8080
ENV SEARXNG_URL=http://127.0.0.1:8080

RUN chmod +x /app/start.sh

EXPOSE 8000

CMD ["/bin/bash", "/app/start.sh"]