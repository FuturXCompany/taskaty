#!/bin/sh
# Taskaty container entrypoint.
#
# Brings the database schema up to date and then hands over to the server
# command, so the container starts with no manual steps.
set -e

echo "taskaty: applying database migrations"
alembic upgrade head

exec "$@"
