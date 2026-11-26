FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FLOWPLAN_PORT=8766 FLOWPLAN_STATE_PATH=/data/flowplan_state.json
WORKDIR /app
COPY flowplan/public /app/static
COPY flowplan/server.py /app/server.py
COPY studio/flowplan_store.py /app/flowplan_store.py
RUN mkdir -p /data && useradd --system --uid 1001 --create-home flowplan && chown -R flowplan:flowplan /data
USER 1001:1001
EXPOSE 8766
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8766/healthz', timeout=2)"
CMD ["python", "/app/server.py"]
