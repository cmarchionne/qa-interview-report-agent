#!/usr/bin/env bash
set -euo pipefail

# QA Interview Report Agent - stop script
# Stops the background FastAPI web app started with start.sh

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUNTIME_DIR="$PROJECT_DIR/runtime"
PID_FILE="$RUNTIME_DIR/app.pid"

if [[ ! -f "$PID_FILE" ]]; then
  echo "No PID file found. The app may not be running."
  exit 0
fi

APP_PID="$(cat "$PID_FILE" 2>/dev/null || true)"

if [[ -z "${APP_PID:-}" ]]; then
  echo "PID file is empty. Removing it."
  rm -f "$PID_FILE"
  exit 0
fi

if kill -0 "$APP_PID" 2>/dev/null; then
  echo "Stopping QA Interview Report Agent. PID: $APP_PID"
  kill "$APP_PID"

  for i in {1..10}; do
    if kill -0 "$APP_PID" 2>/dev/null; then
      sleep 1
    else
      break
    fi
  done

  if kill -0 "$APP_PID" 2>/dev/null; then
    echo "Process did not stop gracefully. Forcing stop..."
    kill -9 "$APP_PID" 2>/dev/null || true
  fi

  rm -f "$PID_FILE"
  echo "Stopped."
else
  echo "Process $APP_PID is not running. Removing stale PID file."
  rm -f "$PID_FILE"
fi
