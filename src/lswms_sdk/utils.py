from __future__ import annotations

from datetime import date
from typing import Iterable, Any
import numpy as np
from rapidfuzz import process, fuzz
from typing import Optional, Union, List
import re



def csv(value: str | int | Iterable[str | int]) -> str:
    """Convert scalar/list values into the comma-separated format expected by Waterpoint."""
    if isinstance(value, str):
        return value
    if isinstance(value, int):
        return str(value)
    return ",".join(str(v) for v in value)


def date_str(value: str | date | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value.isoformat()
    return value


def ensure_list(data: Any) -> list[Any]:
    if data is None:
        return []
    if isinstance(data, list):
        return data
    return [data]

_GENERIC_SUFFIXES = re.compile(
    r"\b(waterpoint|water\s*points?|pond|dam|borehole|haro|haroo|district|woreda|zone|kebele)\b",
    flags=re.IGNORECASE,
)
_GENERIC_PREFIXES = re.compile(
    r"\b(waterpoint|water\s*points?|pond|dam|borehole|haro|haroo|district|woreda|zone|kebele)\b",
    flags=re.IGNORECASE,
)

def _clean_entity_name(value: str) -> str:
    cleaned = _GENERIC_SUFFIXES.sub("", value.lower())
    cleaned = _GENERIC_PREFIXES.sub("", cleaned)
    return " ".join(cleaned.split()).strip()


def parse_name(
    data: list[dict],
    name: str,
    district: Optional[bool] = None,
    min_score: float = 45.0,
    auto_accept_score: float = 70.0,
    margin: float = 15.0,
) -> dict[str, Any]:
    field = "adm2" if district else "name"
    name_lists = np.unique([wp.get(field) for wp in data if wp.get(field)])

    query = _clean_entity_name(name)
    if not query:
        return {"status": "not_found", "matches": []}

    normalized: dict[str, list[str]] = {}
    for raw_name in name_lists:
        clean_key = _clean_entity_name(str(raw_name))
        if clean_key:
            normalized.setdefault(clean_key, []).append(raw_name)

    # 1. Exact normalized match ("duba" -> "Duba" immediately, never ambiguous)
    if query in normalized:
        target_names = set(normalized[query])
        return {
            "status": "matched",
            "matches": [wp for wp in data if wp.get(field) in target_names],
        }

    # 2. Score all candidates
    query_tokens = query.split()
    scored_candidates: list[tuple[str, float]] = []

    for clean_key in normalized:
        key_tokens = clean_key.split()
        if all(tok in key_tokens for tok in query_tokens):
            # Exact token set = 100.0; subset of a longer name (e.g. "duba" in "duba kontoma") = 65.0
            score = 65.0 if len(key_tokens) > len(query_tokens) else 100.0
        else:
            score = float(fuzz.token_sort_ratio(query, clean_key))

        if score >= min_score:
            scored_candidates.append((clean_key, round(score, 1)))

    scored_candidates.sort(key=lambda x: x[1], reverse=True)
    top_two = scored_candidates[:2]

    if not top_two:
        return {"status": "not_found", "matches": []}

    best_key, best_score = top_two[0]
    second_score = top_two[1][1] if len(top_two) > 1 else 0.0

    # 3. Auto-accept if above threshold AND either no runner-up or clear winner by margin
    if best_score >= auto_accept_score and (
        len(top_two) == 1 or (best_score - second_score) >= margin
    ):
        target_names = set(normalized[best_key])
        return {
            "status": "matched",
            "matches": [wp for wp in data if wp.get(field) in target_names],
        }

    # 4. Genuinely ambiguous: return top 2 candidates
    candidates = []
    for clean_key, score in top_two:
        for raw_name in normalized[clean_key]:
            candidates.append({"name": raw_name, "score": score})

    names_formatted = " or ".join(f"'{c['name']}'" for c in candidates[:2])
    return {
        "status": "ambiguous",
        "candidates": candidates[:2],
        "prompt": f"Did you mean {names_formatted}?",
    }
    
def parse_zone_name(data: list[dict],zone_name:str) -> list[dict]:
    if zone_name:
        name_lists = np.unique([wp.get("adm1") for wp in data if wp.get("adm1")])
        name = zone_name.strip().lower()
        name = _clean_entity_name(name)
        normalized = {n.strip().lower(): n for n in set(name_lists)}
        matched_name = process.extractOne(name, normalized.keys(), scorer=fuzz.WRatio,score_cutoff=50.1)
    
        if matched_name:
            matched_details = [wp for wp in data if wp.get("adm1") == normalized[matched_name[0]]]
            return matched_details
    else:
        return []
def parse_waterpoint_status(status:str)->Union[str, List[str]]:
    status_sys= ['GOOD','WATCH','ALERT', 'NEAR_DRY','SESONLY_DRY']
    status = status.strip().lower()
    status_sys = {n.strip().lower(): n for n in set(status_sys)}
    result = process.extractOne(status, status_sys.keys(), scorer=fuzz.WRatio,score_cutoff=50.1)
    
    if not result:
        return "could not identify the status"
    matched_status = result[0]
    if matched_status not in ['NEAR_DRY','SESONLY_DRY']:
        return matched_status
    else:
        return ['NEAR_DRY','SESONLY_DRY']      
    