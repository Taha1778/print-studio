#!/bin/sh
# Run after configuring .env and building images. Does not change existing records.
set -eu
cd "$(dirname "$0")/.."
docker compose run --rm --no-deps --user 0 --entrypoint sh dashboard -c \
  'chown 1001:1001 /app/data /home/app/.gemini; chmod 700 /app/data /home/app/.gemini'
docker compose run --rm --no-deps --user 0 --entrypoint sh flowplan -c \
  'chown 1001:1001 /data; chmod 700 /data'
