from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

PROMPT_PATH = Path(__file__).parent / "prompts" / "interview_report_prompt.md"


def build_interview_payload(data: Dict[str, Any]) -> str:
    rows: List[Dict[str, Any]] = data.get("interview_rows") or []
    raw_text = data.get("raw_text") or ""

    payload = {
        "analysis_id": data.get("analysis_id") or str(uuid.uuid4()),
        "analysis_created_at_utc": datetime.now(timezone.utc).isoformat(),
        "analysis_scope": "single_candidate_isolated_current_input_only",
        "analysis_isolation_required": True,
        "candidate_name": data.get("candidate_name") or "Not specified",
        "role_evaluated": data.get("role_evaluated") or "Not specified",
        "seniority_expected": data.get("seniority_expected") or "Not specified",
        "main_focus": data.get("main_focus") or "Not specified",
        "interview_rows": rows,
        "raw_text": raw_text,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def build_prompt(data: Dict[str, Any]) -> Dict[str, str]:
    instructions = PROMPT_PATH.read_text(encoding="utf-8")
    user_input = build_interview_payload(data)
    isolation_header = (
        "IMPORTANTISSIMO: questa è una nuova analisi isolata. "
        "Non usare alcun dato, report, candidato, strumento o valutazione precedente. "
        "Usa solo l\'INPUT DA ANALIZZARE riportato sotto.\n\n"
    )
    return {"instructions": isolation_header + instructions, "input": user_input}
