FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/home/app \
    PATH=/home/app/.local/bin:/usr/local/bin:/usr/bin:/bin \
    STUDIO_HOST=0.0.0.0 \
    STUDIO_PORT=8765
RUN apt-get update \
    && apt-get install -y --no-install-recommends bash ca-certificates curl \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /home/app/.gemini /app/data \
    && chown -R 1001:1001 /home/app /app/data
WORKDIR /app
COPY studio/requirements.txt /app/studio/requirements.txt
RUN pip install --no-cache-dir -r /app/studio/requirements.txt
USER 1001:1001
# Keep the CLI installation cached when only application files change.
# Disable for offline builds or CPUs not supported by Google's installer.
ARG INSTALL_AGY=true
RUN if [ "$INSTALL_AGY" = "true" ]; then \
      curl -fsSL https://antigravity.google/cli/install.sh -o /tmp/install-agy.sh \
      && bash /tmp/install-agy.sh --dir /home/app/.local/bin \
      && rm /tmp/install-agy.sh; fi
COPY --chown=1001:1001 studio /app/studio
COPY --chown=1001:1001 .agents /app/studio/.agents
COPY --chmod=0755 docker-entrypoint.sh /app/docker-entrypoint.sh
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=8)"
ENTRYPOINT ["/app/docker-entrypoint.sh"]
