#!/bin/sh
# Start command for Render. Kept in a file because Render's Docker Command box
# passes quotes through literally, which breaks a long `sh -c "..."` command.
set -e

python sales/manage.py migrate --noinput
python sales/manage.py collectstatic --noinput

# One worker only: the pipeline status is held in that process's memory.
# Fewer threads than locally, to stay inside the free plan's 512 MB.
exec gunicorn sales.sales.wsgi:application \
    --bind "0.0.0.0:${PORT:-10000}" \
    --workers 1 --threads 4 --timeout 180
