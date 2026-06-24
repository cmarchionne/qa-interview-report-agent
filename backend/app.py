from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import uuid
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .excel_parser import parse_xlsx
from .prompt_builder import build_prompt
from .ai_clients import generate_ai_report

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
RUNTIME_DIR = BASE_DIR / "runtime"
REPORTS_DIR = RUNTIME_DIR / "reports"
GENERATION_LOG = RUNTIME_DIR / "generation.log"
CONFIG_DIR = BASE_DIR / "config"
SETTINGS_FILE = CONFIG_DIR / "settings.json"

RUNTIME_DIR.mkdir(exist_ok=True)
REPORTS_DIR.mkdir(exist_ok=True)
CONFIG_DIR.mkdir(exist_ok=True)

app = FastAPI(title="QA Interview Report Agent", version="0.3.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class SettingsPayload(BaseModel):
    roles: list[str] = []
    seniority_levels: list[str] = []
    focus_areas: list[str] = []


DEFAULT_SETTINGS: dict[str, list[str]] = {
    "roles": [
        "QA Analyst",
        "QA Engineer",
        "Senior QA Engineer",
        "Test Lead",
        "QA Lead",
        "Test Manager",
        "QA Manager",
        "Senior Test Manager",
        "Senior QA Manager",
    ],
    "seniority_levels": ["Junior", "Middle", "Senior", "Lead", "Manager"],
    "focus_areas": ["Lead", "Test Automation", "API"],
}


def _clean_list(values: list[str] | None) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in values or []:
        item = str(value or "").strip()
        if not item:
            continue
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(item)
    return cleaned


def _ensure_settings_file() -> None:
    CONFIG_DIR.mkdir(exist_ok=True)
    if not SETTINGS_FILE.exists():
        SETTINGS_FILE.write_text(json.dumps(DEFAULT_SETTINGS, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_settings() -> dict[str, list[str]]:
    _ensure_settings_file()
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception:
        data = DEFAULT_SETTINGS
    return {
        "roles": _clean_list(data.get("roles") or DEFAULT_SETTINGS["roles"]),
        "seniority_levels": _clean_list(data.get("seniority_levels") or DEFAULT_SETTINGS["seniority_levels"]),
        "focus_areas": _clean_list(data.get("focus_areas") or DEFAULT_SETTINGS["focus_areas"]),
    }


def _write_settings(data: dict[str, list[str]]) -> dict[str, list[str]]:
    settings = {
        "roles": _clean_list(data.get("roles")),
        "seniority_levels": _clean_list(data.get("seniority_levels")),
        "focus_areas": _clean_list(data.get("focus_areas")),
    }
    # Avoid saving an empty dropdown by mistake.
    for key, default_values in DEFAULT_SETTINGS.items():
        if not settings[key]:
            settings[key] = default_values
    SETTINGS_FILE.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    return settings


class GenerateReportRequest(BaseModel):
    candidate_name: str | None = None
    role_evaluated: str | None = None
    seniority_expected: str | None = None
    main_focus: str | None = None
    interview_rows: list[dict[str, Any]] = []
    raw_text: str | None = None
    ai_provider: str | None = "openai"
    openai_model: str | None = None
    gemini_model: str | None = None
    gemini_base_url: str | None = None
    ollama_model: str | None = None
    ollama_url: str | None = None
    ollama_timeout: int | None = None
    ollama_num_predict: int | None = None
    ollama_num_ctx: int | None = None
    ai_temperature: float | None = None
    report_detail_level: str | None = None
    isolated_analysis: bool | None = True




class OllamaUtilityRequest(BaseModel):
    ollama_model: str | None = None
    ollama_url: str | None = None
    ollama_timeout: int | None = None
    ollama_num_predict: int | None = None
    ai_temperature: float | None = None


def _ollama_config(payload: dict[str, Any] | OllamaUtilityRequest | None = None) -> dict[str, Any]:
    if payload is None:
        data: dict[str, Any] = {}
    elif isinstance(payload, BaseModel):
        data = payload.model_dump()
    else:
        data = dict(payload)
    return {
        "url": (data.get("ollama_url") or os.getenv("OLLAMA_URL") or "http://localhost:11434").rstrip("/"),
        "model": (data.get("ollama_model") or os.getenv("OLLAMA_MODEL") or "llama3.2:3b").strip(),
        "timeout": int(data.get("ollama_timeout") or os.getenv("OLLAMA_TIMEOUT") or "900"),
        "num_predict": int(data.get("ollama_num_predict") or os.getenv("OLLAMA_NUM_PREDICT") or "1600"),
        "temperature": float(data.get("ai_temperature") or os.getenv("AI_TEMPERATURE") or "0.2"),
    }


def _read_ollama_json(url: str, timeout: int = 15) -> dict[str, Any]:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post_ollama_generate(config: dict[str, Any], prompt: str, *, num_predict: int, timeout: int, keep_alive: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": config["model"],
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": config["temperature"],
            "num_predict": num_predict,
        },
    }
    if keep_alive:
        body["keep_alive"] = keep_alive

    req = urllib.request.Request(
        f"{config['url']}/api/generate",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    start = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    data["client_elapsed_seconds"] = round(time.time() - start, 2)
    return data


def _normalize_model_names(tags_payload: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for model in tags_payload.get("models", []):
        name = model.get("name") or model.get("model")
        if not name:
            continue
        names.add(name)
        if name.endswith(":latest"):
            names.add(name.replace(":latest", ""))
        else:
            names.add(f"{name}:latest")
    return names


# In-memory status store for current/local usage. This is intentionally simple.
REPORT_JOBS: dict[str, dict[str, Any]] = {}
REPORT_JOBS_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _append_file_log(job_id: str, message: str) -> None:
    RUNTIME_DIR.mkdir(exist_ok=True)
    with GENERATION_LOG.open("a", encoding="utf-8") as f:
        f.write(f"[{_now()}] [{job_id}] {message}\n")


def _job_message(job_id: str, message: str) -> None:
    line = f"{_now()} - {message}"
    with REPORT_JOBS_LOCK:
        job = REPORT_JOBS.get(job_id)
        if job is not None:
            job.setdefault("messages", []).append(line)
            job["last_update"] = time.time()
    _append_file_log(job_id, message)


def _set_job(job_id: str, **updates: Any) -> None:
    with REPORT_JOBS_LOCK:
        job = REPORT_JOBS.get(job_id)
        if job is not None:
            job.update(updates)
            job["last_update"] = time.time()


def _cleanup_old_jobs(max_age_seconds: int = 3600) -> None:
    cutoff = time.time() - max_age_seconds
    with REPORT_JOBS_LOCK:
        for job_id in list(REPORT_JOBS.keys()):
            if REPORT_JOBS[job_id].get("created_at", 0) < cutoff:
                REPORT_JOBS.pop(job_id, None)


@app.get("/api/settings")
def get_settings() -> Dict[str, Any]:
    return _read_settings()


@app.post("/api/settings")
def save_settings(settings: SettingsPayload) -> Dict[str, Any]:
    saved = _write_settings(settings.model_dump())
    return {"ok": True, "settings": saved}


@app.post("/api/settings/reset")
def reset_settings() -> Dict[str, Any]:
    saved = _write_settings(DEFAULT_SETTINGS)
    return {"ok": True, "settings": saved}


@app.get("/api/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/api/parse-excel")
async def parse_excel(file: UploadFile = File(...)) -> Dict[str, Any]:
    filename = file.filename or "uploaded.xlsx"
    suffix = Path(filename).suffix.lower()
    if suffix not in {".xlsx", ".xlsm"}:
        raise HTTPException(status_code=400, detail="Formati supportati: .xlsx e .xlsm. Converti i file .xls in .xlsx.")

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(await file.read())
        tmp_path = tmp.name

    try:
        return parse_xlsx(tmp_path)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Errore durante la lettura Excel: {exc}") from exc
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


@app.get("/api/providers")
def providers() -> Dict[str, Any]:
    return {
        "providers": ["openai", "gemini", "ollama", "mock"],
        "defaults": {
            "ai_provider": os.getenv("AI_PROVIDER", "openai"),
            "openai_model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
            "gemini_model": os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            "ollama_model": os.getenv("OLLAMA_MODEL", "llama3.2:3b"),
            "ollama_url": os.getenv("OLLAMA_URL", "http://localhost:11434"),
            "ollama_timeout": os.getenv("OLLAMA_TIMEOUT", "900"),
            "ollama_num_predict": os.getenv("OLLAMA_NUM_PREDICT", "1600"),
            "ollama_num_ctx": os.getenv("OLLAMA_NUM_CTX", "8192"),
            "ai_temperature": os.getenv("AI_TEMPERATURE", "0.2"),
            "report_detail_level": os.getenv("REPORT_DETAIL_LEVEL", "compact"),
        },
    }




@app.post("/api/ollama-test")
def ollama_test(request: OllamaUtilityRequest) -> Dict[str, Any]:
    """Check Ollama reachability, model availability, and mini generation."""
    config = _ollama_config(request)
    tags_url = f"{config['url']}/api/tags"
    started = time.time()

    try:
        tags_payload = _read_ollama_json(tags_url, timeout=15)
    except Exception as exc:
        return {
            "ok": False,
            "step": "server_check",
            "message": f"Ollama non raggiungibile su {config['url']}. Avvia Ollama e riprova.",
            "detail": str(exc),
            "url": config["url"],
            "model": config["model"],
        }

    available = sorted(_normalize_model_names(tags_payload))
    if config["model"] not in available:
        return {
            "ok": False,
            "step": "model_check",
            "message": f"Ollama è raggiungibile, ma il modello '{config['model']}' non risulta installato.",
            "url": config["url"],
            "model": config["model"],
            "available_models": available,
            "hint": f"Esegui: ollama pull {config['model']}",
        }

    try:
        gen_timeout = min(max(30, config["timeout"]), 120)
        gen_payload = _post_ollama_generate(
            config,
            "Rispondi solo con OK",
            num_predict=5,
            timeout=gen_timeout,
        )
    except Exception as exc:
        return {
            "ok": False,
            "step": "mini_generation",
            "message": "Ollama e modello sono raggiungibili, ma la mini-generazione non ha risposto in tempo.",
            "detail": str(exc),
            "url": config["url"],
            "model": config["model"],
            "available_models": available,
        }

    response_text = (gen_payload.get("response") or "").strip()
    return {
        "ok": True,
        "step": "completed",
        "message": "Test Ollama completato correttamente.",
        "url": config["url"],
        "model": config["model"],
        "available_models": available,
        "response": response_text,
        "elapsed_seconds": round(time.time() - started, 2),
        "client_elapsed_seconds": gen_payload.get("client_elapsed_seconds"),
        "ollama_total_duration_seconds": round((gen_payload.get("total_duration") or 0) / 1_000_000_000, 2),
        "ollama_load_duration_seconds": round((gen_payload.get("load_duration") or 0) / 1_000_000_000, 2),
        "ollama_prompt_eval_duration_seconds": round((gen_payload.get("prompt_eval_duration") or 0) / 1_000_000_000, 2),
        "ollama_eval_duration_seconds": round((gen_payload.get("eval_duration") or 0) / 1_000_000_000, 2),
    }


@app.post("/api/ollama-warmup")
def ollama_warmup(request: OllamaUtilityRequest) -> Dict[str, Any]:
    """Warm up the configured Ollama model and keep it loaded for a while."""
    config = _ollama_config(request)
    try:
        tags_payload = _read_ollama_json(f"{config['url']}/api/tags", timeout=15)
        available = sorted(_normalize_model_names(tags_payload))
        if config["model"] not in available:
            return {
                "ok": False,
                "message": f"Modello '{config['model']}' non trovato.",
                "available_models": available,
                "hint": f"Esegui: ollama pull {config['model']}",
            }
        payload = _post_ollama_generate(
            config,
            "OK",
            num_predict=1,
            timeout=min(max(60, config["timeout"]), 180),
            keep_alive="30m",
        )
    except Exception as exc:
        return {
            "ok": False,
            "message": "Warm-up Ollama non riuscito.",
            "detail": str(exc),
            "url": config["url"],
            "model": config["model"],
        }

    return {
        "ok": True,
        "message": "Warm-up completato. Il modello dovrebbe restare caricato per circa 30 minuti.",
        "url": config["url"],
        "model": config["model"],
        "client_elapsed_seconds": payload.get("client_elapsed_seconds"),
        "ollama_total_duration_seconds": round((payload.get("total_duration") or 0) / 1_000_000_000, 2),
        "ollama_load_duration_seconds": round((payload.get("load_duration") or 0) / 1_000_000_000, 2),
    }


@app.post("/api/generate-report")
def generate_report(request: GenerateReportRequest) -> Dict[str, str]:
    """Synchronous endpoint kept for compatibility."""
    payload = request.model_dump()
    prompt = build_prompt(payload)

    try:
        report = generate_ai_report(payload, prompt)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Errore durante la generazione del report: {exc}") from exc

    return {"report": report}


def _run_report_job(job_id: str, payload: dict[str, Any]) -> None:
    provider = (payload.get("ai_provider") or "openai").strip().lower()
    _set_job(job_id, status="running")
    _job_message(job_id, f"Job avviato. Provider selezionato: {provider}.")

    try:
        rows_count = len(payload.get("interview_rows") or [])
        raw_len = len(payload.get("raw_text") or "")
        _job_message(job_id, f"Input ricevuto: {rows_count} righe strutturate, {raw_len} caratteri di testo manuale.")

        _job_message(job_id, "Costruzione prompt in corso...")
        prompt = build_prompt(payload)
        _job_message(job_id, f"Prompt pronto. Invio richiesta al provider {provider}.")

        if provider == "ollama":
            model = payload.get("ollama_model") or os.getenv("OLLAMA_MODEL", "llama3.2:3b")
            timeout = payload.get("ollama_timeout") or os.getenv("OLLAMA_TIMEOUT", "900")
            num_predict = payload.get("ollama_num_predict") or os.getenv("OLLAMA_NUM_PREDICT", "1600")
            detail = payload.get("report_detail_level") or os.getenv("REPORT_DETAIL_LEVEL", "compact")
            _job_message(job_id, f"Ollama in esecuzione con modello '{model}', timeout {timeout}s, max output token {num_predict}, dettaglio report '{detail}'.")
            _job_message(job_id, "Nota: con modelli locali la fase più lenta può essere la lettura del prompt prima del primo token. Il criceto sta girando sulla ruota 🐹.")

        report = generate_ai_report(payload, prompt, progress_callback=lambda msg: _job_message(job_id, msg))
        report = report or ""
        report_path = REPORTS_DIR / f"{job_id}.md"
        report_path.write_text(report, encoding="utf-8")
        _set_job(job_id, status="completed", report=report, report_length=len(report), report_path=str(report_path), completed_at=time.time())
        _job_message(job_id, f"Report completato correttamente. Lunghezza report: {len(report)} caratteri.")
    except Exception as exc:
        _set_job(job_id, status="failed", error=str(exc), completed_at=time.time())
        _job_message(job_id, f"Errore durante la generazione: {exc}")


@app.post("/api/generate-report-job")
def generate_report_job(request: GenerateReportRequest) -> Dict[str, str]:
    _cleanup_old_jobs()
    job_id = str(uuid.uuid4())
    payload = request.model_dump()

    with REPORT_JOBS_LOCK:
        REPORT_JOBS[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "messages": [f"{_now()} - Job creato e messo in coda."],
            "report": None,
            "error": None,
            "created_at": time.time(),
            "last_update": time.time(),
        }
    _append_file_log(job_id, "Job creato e messo in coda.")

    worker = threading.Thread(target=_run_report_job, args=(job_id, payload), daemon=True)
    worker.start()
    return {"job_id": job_id}


@app.get("/api/report-status/{job_id}")
def report_status(job_id: str) -> Dict[str, Any]:
    with REPORT_JOBS_LOCK:
        job = REPORT_JOBS.get(job_id)
        if job is None:
            # If the in-memory job expired but the report file exists, still expose it.
            report_file = REPORTS_DIR / f"{job_id}.md"
            if report_file.exists():
                report = report_file.read_text(encoding="utf-8", errors="replace")
                return {"job_id": job_id, "status": "completed", "messages": [f"{_now()} - Report recuperato da file."], "report": report, "report_length": len(report), "error": None}
            raise HTTPException(status_code=404, detail="Job non trovato o già scaduto.")
        data = dict(job)

    # Defensive fallback: if the job is completed but report is empty/missing, try reading the persisted report file.
    if data.get("status") == "completed" and not data.get("report"):
        report_file = REPORTS_DIR / f"{job_id}.md"
        if report_file.exists():
            report = report_file.read_text(encoding="utf-8", errors="replace")
            data["report"] = report
            data["report_length"] = len(report)
    return data


@app.get("/api/report-result/{job_id}")
def report_result(job_id: str) -> Dict[str, Any]:
    with REPORT_JOBS_LOCK:
        job = REPORT_JOBS.get(job_id)
        if job is not None and job.get("report"):
            report = job.get("report") or ""
            return {"job_id": job_id, "report": report, "report_length": len(report)}

    report_file = REPORTS_DIR / f"{job_id}.md"
    if not report_file.exists():
        raise HTTPException(status_code=404, detail="Report non trovato.")
    report = report_file.read_text(encoding="utf-8", errors="replace")
    return {"job_id": job_id, "report": report, "report_length": len(report)}


@app.get("/api/logs/generation")
def generation_logs(lines: int = 200) -> Dict[str, Any]:
    if not GENERATION_LOG.exists():
        return {"lines": []}
    content = GENERATION_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
    return {"lines": content[-max(1, min(lines, 1000)):]} 


@app.get("/")
def index() -> FileResponse:
    response = FileResponse(FRONTEND_DIR / "index.html")
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


@app.get("/settings")
def settings_page() -> FileResponse:
    response = FileResponse(FRONTEND_DIR / "settings.html")
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
