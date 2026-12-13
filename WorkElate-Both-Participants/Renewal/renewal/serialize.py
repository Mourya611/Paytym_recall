"""Exact JSON output serialization for WorkElate Renewal."""
import json
from typing import Any, Dict, Optional

GROUPS = ("agreement", "price", "approval", "followup", "next")


def null_answer(question_id: str) -> Dict[str, Any]:
    """Return the exact null payload when access is denied or task is absent."""
    return {
        "q": question_id,
        "agreement": None,
        "price": None,
        "approval": None,
        "followup": None,
        "next": None,
    }


def format_output(
    question_id: str,
    agreement: Optional[Dict[str, Any]],
    price: Optional[Dict[str, Any]],
    approval: Optional[Dict[str, Any]],
    followup: Optional[Dict[str, Any]],
    next_action: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build exact output dictionary with only `q` and the five decision groups."""
    return {
        "q": question_id,
        "agreement": agreement,
        "price": price,
        "approval": approval,
        "followup": followup,
        "next": next_action,
    }


def dumps_jsonl_line(row: Dict[str, Any]) -> str:
    """Serialize one output row to a compact UTF-8 JSON line."""
    return json.dumps(row, allow_nan=False, ensure_ascii=False)
