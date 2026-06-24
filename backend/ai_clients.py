from __future__ import annotations

import json
import os
import textwrap
import urllib.error
import urllib.request
import socket
import time
import threading
from collections import defaultdict
from typing import Any, Dict, List


SUPPORTED_PROVIDERS = {"openai", "gemini", "ollama", "mock"}


def generate_ai_report(payload: Dict[str, Any], prompt: Dict[str, str], progress_callback=None) -> str:
    """Route report generation to the selected provider."""
    provider = (payload.get("ai_provider") or os.getenv("AI_PROVIDER") or "openai").strip().lower()
    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError(f"Unsupported AI provider: {provider}. Allowed values: openai, gemini, ollama, mock.")

    if provider == "openai":
        return _generate_with_openai(payload, prompt, progress_callback)
    if provider == "gemini":
        return _generate_with_gemini(payload, prompt, progress_callback)
    if provider == "ollama":
        return _generate_with_ollama(payload, prompt, progress_callback)
    return _generate_mock_report(payload)


def _generate_with_openai(payload: Dict[str, Any], prompt: Dict[str, str], progress_callback=None) -> str:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENAI_API_KEY is not configured. Set the environment variable or use Ollama/Mock.")

    from openai import OpenAI

    model = (payload.get("openai_model") or os.getenv("OPENAI_MODEL") or "gpt-4.1-mini").strip()
    client = OpenAI(api_key=api_key)
    response = client.responses.create(
        model=model,
        instructions=prompt["instructions"],
        input=prompt["input"],
    )
    return response.output_text


def _generate_with_gemini(payload: Dict[str, Any], prompt: Dict[str, str], progress_callback=None) -> str:
    """Generate a report using Google Gemini via the OpenAI-compatible endpoint."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY is not configured. Set the environment variable "
            "(get a free key at https://aistudio.google.com/apikey) or use Ollama/Mock."
        )

    from openai import OpenAI
    import httpx

    base_url = (
        payload.get("gemini_base_url")
        or os.getenv("GEMINI_BASE_URL")
        or "https://generativelanguage.googleapis.com/v1beta/openai/"
    ).strip()
    model = (payload.get("gemini_model") or os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip()
    temperature = float(payload.get("ai_temperature") or os.getenv("AI_TEMPERATURE") or "0.2")

    if progress_callback:
        progress_callback(f"Connessione a Google Gemini (modello: {model})...")

    # Disabilita verifica SSL per WSL2 (certificati di sistema non sincronizzati)
    client = OpenAI(
        api_key=api_key,
        base_url=base_url,
        http_client=httpx.Client(verify=False)
    )
    
    response = client.chat.completions.create(
        model=model,
        temperature=temperature,
        max_tokens=4096,
        messages=[
            {"role": "system", "content": prompt["instructions"]},
            {"role": "user", "content": prompt["input"]},
        ],
    )

    if progress_callback:
        progress_callback("Risposta ricevuta da Gemini.")

    result = (response.choices[0].message.content or "").strip()
    if not result:
        raise RuntimeError("Gemini ha risposto ma non ha generato testo. Verifica modello e parametri.")
    return result


def _build_compact_ollama_prompt(prompt: Dict[str, str], payload: Dict[str, Any]) -> str:
    """Build a shorter prompt for local models to reduce prompt-eval time."""
    rows = payload.get("interview_rows") or []
    compact_rows = []
    for idx, row in enumerate(rows, start=1):
        compact_rows.append({
            "area": row.get("area"),
            "question": row.get("question"),
            "answer": row.get("answer"),
            "note": row.get("note"),
            "score": row.get("score"),
        })

    compact_payload = {
        "candidate_name": payload.get("candidate_name") or "Non specificato",
        "role_evaluated": payload.get("role_evaluated") or "Non specificato",
        "seniority_expected": payload.get("seniority_expected") or "Non specificato",
        "main_focus": payload.get("main_focus") or "Non specificato",
        "interview_rows": compact_rows,
        "raw_text": payload.get("raw_text") or "",
    }

    return """Agisci come Senior QA Manager e HR Interview Evaluator.

Genera un report in italiano, professionale, tecnico e manageriale.
Usa SOLO l'input corrente. Non usare memoria, report precedenti, elaborazioni precedenti, candidati precedenti o informazioni non presenti.
Non inventare strumenti, aziende, esperienze, score, note, responsabilità o competenze.
Valuta qualità e profondità delle risposte, distinguendo esperienza dichiarata e competenza dimostrata.
Se una risposta è corretta ma superficiale, dichiaralo chiaramente.
Non essere eccessivamente generoso.

Il ruolo valutato e il focus principale sono vincolanti:
- se focus = Lead, pesa ownership, governance, mentoring, stakeholder management, reporting, prioritizzazione e capacità di guida;
- se focus = Test Automation, pesa framework design, Playwright/Selenium/strumenti, test data, CI/CD, reporting, stabilità, manutenibilità e ROI dell'automazione;
- se focus = API, pesa API REST, status code, payload, headers, auth, schema validation, error handling, test negativi, DB/log e flussi E2E.

Sezioni obbligatorie:
# Candidate Interview Report
**Ruolo valutato:** ...
**Focus principale:** ...
**Valutazione complessiva:** ...
**Overall Score suggerito:** ... / 5
**Final Recommendation:** ...

# 1. Valutazione Generale / Executive Summary
# 2. Valutazione / Analisi delle risposte
# 3. Score Summary
| Area | Score | Commento |
# 4. Role Fit
# 5. Final Recommendation
# 6. Riassunto finale manageriale

Nel riassunto finale combina: Valutazione Generale, Role Fit, Final Recommendation e Giudizio Finale.
Scala score: 1 insufficiente, 2 base/debole, 3 adeguato, 4 buono, 5 eccellente.
Raccomandazione finale: Strong Hire, Hire, Proceed, Proceed with reservations, Second technical interview recommended, Not suitable for this role, Reject.

INPUT DA ANALIZZARE:
""" + json.dumps(compact_payload, ensure_ascii=False, indent=2)


def _generate_with_ollama(payload: Dict[str, Any], prompt: Dict[str, str], progress_callback=None) -> str:
    ollama_url = (payload.get("ollama_url") or os.getenv("OLLAMA_URL") or "http://localhost:11434").rstrip("/")
    model = (payload.get("ollama_model") or os.getenv("OLLAMA_MODEL") or "llama3.2:3b").strip()

    timeout_seconds = int(payload.get("ollama_timeout") or os.getenv("OLLAMA_TIMEOUT") or "900")
    temperature = float(payload.get("ai_temperature") or os.getenv("AI_TEMPERATURE") or "0.2")
    num_predict = int(payload.get("ollama_num_predict") or os.getenv("OLLAMA_NUM_PREDICT") or "1600")
    num_ctx = int(payload.get("ollama_num_ctx") or os.getenv("OLLAMA_NUM_CTX") or "8192")

    report_detail_level = (payload.get("report_detail_level") or os.getenv("REPORT_DETAIL_LEVEL") or "compact").strip().lower()
    if report_detail_level == "detailed":
        full_prompt = f"""{prompt['instructions']}

IMPORTANT FOR LOCAL OLLAMA EXECUTION:
- Genera il report finale in italiano.
- Sii completo ma conciso.
- Non espandere inutilmente concetti ripetuti.
- Rispetta le sezioni richieste.

INPUT DA ANALIZZARE:
{prompt['input']}
"""
    else:
        full_prompt = _build_compact_ollama_prompt(prompt, payload)

    if progress_callback:
        progress_callback(f"Prompt Ollama preparato in modalità '{report_detail_level}'. Lunghezza prompt: {len(full_prompt)} caratteri.")

    body = json.dumps({
        "model": model,
        "prompt": full_prompt,
        "stream": True,
        "options": {
            "temperature": temperature,
            "num_predict": num_predict,
            "num_ctx": num_ctx,
        },
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{ollama_url}/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    chunks: list[str] = []
    token_chars = 0
    last_progress = time.time()

    first_token_event = threading.Event()
    stop_heartbeat_event = threading.Event()

    def _heartbeat() -> None:
        start_wait = time.time()
        while not stop_heartbeat_event.wait(15):
            if first_token_event.is_set():
                return
            elapsed = int(time.time() - start_wait)
            if progress_callback:
                progress_callback(
                    f"Ollama sta ancora elaborando il prompt: attesa primo token da {elapsed}s. "
                    "Il modello locale può impiegare diversi minuti nella fase di prompt evaluation."
                )

    heartbeat_thread = None
    if progress_callback:
        progress_callback("Verifica Ollama completata lato provider. Invio prompt e attesa del primo token dal modello...")
        heartbeat_thread = threading.Thread(target=_heartbeat, daemon=True)
        heartbeat_thread.start()

    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            first_token_event.set()
            stop_heartbeat_event.set()
            if progress_callback:
                progress_callback("Ollama ha accettato la richiesta. Generazione streaming avviata...")
            for raw_line in resp:
                if not raw_line:
                    continue
                try:
                    data = json.loads(raw_line.decode("utf-8"))
                except json.JSONDecodeError:
                    continue

                if "response" in data:
                    piece = data.get("response") or ""
                    chunks.append(piece)
                    token_chars += len(piece)

                now = time.time()
                if progress_callback and now - last_progress >= 5:
                    progress_callback(f"Ollama sta generando... caratteri ricevuti: {token_chars}.")
                    last_progress = now

                if data.get("done"):
                    if progress_callback:
                        eval_count = data.get("eval_count")
                        total_duration = data.get("total_duration")
                        if eval_count:
                            progress_callback(f"Generazione Ollama completata. Token valutati: {eval_count}.")
                        elif total_duration:
                            progress_callback("Generazione Ollama completata.")
                    break
    except (TimeoutError, socket.timeout) as exc:
        raise RuntimeError(
            f"Timeout Ollama dopo {timeout_seconds}s. Prova un modello più piccolo/veloce, aumenta OLLAMA_TIMEOUT, riduci OLLAMA_NUM_PREDICT oppure usa Mock/OpenAI."
        ) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Impossibile contattare Ollama su {ollama_url}. Verifica che Ollama sia avviato e che il modello '{model}' sia installato. Dettaglio: {exc}"
        ) from exc
    finally:
        first_token_event.set()
        stop_heartbeat_event.set()

    result = "".join(chunks).strip()
    if not result:
        raise RuntimeError("Ollama ha risposto ma non ha generato testo. Verifica modello, prompt e parametri num_predict/num_ctx.")
    return result


def _safe(value: Any, default: str = "Non specificato") -> str:
    if value is None:
        return default
    text = str(value).strip()
    return text if text else default


def _score_to_label(score: float | None) -> str:
    if score is None:
        return "da valutare"
    if score >= 4.2:
        return "molto buono"
    if score >= 3.6:
        return "buono"
    if score >= 3.0:
        return "adeguato"
    if score >= 2.4:
        return "da approfondire"
    return "debole"


def _parse_score(value: Any) -> float | None:
    if value is None:
        return None
    try:
        text = str(value).replace(",", ".").strip()
        if not text:
            return None
        score = float(text.split("/")[0])
        if 0 < score <= 5:
            return score
    except Exception:
        return None
    return None


def _generate_mock_report(payload: Dict[str, Any]) -> str:
    """Generate a deterministic fallback report without AI.

    This is intentionally rule/template based: useful for testing the app or for
    zero-cost local usage, but it does not replace an LLM-based evaluation.
    """
    candidate = _safe(payload.get("candidate_name"))
    role = _safe(payload.get("role_evaluated"))
    seniority = _safe(payload.get("seniority_expected"))
    focus = _safe(payload.get("main_focus"))
    rows: List[Dict[str, Any]] = payload.get("interview_rows") or []
    raw_text = _safe(payload.get("raw_text"), "")

    by_area: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    scores: Dict[str, List[float]] = defaultdict(list)
    notes_flags: Dict[str, List[str]] = defaultdict(list)

    for row in rows:
        area = _safe(row.get("area"), "Altro")
        by_area[area].append(row)
        score = _parse_score(row.get("score"))
        if score is not None:
            scores[area].append(score)
        note_text = " ".join([_safe(row.get("note"), ""), _safe(row.get("answer"), "")]).lower()
        if "aiut" in note_text:
            notes_flags[area].append("alcune risposte sembrano guidate dall’intervistatore")
        if "superfic" in note_text or "base" in note_text:
            notes_flags[area].append("la profondità della risposta dovrebbe essere verificata")
        if "poco" in note_text and ("sintesi" in note_text or "strutturat" in note_text):
            notes_flags[area].append("comunicazione/struttura della risposta migliorabile")

    area_lines = []
    all_scores: List[float] = []
    for area, area_rows in by_area.items():
        area_scores = scores.get(area, [])
        avg = round(sum(area_scores) / len(area_scores), 1) if area_scores else None
        if avg is not None:
            all_scores.append(avg)
        questions = len([r for r in area_rows if _safe(r.get("question"), "")])
        flags = sorted(set(notes_flags.get(area, [])))
        flag_text = f" Note rilevanti: {'; '.join(flags)}." if flags else ""
        area_lines.append(
            f"## {area}\n"
            f"Raccolti {questions} elementi/domande in quest’area. "
            f"Valutazione template-based: {_score_to_label(avg)}. "
            f"Questa valutazione dovrebbe essere confermata tramite una revisione qualitativa delle risposte.{flag_text}"
        )

    overall = round(sum(all_scores) / len(all_scores), 1) if all_scores else 3.0
    recommendation = "Proceed with reservations" if overall >= 3.2 else "Second technical interview recommended"
    if overall >= 4.2:
        recommendation = "Proceed"
    elif overall < 2.8:
        recommendation = "Not suitable for this role"

    score_rows = []
    for area in by_area.keys():
        area_scores = scores.get(area, [])
        avg = round(sum(area_scores) / len(area_scores), 1) if area_scores else None
        score_rows.append(f"| {area} | {_safe(avg, 'N/A')} / 5 | Valutazione generata in modalità Mock: {_score_to_label(avg)}. |")

    if not rows and raw_text:
        area_lines.append(
            "## Input manuale\n"
            "È stato fornito testo manuale non strutturato. In modalità Mock non viene effettuata una vera analisi semantica: usa OpenAI o Ollama per un report qualitativo completo."
        )

    return textwrap.dedent(f"""
    # Candidate Interview Report

    **Candidato:** {candidate}  
    **Ruolo valutato:** {role}  
    **Seniority attesa:** {seniority}  
    **Focus principale:** {focus}  
    **Modalità AI:** Mock / template-based  
    **Overall Score suggerito:** {overall} / 5  
    **Final Recommendation:** {recommendation}

    # 1. Valutazione Generale / Executive Summary

    Questo report è stato generato in modalità **Mock**, senza generazione AI esterna o locale. Usa score disponibili, aree del colloquio, note e semplici regole template per produrre una valutazione preliminare. È utile per testare il flusso applicativo o per un primo screening a costo zero, ma non sostituisce una valutazione qualitativa generata tramite OpenAI o Ollama.

    Sulla base dell’input fornito, il candidato è valutato per **{role}** con focus su **{focus}**. L’overall score template-based è **{overall}/5** e la raccomandazione preliminare è **{recommendation}**.

    # 2. Valutazione / Analisi delle risposte

    {chr(10).join(area_lines) if area_lines else 'Nessuna riga strutturata disponibile.'}

    # 3. Score Summary

    | Area | Score | Commento |
    |---|---:|---|
    {chr(10).join(score_rows) if score_rows else '| N/A | N/A | Nessuno score disponibile. |'}

    # 4. Role Fit

    Il role fit è stimato in modo preliminare sulla base del ruolo dichiarato, del focus e degli score disponibili. Per una valutazione realmente manageriale e tecnica, usa la modalità **OpenAI** o **Ollama**.

    # 5. Final Recommendation

    **{recommendation}.** Questa raccomandazione è stata generata in modalità Mock. Validala con una revisione qualitativa prima di condividere il report come output finale.

    # 6. Riassunto finale manageriale

    Il candidato ha una valutazione preliminare di **{overall}/5** per il ruolo **{role}**. La modalità Mock fornisce un output rapido e gratuito, ma per ottenere un giudizio simile ai report qualitativi del workflow di interview review è consigliato usare OpenAI o Ollama.
    """).strip()
