#!/usr/bin/env bash

set -e

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"

RUNTIME_DIR="$APP_DIR/runtime"
PID_FILE="$RUNTIME_DIR/app.pid"
LOG_FILE="$RUNTIME_DIR/app.log"
OLLAMA_LOG_FILE="$RUNTIME_DIR/ollama.log"

mkdir -p "$RUNTIME_DIR"

PROVIDER=""
FORCE_INSTALL=false
FORCE_REINSTALL=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    mock|openai|gemini|ollama)
      PROVIDER="$1"
      shift
      ;;
    --provider)
      PROVIDER="$2"
      shift 2
      ;;
    --install)
      FORCE_INSTALL=true
      shift
      ;;
    --reinstall)
      FORCE_REINSTALL=true
      shift
      ;;
    *)
      echo "Parametro non riconosciuto: $1"
      echo "Uso:"
      echo "  ./start.sh"
      echo "  ./start.sh mock"
      echo "  ./start.sh openai"
      echo "  ./start.sh gemini"
      echo "  ./start.sh ollama"
      echo "  ./start.sh ollama --install"
      echo "  ./start.sh ollama --reinstall"
      exit 1
      ;;
  esac
done

echo "=== QA Interview Report Agent - Start ==="

if [[ -f ".env" ]]; then
  echo "Loading environment variables from .env"
  set -a
  source .env
  set +a
else
  echo "File .env non trovato. Uso valori di default."
fi

if [[ -n "$PROVIDER" ]]; then
  export AI_PROVIDER="$PROVIDER"
fi

export AI_PROVIDER="${AI_PROVIDER:-mock}"
export APP_HOST="${APP_HOST:-127.0.0.1}"
export APP_PORT="${APP_PORT:-8000}"
export OLLAMA_URL="${OLLAMA_URL:-http://localhost:11434}"
export OLLAMA_MODEL="${OLLAMA_MODEL:-llama3.2:3b}"

echo "Provider selezionato: $AI_PROVIDER"
echo "Host app: $APP_HOST"
echo "Porta app: $APP_PORT"

if [[ -f "$PID_FILE" ]]; then
  OLD_PID="$(cat "$PID_FILE")"
  if ps -p "$OLD_PID" > /dev/null 2>&1; then
    echo "La web app sembra già in esecuzione con PID $OLD_PID."
    echo "Per fermarla usa: ./stop.sh"
    exit 0
  else
    echo "PID file trovato ma processo non attivo. Rimuovo PID file obsoleto."
    rm -f "$PID_FILE"
  fi
fi

if [[ "$FORCE_REINSTALL" == true ]]; then
  echo "Reinstall richiesto: rimuovo .venv"
  rm -rf .venv
fi

if [[ ! -d ".venv" ]]; then
  echo "Creo virtual environment..."
  python3 -m venv .venv
  FORCE_INSTALL=true
fi

source .venv/bin/activate

if [[ "$FORCE_INSTALL" == true ]]; then
  echo "Installazione/aggiornamento dipendenze..."
  python3 -m pip install --upgrade pip setuptools wheel
  pip install -r requirements.txt
else
  echo "Skip install dipendenze. Usa --install per forzare."
fi

check_ollama() {
  curl -s --max-time 5 "$OLLAMA_URL/api/tags" > /dev/null 2>&1
}

start_ollama_if_needed() {
  echo "Verifica Ollama su: $OLLAMA_URL"

  if check_ollama; then
    echo "Ollama già attivo."
    return 0
  fi

  echo "Ollama non risponde. Provo ad avviare Ollama..."

  if ! command -v ollama > /dev/null 2>&1; then
    echo "ERRORE: comando 'ollama' non trovato."
    echo "Installa Ollama oppure avvialo manualmente prima di usare provider ollama."
    exit 1
  fi

  # Caso 1: Ollama installato come snap/service
  if command -v snap > /dev/null 2>&1; then
    echo "Snap rilevato. Provo ad avviare Ollama come servizio snap..."

    if snap services ollama > /dev/null 2>&1; then
      sudo snap start ollama >> "$OLLAMA_LOG_FILE" 2>&1 || true

      for i in {1..20}; do
        if check_ollama; then
          echo "Ollama attivo tramite servizio snap."
          return 0
        fi
        sleep 1
        echo "Attesa Ollama snap service... ${i}s"
      done
    else
      echo "Nessun servizio snap 'ollama' trovato. Provo con ollama serve."
    fi
  fi

  # Caso 2: avvio classico con ollama serve
  echo "Provo avvio classico: ollama serve"

  (
    cd "$HOME"
    nohup ollama serve >> "$OLLAMA_LOG_FILE" 2>&1 &
    echo $! > "$RUNTIME_DIR/ollama.pid"
  )

  OLLAMA_PID="$(cat "$RUNTIME_DIR/ollama.pid")"
  echo "Ollama serve avviato in background con PID $OLLAMA_PID"
  echo "Log Ollama: $OLLAMA_LOG_FILE"
  echo "Attendo che Ollama diventi disponibile..."

  for i in {1..30}; do
    if check_ollama; then
      echo "Ollama attivo."
      return 0
    fi

    sleep 1
    echo "Attesa Ollama... ${i}s"
  done

  echo "ERRORE: Ollama non è diventato disponibile entro 30 secondi."
  echo ""
  echo "Controlla il log:"
  echo "  cat $OLLAMA_LOG_FILE"
  echo ""
  echo "Prova manualmente:"
  echo "  sudo snap start ollama"
  echo "oppure:"
  echo "  cd ~ && ollama serve"
  echo ""
  exit 1
}

check_ollama_model() {
  echo "Verifica modello Ollama configurato: $OLLAMA_MODEL"

  MODELS_JSON="$(curl -s --max-time 10 "$OLLAMA_URL/api/tags" || true)"

  if echo "$MODELS_JSON" | grep -q "\"name\":\"$OLLAMA_MODEL\""; then
    echo "Modello trovato: $OLLAMA_MODEL"
    return 0
  fi

  if echo "$MODELS_JSON" | grep -q "\"model\":\"$OLLAMA_MODEL\""; then
    echo "Modello trovato: $OLLAMA_MODEL"
    return 0
  fi

  echo "ATTENZIONE: modello '$OLLAMA_MODEL' non trovato tra quelli installati."
  echo "Modelli disponibili:"
  echo "$MODELS_JSON"
  echo ""
  echo "Puoi installarlo con:"
  echo "  ollama pull $OLLAMA_MODEL"
  echo ""
  echo "Continuo comunque l'avvio della web app."
}

if [[ "$AI_PROVIDER" == "ollama" ]]; then
  start_ollama_if_needed
  check_ollama_model
fi

echo "Avvio web app..."

nohup uvicorn backend.app:app \
  --host "$APP_HOST" \
  --port "$APP_PORT" \
  >> "$LOG_FILE" 2>&1 &

APP_PID=$!
echo "$APP_PID" > "$PID_FILE"

echo "Web app avviata con PID $APP_PID"
echo "Log app: $LOG_FILE"
echo ""
echo "Apri:"
echo "  http://$APP_HOST:$APP_PORT"
echo ""
echo "Per vedere il log:"
echo "  tail -f $LOG_FILE"
echo ""
echo "Per fermare:"
echo "  ./stop.sh"
