#!/usr/bin/env bash
# if either process dies, exit so the platform restarts both
uvicorn app.api:app --host 0.0.0.0 --port "${PORT:-8000}" &
python -m app.worker &
wait -n
exit 1
