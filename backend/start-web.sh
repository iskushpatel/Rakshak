#!/bin/bash
set -e
export RAKSHAK_DB_PATH=/tmp/rakshak.sqlite3
python manage.py migrate --noinput
python manage.py collectstatic --noinput
exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 2
