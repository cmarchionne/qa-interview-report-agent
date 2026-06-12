# QA Interview Report Agent V3.0

Web app locale per generare report di colloqui QA a partire da un file Excel o da note manuali.

## Funzionalità

- Pagina **Settings** per gestire on-the-fly i dropdown tramite file locale `config/settings.json`.
- Upload file `.xlsx` / `.xlsm`.
- Parsing di domande, risposte, note, risposte attese e score.
- Generazione report in italiano con:
  - Valutazione Generale / Executive Summary
  - Valutazione / Analisi delle risposte
  - Score Summary
  - Role Fit
  - Final Recommendation
  - Riassunto finale manageriale
- Provider selezionabile dalla UI:
  - OpenAI API
  - Ollama locale
  - Mock / template mode
- Menu a tendina configurabili da UI per **Ruolo valutato**, **Seniority attesa** e **Focus principale**.
- Analisi isolata: ogni report usa solo l’input corrente.
- Start più veloce: `pip install` viene eseguito solo al primo avvio o quando cambia `requirements.txt`.
- Log di generazione visibile nella textarea durante l’esecuzione.
- Log persistente su file: `runtime/generation.log`.

## Start veloce

```bash
cd qa-interview-report-agent
./start.sh mock
```

Apri:

```text
http://127.0.0.1:8000
```

## Stop

```bash
./stop.sh
```

## Start script

Provider da parametro:

```bash
./start.sh mock
./start.sh openai
./start.sh ollama
```

Forma esplicita:

```bash
./start.sh --provider ollama
```

Forza reinstall dipendenze:

```bash
./start.sh mock --install
```

Ricrea completamente `.venv`:

```bash
./start.sh mock --reinstall
```



## Settings dropdown

La pagina Settings è disponibile qui:

```text
http://127.0.0.1:8000/settings
```

Da questa pagina puoi aggiungere, modificare o rimuovere le voci di:

- Ruolo valutato
- Seniority attesa
- Focus principale

I valori vengono salvati in:

```text
config/settings.json
```

Non serve un database per questa versione: la pagina principale legge `/api/settings` e popola i dropdown a runtime.

Endpoint disponibili:

```text
GET  /api/settings
POST /api/settings
POST /api/settings/reset
```

## Provider

### Mock

Nessuna AI, nessun costo. Utile per testare upload, parsing e UI.

```bash
./start.sh mock
```

### OpenAI

Imposta la key in `.env`:

```bash
OPENAI_API_KEY=your_key_here
```

Poi avvia:

```bash
./start.sh openai
```

### Ollama

Avvia Ollama e scarica un modello:

```bash
ollama pull llama3.2:3b
ollama run llama3.2:3b
```

Poi avvia la web app:

```bash
./start.sh ollama
```

Se la generazione va in timeout, prova una o più di queste opzioni:

```bash
# usa un modello più piccolo/veloce, se disponibile
ollama pull llama3.2:3b
```

Poi imposta in `.env`:

```bash
OLLAMA_MODEL=llama3.2:3b
OLLAMA_TIMEOUT=900
OLLAMA_NUM_PREDICT=1200
```

Riavvia:

```bash
./stop.sh
./start.sh ollama
```

## Verifica Ollama

```bash
curl http://localhost:11434/api/tags
ollama list
```

Se il mock funziona ma Ollama no, il parsing Excel e la UI sono OK: il problema è nella lentezza/risposta del modello locale o nella configurazione di Ollama. Durante la generazione la textarea mostra messaggi di avanzamento e il backend scrive anche `runtime/generation.log`.


## Log e avanzamento generazione

Quando clicchi **Genera Report**, la web app ora avvia un job asincrono e aggiorna la textarea con:

- provider usato;
- numero di righe estratte;
- costruzione prompt;
- connessione a Ollama/OpenAI/Mock;
- avanzamento streaming Ollama;
- eventuali errori.

Puoi leggere il log anche da terminale:

```bash
tail -f runtime/generation.log
```

Per Ollama, la generazione può restare attiva per diversi minuti. Se vedi messaggi di avanzamento, il backend sta lavorando.

## Environment

Valori default `.env`:

```bash
AI_PROVIDER=mock
APP_HOST=127.0.0.1
APP_PORT=8000
REPORT_LANGUAGE=Italiano
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4.1-mini
OLLAMA_URL=http://localhost:11434
OLLAMA_MODEL=llama3.2:3b
OLLAMA_TIMEOUT=900
OLLAMA_NUM_PREDICT=1600
OLLAMA_NUM_CTX=8192
AI_TEMPERATURE=0.2
```

## Nota su “Failed to fetch”

Se premi `./stop.sh` mentre la UI sta aspettando una risposta, il browser può mostrare `Failed to fetch`. In quel caso è normale: la richiesta è stata interrotta perché il backend è stato fermato.


## V2.5 - Progress/result fix

Questa versione aggiunge un fallback robusto per il recupero del report finale:

- ogni report completato viene salvato anche in `runtime/reports/<job_id>.md`;
- `/api/report-status/{job_id}` restituisce anche `report_length`;
- nuovo endpoint `/api/report-result/{job_id}` per recuperare il report finale se lo status è completato ma la UI non riceve il testo;
- frontend con cache-busting e polling immediato;
- log aggiornato con lunghezza report generato.

Se il log dice `Report completato correttamente. Lunghezza report: ... caratteri` ma la UI resta vuota, controlla:

```bash
tail -f runtime/generation.log
ls -lh runtime/reports
```

## V2.7 - Test Ollama e Warm-up

Questa versione aggiunge due utility direttamente dalla UI quando selezioni **Ollama locale**:

- **Test Ollama**: verifica server, modello configurato e mini-generazione `Rispondi solo con OK`.
- **Warm-up Ollama**: carica il modello e imposta `keep_alive=30m`, così la prima generazione del report parte più velocemente.

Il test mostra anche tempi utili per diagnosticare lentezza locale:

- tempo totale della chiamata;
- durata Ollama;
- caricamento modello;
- lettura prompt;
- generazione.

Se il test è lento ma va a buon fine, Ollama funziona ma il modello/macchina sono lenti. In quel caso usa un modello più leggero, ad esempio:

```bash
ollama pull llama3.2:3b
```

E aggiorna `.env`:

```bash
OLLAMA_MODEL=llama3.2:3b
OLLAMA_NUM_PREDICT=1200
OLLAMA_TIMEOUT=900
```


## V2.7 - Ollama progress heartbeat and compact prompt

This version adds:

- heartbeat log while waiting for the first Ollama token;
- prompt length logging;
- compact prompt mode for local Ollama models;
- `REPORT_DETAIL_LEVEL=compact|detailed` in `.env`;
- default `OLLAMA_NUM_PREDICT=900` for faster local execution.

Recommended Ollama settings:

```bash
OLLAMA_MODEL=llama3.2:3b
OLLAMA_NUM_PREDICT=900
OLLAMA_TIMEOUT=900
REPORT_DETAIL_LEVEL=compact
```


## V2.8 - Ruolo/focus e prompt aggiornato

Questa versione aggiunge:

- dropdown per `Ruolo valutato`;
- dropdown per `Focus principale`;
- prompt aggiornato per forzare report in italiano con sezioni:
  - Valutazione Generale / Executive Summary;
  - Valutazione / Analisi delle risposte;
  - Score Summary;
  - Role Fit;
  - Final Recommendation;
  - Riassunto finale manageriale con Valutazione Generale, Role Fit, Final Recommendation e Giudizio Finale;
- regola rafforzata: ogni analisi usa solo l'input corrente e non deve considerare report o elaborazioni precedenti.


## V3.0 - Parsing robusto sezioni

Il parser Excel ora riconosce esplicitamente tutte le sezioni standard del colloquio:

1. Esperienza generale
2. Processo di testing
3. Test design
4. Defect management
5. API, Integration, E2E
6. Automation
7. SQL / Database
8. Tooling
9. Soft skills
10. Motivazione e fit

Dopo il parsing, la UI mostra il conteggio sezioni trovate, eventuali sezioni mancanti e il numero di righe per sezione. La preview non è più limitata alle prime 20 righe.
