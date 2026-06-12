#!/usr/bin/env bash
set -euo pipefail

# QA Interview Report Agent - start script
# Starts the FastAPI web app in background and writes PID/log files under ./runtime
# Fast mode: dependencies are installed only when needed.
#
# Usage:
#   ./start.sh                 # uses AI_PROVIDER from .env, default mock
#   ./start.sh mock            # starts with mock provider
#   ./start.sh openai          # starts with OpenAI provider
#   ./start.sh ollama          # starts with Ollama provider
#   ./start.sh --provider mock # equivalent explicit syntax
#   ./start.sh --install       # force dependency install/update before start
#   ./start.sh --reinstall     # recreate .venv and install dependencies

APP_MODULE="backend.app:app"
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$PROJECT_DIR/.venv"
RUNTIME_DIR="$PROJECT_DIR/runtime"
PID_FILE="$RUNTIME_DIR/app.pid"
LOG_FILE="$RUNTIME_DIR/app.log"
ENV_FILE="$PROJECT_DIR/.env"
REQ_FILE="$PROJECT_DIR/requirements.txt"
REQ_HASH_FILE="$RUNTIME_DIR/requirements.sha256"

usage() {
  cat <<USAGE
Usage:
  ./start.sh [mock|openai|ollama] [--install|--reinstall]
  ./start.sh --provider [mock|openai|ollama] [--install|--reinstall]

Examples:
  ./start.sh mock
  ./start.sh openai
  ./start.sh ollama
  ./start.sh ollama --install
  ./start.sh --provider ollama --reinstall

If no provider is passed, AI_PROVIDER is read from .env.
By default, dependencies are installed only at first start or when requirements.txt changes.
USAGE
}

CLI_PROVIDER=""
FORCE_INSTALL="false"
REINSTALL="false"

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --provider)
      if [[ $# -lt 2 ]]; then
        echo "Errore: --provider richiede un valore: mock, openai oppure ollama"
        usage
        exit 1
      fi
      CLI_PROVIDER="$2"
      shift 2
      ;;
    mock|openai|ollama)
      CLI_PROVIDER="$1"
      shift
      ;;
    --install)
      FORCE_INSTALL="true"
      shift
      ;;
    --reinstall)
      REINSTALL="true"
      FORCE_INSTALL="true"
      shift
      ;;
    *)
      echo "Errore: parametro non supportato '$1'"
      usage
      exit 1
      ;;
  esac
done

# Load local environment variables from .env before reading APP_HOST/APP_PORT.
# CLI provider, when present, overrides AI_PROVIDER loaded from .env.
if [[ -f "$ENV_FILE" ]]; then
  echo "Carico variabili da .env"
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi

if [[ -n "$CLI_PROVIDER" ]]; then
  export AI_PROVIDER="$CLI_PROVIDER"
fi

AI_PROVIDER="${AI_PROVIDER:-mock}"
case "$AI_PROVIDER" in
  mock|openai|ollama)
    ;;
  *)
    echo "Errore: AI_PROVIDER='$AI_PROVIDER' non valido. Valori ammessi: mock, openai, ollama"
    exit 1
    ;;
esac

APP_HOST="${APP_HOST:-127.0.0.1}"
APP_PORT="${APP_PORT:-8000}"

mkdir -p "$RUNTIME_DIR"
cd "$PROJECT_DIR"

if [[ -f "$PID_FILE" ]]; then
  OLD_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "${OLD_PID:-}" ]] && kill -0 "$OLD_PID" 2>/dev/null; then
    echo "App già avviata con PID $OLD_PID"
    echo "Provider richiesto: $AI_PROVIDER"
    echo "Per cambiare provider, esegui ./stop.sh e poi ./start.sh $AI_PROVIDER"
    echo "Apri: http://$APP_HOST:$APP_PORT"
    exit 0
  else
    rm -f "$PID_FILE"
  fi
fi

if [[ "$REINSTALL" == "true" && -d "$VENV_DIR" ]]; then
  echo "Rimuovo ambiente virtuale esistente..."
  rm -rf "$VENV_DIR"
fi

if [[ ! -d "$VENV_DIR" ]]; then
  echo "Creo ambiente virtuale in $VENV_DIR ..."
  python3 -m venv "$VENV_DIR"
  FORCE_INSTALL="true"
fi

# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

CURRENT_HASH="$(sha256sum "$REQ_FILE" | awk '{print $1}')"
PREVIOUS_HASH="$(cat "$REQ_HASH_FILE" 2>/dev/null || true)"

if [[ "$FORCE_INSTALL" == "true" || "$CURRENT_HASH" != "$PREVIOUS_HASH" ]]; then
  echo "Installazione/aggiornamento dipendenze..."
  python3 -m pip install --upgrade pip >/dev/null
  python3 -m pip install -r requirements.txt
  echo "$CURRENT_HASH" > "$REQ_HASH_FILE"
else
  echo "Dipendenze già installate: skip pip install. Usa --install per forzare."
fi

echo "Avvio QA Interview Report Agent..."
echo "AI provider: $AI_PROVIDER"
if [[ "$AI_PROVIDER" == "ollama" ]]; then
  echo "Ollama model: ${OLLAMA_MODEL:-llama3.2:3b}"
  echo "Ollama timeout: ${OLLAMA_TIMEOUT:-900}s"
  echo "Ollama max output tokens: ${OLLAMA_NUM_PREDICT:-1600}"
fi
echo "Log file: $LOG_FILE"

nohup uvicorn "$APP_MODULE" --host "$APP_HOST" --port "$APP_PORT" > "$LOG_FILE" 2>&1 &
APP_PID=$!
echo "$APP_PID" > "$PID_FILE"

sleep 1
if kill -0 "$APP_PID" 2>/dev/null; then
  echo "Avviata correttamente. PID: $APP_PID"
  echo "Apri: http://$APP_HOST:$APP_PORT"
else
  echo "Avvio fallito. Controlla log: $LOG_FILE"
  rm -f "$PID_FILE"
  exit 1
fi
