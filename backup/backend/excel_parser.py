from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None

# Canonical sections expected in Claudio's QA interview template.
# The parser uses this list both for normalization and for the parse summary.
REQUIRED_SECTIONS = [
    "1. Esperienza generale",
    "2. Processo di testing",
    "3. Test design",
    "4. Defect management",
    "5. API, Integration, E2E",
    "6. Automation",
    "7. SQL / Database",
    "8. Tooling",
    "9. Soft skills",
    "10. Motivazione e fit",
]

SECTION_ALIASES: dict[str, str] = {
    "esperienza generale": "1. Esperienza generale",
    "esperienza": "1. Esperienza generale",
    "processo di testing": "2. Processo di testing",
    "processo testing": "2. Processo di testing",
    "test design": "3. Test design",
    "defect management": "4. Defect management",
    "defect": "4. Defect management",
    "api, integration, e2e": "5. API, Integration, E2E",
    "api integration e2e": "5. API, Integration, E2E",
    "api": "5. API, Integration, E2E",
    "integration": "5. API, Integration, E2E",
    "e2e": "5. API, Integration, E2E",
    "automation": "6. Automation",
    "sql / database": "7. SQL / Database",
    "sql database": "7. SQL / Database",
    "sql": "7. SQL / Database",
    "database": "7. SQL / Database",
    "tooling": "8. Tooling",
    "soft skills": "9. Soft skills",
    "motivazione e fit": "10. Motivazione e fit",
    "motivazione": "10. Motivazione e fit",
    "fit": "10. Motivazione e fit",
}

SECTION_RE = re.compile(r"^\s*(\d{1,2})\s*[\.)-]\s*(.+?)\s*$", re.IGNORECASE)
HEADER_ALIASES = {
    "question": {"domanda", "domanda:", "question"},
    "answer": {"risposta", "risposta:", "answer"},
    "note": {"nota", "nota:", "note", "notes"},
    "evaluation_focus": {"cosa valutare", "focus", "evaluation focus"},
    "expected_answer": {"buona risposta", "expected answer", "expected"},
    "score": {"score", "voto", "rating"},
}


def _clean(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).replace("\xa0", " ").strip()
    text = re.sub(r"[ \t]+", " ", text)
    return text


def _normalize_key(text: str) -> str:
    text = _clean(text).lower()
    text = re.sub(r"^\d{1,2}\s*[\.)-]\s*", "", text)
    text = text.replace("/", " ").replace(",", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _section_from_text(text: str) -> Optional[str]:
    raw = _clean(text)
    if not raw:
        return None

    # Exact numbered form, e.g. "8. Tooling".
    match = SECTION_RE.match(raw)
    if match:
        number = int(match.group(1))
        if 1 <= number <= len(REQUIRED_SECTIONS):
            # Prefer the canonical name for the numbered section.
            return REQUIRED_SECTIONS[number - 1]

    key = _normalize_key(raw)
    if key in SECTION_ALIASES:
        return SECTION_ALIASES[key]

    # Do not use broad substring matching here. Interview answers often contain words
    # like "API", "automation", "fit" or "experience" and must not be classified
    # as section rows. Sections are accepted only when the cell/row is a real label
    # such as "8. Tooling" or exactly "Tooling".
    return None


def _detect_section(values: List[str]) -> Optional[str]:
    # Section rows are often merged rows, but sometimes Excel keeps the text in A or B.
    # Check first the joined row, then each of the first three cells.
    non_empty = [v for v in values if v]
    if not non_empty:
        return None

    joined = " ".join(non_empty).strip()
    section = _section_from_text(joined)
    if section and len(non_empty) <= 3:
        return section

    for cell in values[:3]:
        section = _section_from_text(cell)
        if section:
            return section

    return None


def _detect_headers(row: List[str]) -> Optional[Dict[str, int]]:
    mapping: Dict[str, int] = {}
    for idx, cell in enumerate(row):
        norm = cell.lower().strip().rstrip(":")
        for key, aliases in HEADER_ALIASES.items():
            clean_aliases = {a.lower().strip().rstrip(":") for a in aliases}
            if norm in clean_aliases:
                mapping[key] = idx
    if "question" in mapping and "answer" in mapping:
        return mapping
    return None


def _fallback_mapping(max_cols: int) -> Dict[str, int]:
    # Default structure used by Claudio's interview sheets:
    # A number/section, B question, C answer, D note, E focus, F expected, G score.
    mapping = {"question": 1, "answer": 2, "note": 3, "evaluation_focus": 4, "expected_answer": 5, "score": 6}
    return {k: v for k, v in mapping.items() if v < max_cols}


def _is_accidental_header(question: str, answer: str) -> bool:
    q = question.lower().strip().rstrip(":")
    a = answer.lower().strip().rstrip(":")
    return q in {"domanda", "question"} and a in {"risposta", "answer"}


def _parse_score(value: str) -> str:
    value = _clean(value)
    # Avoid formulas/errors like #DIV/0! being treated as a score.
    if value.startswith("#"):
        return ""
    return value


def parse_xlsx(file_path: str | Path) -> Dict[str, Any]:
    if openpyxl is None:
        raise RuntimeError("openpyxl is required to parse .xlsx files. Install requirements.txt first.")

    path = Path(file_path)
    workbook = openpyxl.load_workbook(path, data_only=True)
    rows: List[Dict[str, Any]] = []
    sections_found: set[str] = set()

    for sheet in workbook.worksheets:
        current_area = "General"
        header_map: Optional[Dict[str, int]] = None
        max_cols = max(sheet.max_column, 7)

        for row_number, raw_row in enumerate(sheet.iter_rows(values_only=True), start=1):
            values = [_clean(v) for v in raw_row]
            if not any(values):
                continue

            section = _detect_section(values)
            if section:
                current_area = section
                sections_found.add(section)
                continue

            maybe_headers = _detect_headers(values)
            if maybe_headers:
                header_map = maybe_headers
                continue

            mapping = header_map or _fallback_mapping(max_cols)

            def get(field: str) -> str:
                idx = mapping.get(field)
                if idx is None or idx >= len(values):
                    return ""
                return values[idx]

            question = get("question")
            answer = get("answer")
            note = get("note")
            evaluation_focus = get("evaluation_focus")
            expected_answer = get("expected_answer")
            score_raw = _parse_score(get("score"))

            # Fallback for templates where the header row was not detected.
            if not question and len(values) >= 3:
                question = values[1]
                answer = values[2]
                note = values[3] if len(values) > 3 else ""
                evaluation_focus = values[4] if len(values) > 4 else ""
                expected_answer = values[5] if len(values) > 5 else ""
                score_raw = _parse_score(values[6] if len(values) > 6 else "")

            if not question and not answer and not note and not evaluation_focus and not expected_answer:
                continue
            if _is_accidental_header(question, answer):
                continue

            # If a section label appears in the question column, update area and skip it.
            question_section = _section_from_text(question)
            if question_section and not answer:
                current_area = question_section
                sections_found.add(question_section)
                continue

            # Keep follow-up questions and note-only rows too; they can be useful for the final judgement.
            rows.append(
                {
                    "area": current_area,
                    "question": question,
                    "answer": answer,
                    "note": note,
                    "evaluation_focus": evaluation_focus,
                    "expected_answer": expected_answer,
                    "score": score_raw,
                    "sheet": sheet.title,
                    "row_number": row_number,
                }
            )

    section_counts = {section: 0 for section in REQUIRED_SECTIONS}
    for row in rows:
        area = row.get("area") or "General"
        if area in section_counts:
            section_counts[area] += 1
        else:
            section_counts[area] = section_counts.get(area, 0) + 1

    missing_sections = [section for section in REQUIRED_SECTIONS if section not in sections_found]
    empty_sections = [section for section in REQUIRED_SECTIONS if section_counts.get(section, 0) == 0]

    return {
        "file_name": path.name,
        "candidate_name_guess": path.stem.replace("QA_interview_", "").replace("_", " ").strip(),
        "rows": rows,
        "required_sections": REQUIRED_SECTIONS,
        "sections_found": [section for section in REQUIRED_SECTIONS if section in sections_found],
        "missing_sections": missing_sections,
        "empty_sections": empty_sections,
        "section_counts": section_counts,
        "total_rows": len(rows),
    }
