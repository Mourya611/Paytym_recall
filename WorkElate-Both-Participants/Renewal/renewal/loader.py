"""JSONL loading, schema validation, and typed record construction."""
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from renewal.models import (
    Access,
    Chat,
    Document,
    Handoff,
    Mail,
    Policy,
    Question,
    Reminder,
    Signoff,
    Staff,
    Task,
)
from renewal.timeutil import parse_ts

TABLES: Tuple[str, ...] = (
    "access",
    "chat",
    "documents",
    "handoffs",
    "mail",
    "policy",
    "reminders",
    "signoffs",
    "staff",
    "tasks",
)

ENUMS: Dict[Tuple[str, str], frozenset] = {
    ("access", "state"): frozenset({"grant", "revoke"}),
    ("documents", "kind"): frozenset({"agreement", "amendment", "quotation"}),
    ("documents", "status"): frozenset({"draft", "issued", "signed"}),
    ("handoffs", "status"): frozenset({"accepted", "proposed"}),
    ("mail", "delivery"): frozenset({"received", "delivered", "draft", "bounced"}),
    ("reminders", "status"): frozenset({"open", "closed"}),
    ("signoffs", "decision"): frozenset({"approved", "cleared", "exception", "hold", "withdrawn"}),
    ("staff", "role"): frozenset({"analyst", "backup", "buyer", "finance", "lead", "staff", "vp"}),
}

REQUIRED_FIELDS: Dict[str, Tuple[str, ...]] = {
    "questions": ("id", "org", "viewer", "task", "at", "text"),
    "tasks": ("id", "org", "room", "at", "source", "origin", "owner", "due", "title", "summary"),
    "access": ("id", "org", "room", "at", "viewer", "state"),
    "documents": ("id", "org", "room", "at", "kind", "title", "author", "docket", "parent", "status", "effective", "text"),
    "mail": ("id", "org", "room", "at", "thread", "sender", "to", "subject", "body", "delivery", "files"),
    "chat": ("id", "org", "room", "at", "writer", "text", "link"),
    "signoffs": ("id", "org", "room", "at", "quote", "by", "decision"),
    "policy": ("id", "org", "room", "at", "vp", "finance", "max_bps", "year_one_limit", "note"),
    "handoffs": ("id", "org", "room", "at", "task", "to", "status"),
    "reminders": ("id", "org", "room", "at", "task", "owner", "due", "status"),
    "staff": ("id", "org", "name", "email", "role", "active"),
}


class LoadError(ValueError):
    """Raised when an input JSONL file contains malformed JSON, missing fields, or invalid values."""


def record_digest(record: Any) -> bytes:
    """Compute a deterministic SHA-256 digest of a typed dataclass record."""
    if not is_dataclass(record):
        raise TypeError(f"Expected typed dataclass record, got {type(record)!r}")
    raw = asdict(record)
    for k, v in list(raw.items()):
        if isinstance(v, datetime):
            raw[k] = v.astimezone(timezone.utc).isoformat()
        elif isinstance(v, tuple):
            raw[k] = list(v)
    encoded = json.dumps(raw, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).digest()


def _require_str(raw: Dict[str, Any], key: str, source: str, line_no: int) -> str:
    val = raw.get(key)
    if not isinstance(val, str) or not val:
        raise LoadError(f"{source}:{line_no}: field {key!r} must be a non-empty string")
    return val


def _require_str_allow_empty(raw: Dict[str, Any], key: str, source: str, line_no: int) -> str:
    val = raw.get(key)
    if not isinstance(val, str):
        raise LoadError(f"{source}:{line_no}: field {key!r} must be a string")
    return val


def _opt_str(raw: Dict[str, Any], key: str, source: str, line_no: int) -> Optional[str]:
    val = raw.get(key)
    if val is None:
        return None
    if not isinstance(val, str):
        raise LoadError(f"{source}:{line_no}: field {key!r} must be a string or null")
    return val


def _require_int(raw: Dict[str, Any], key: str, source: str, line_no: int) -> int:
    val = raw.get(key)
    if isinstance(val, bool) or not isinstance(val, int):
        raise LoadError(f"{source}:{line_no}: field {key!r} must be an integer")
    return val


def _require_bool(raw: Dict[str, Any], key: str, source: str, line_no: int) -> bool:
    val = raw.get(key)
    if not isinstance(val, bool):
        raise LoadError(f"{source}:{line_no}: field {key!r} must be a boolean")
    return val


def _require_ts(raw: Dict[str, Any], key: str, source: str, line_no: int):
    val = _require_str(raw, key, source, line_no)
    try:
        return parse_ts(val)
    except ValueError as exc:
        raise LoadError(f"{source}:{line_no}: invalid timestamp for {key!r}: {exc}") from exc


def parse_record(table: str, raw: Dict[str, Any], *, source: str = "<memory>", line_no: int = 1) -> Any:
    """Validate a raw dictionary for `table` and convert it into a typed model."""
    if table not in REQUIRED_FIELDS:
        raise LoadError(f"{source}:{line_no}: unknown table {table!r}")
    if not isinstance(raw, dict):
        raise LoadError(f"{source}:{line_no}: record must be a JSON object")

    for req in REQUIRED_FIELDS[table]:
        if req not in raw:
            raise LoadError(f"{source}:{line_no}: missing required field {req!r} in table {table!r}")

    for (tbl, field), allowed in ENUMS.items():
        if tbl == table:
            val = raw.get(field)
            if not isinstance(val, str) or val not in allowed:
                raise LoadError(
                    f"{source}:{line_no}: invalid enum value {val!r} for {table}.{field}"
                )

    if table == "questions":
        return Question(
            id=_require_str(raw, "id", source, line_no),
            org=_require_str(raw, "org", source, line_no),
            viewer=_require_str(raw, "viewer", source, line_no),
            task=_require_str(raw, "task", source, line_no),
            at=_require_ts(raw, "at", source, line_no),
            text=_require_str_allow_empty(raw, "text", source, line_no),
        )
    if table == "tasks":
        return Task(
            id=_require_str(raw, "id", source, line_no),
            org=_require_str(raw, "org", source, line_no),
            room=_require_str(raw, "room", source, line_no),
            at=_require_ts(raw, "at", source, line_no),
            source=_require_str(raw, "source", source, line_no),
            origin=_require_str(raw, "origin", source, line_no),
            owner=_require_str(raw, "owner", source, line_no),
            due=_require_ts(raw, "due", source, line_no),
            title=_require_str_allow_empty(raw, "title", source, line_no),
            summary=_require_str_allow_empty(raw, "summary", source, line_no),
        )
    if table == "access":
        return Access(
            id=_require_str(raw, "id", source, line_no),
            org=_require_str(raw, "org", source, line_no),
            room=_require_str(raw, "room", source, line_no),
            at=_require_ts(raw, "at", source, line_no),
            viewer=_require_str(raw, "viewer", source, line_no),
            state=raw["state"],
        )
    if table == "documents":
        rev_raw = raw.get("revision")
        if rev_raw is not None:
            if isinstance(rev_raw, bool) or not isinstance(rev_raw, int):
                raise LoadError(f"{source}:{line_no}: field 'revision' must be an integer or null")
        ae_raw = raw.get("access_ends")
        access_ends = None
        if ae_raw is not None:
            if not isinstance(ae_raw, str):
                raise LoadError(f"{source}:{line_no}: field 'access_ends' must be a timestamp string or null")
            try:
                access_ends = parse_ts(ae_raw)
            except ValueError as exc:
                raise LoadError(f"{source}:{line_no}: invalid timestamp for 'access_ends': {exc}") from exc
        return Document(
            id=_require_str(raw, "id", source, line_no),
            org=_require_str(raw, "org", source, line_no),
            room=_require_str(raw, "room", source, line_no),
            at=_require_ts(raw, "at", source, line_no),
            kind=raw["kind"],
            title=_require_str_allow_empty(raw, "title", source, line_no),
            author=_opt_str(raw, "author", source, line_no),
            docket=_require_str_allow_empty(raw, "docket", source, line_no),
            parent=_opt_str(raw, "parent", source, line_no),
            status=raw["status"],
            effective=_require_ts(raw, "effective", source, line_no),
            text=_require_str_allow_empty(raw, "text", source, line_no),
            revision=rev_raw,
            lot=_opt_str(raw, "lot", source, line_no),
            access_ends=access_ends,
            series=_opt_str(raw, "series", source, line_no),
        )
    if table == "mail":
        files_raw = raw["files"]
        if not isinstance(files_raw, list) or not all(isinstance(x, str) for x in files_raw):
            raise LoadError(f"{source}:{line_no}: field 'files' must be a list of strings")
        return Mail(
            id=_require_str(raw, "id", source, line_no),
            org=_require_str(raw, "org", source, line_no),
            room=_require_str(raw, "room", source, line_no),
            at=_require_ts(raw, "at", source, line_no),
            thread=_require_str(raw, "thread", source, line_no),
            sender=_require_str(raw, "sender", source, line_no),
            to=_require_str(raw, "to", source, line_no),
            subject=_require_str_allow_empty(raw, "subject", source, line_no),
            body=_require_str_allow_empty(raw, "body", source, line_no),
            delivery=raw["delivery"],
            files=tuple(files_raw),
        )
    if table == "chat":
        return Chat(
            id=_require_str(raw, "id", source, line_no),
            org=_require_str(raw, "org", source, line_no),
            room=_require_str(raw, "room", source, line_no),
            at=_require_ts(raw, "at", source, line_no),
            writer=_require_str(raw, "writer", source, line_no),
            text=_require_str_allow_empty(raw, "text", source, line_no),
            link=_require_str(raw, "link", source, line_no),
        )
    if table == "signoffs":
        return Signoff(
            id=_require_str(raw, "id", source, line_no),
            org=_require_str(raw, "org", source, line_no),
            room=_require_str(raw, "room", source, line_no),
            at=_require_ts(raw, "at", source, line_no),
            quote=_require_str(raw, "quote", source, line_no),
            by=_require_str(raw, "by", source, line_no),
            decision=raw["decision"],
        )
    if table == "policy":
        return Policy(
            id=_require_str(raw, "id", source, line_no),
            org=_require_str(raw, "org", source, line_no),
            room=_require_str(raw, "room", source, line_no),
            at=_require_ts(raw, "at", source, line_no),
            vp=_require_str(raw, "vp", source, line_no),
            finance=_require_str(raw, "finance", source, line_no),
            max_bps=_require_int(raw, "max_bps", source, line_no),
            year_one_limit=_require_int(raw, "year_one_limit", source, line_no),
            note=_require_str_allow_empty(raw, "note", source, line_no),
        )
    if table == "handoffs":
        return Handoff(
            id=_require_str(raw, "id", source, line_no),
            org=_require_str(raw, "org", source, line_no),
            room=_require_str(raw, "room", source, line_no),
            at=_require_ts(raw, "at", source, line_no),
            task=_require_str(raw, "task", source, line_no),
            to=_require_str(raw, "to", source, line_no),
            status=raw["status"],
        )
    if table == "reminders":
        return Reminder(
            id=_require_str(raw, "id", source, line_no),
            org=_require_str(raw, "org", source, line_no),
            room=_require_str(raw, "room", source, line_no),
            at=_require_ts(raw, "at", source, line_no),
            task=_require_str(raw, "task", source, line_no),
            owner=_require_str(raw, "owner", source, line_no),
            due=_require_ts(raw, "due", source, line_no),
            status=raw["status"],
        )
    if table == "staff":
        return Staff(
            id=_require_str(raw, "id", source, line_no),
            org=_require_str(raw, "org", source, line_no),
            name=_require_str_allow_empty(raw, "name", source, line_no),
            email=_require_str(raw, "email", source, line_no),
            role=raw["role"],
            active=_require_bool(raw, "active", source, line_no),
        )
    raise LoadError(f"{source}:{line_no}: unhandled table {table!r}")


def iter_jsonl(path: Path, table: str) -> Iterator[Tuple[Any, bytes]]:
    """Stream validated typed records and raw digests from a JSONL file."""
    if table not in REQUIRED_FIELDS:
        raise LoadError(f"{path.name}: unknown table {table!r}")
    if not path.exists():
        raise LoadError(f"Missing required file: {path}")
    with path.open("r", encoding="utf-8") as handle:
        for line_no, raw_line in enumerate(handle, 1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise LoadError(f"{path.name}:{line_no}: invalid JSON ({exc.msg})") from exc
            if not isinstance(obj, dict):
                raise LoadError(f"{path.name}:{line_no}: expected JSON object")
            record = parse_record(table, obj, source=path.name, line_no=line_no)
            yield record, record_digest(record)


def load_tables(folder: Path) -> Dict[str, List[Tuple[Any, bytes]]]:
    """Load all 10 data tables from `folder`."""
    return {table: list(iter_jsonl(folder / f"{table}.jsonl", table)) for table in TABLES}


def load_questions(folder: Path) -> List[Question]:
    """Load `questions.jsonl` from `folder`."""
    return [rec for rec, _ in iter_jsonl(folder / "questions.jsonl", "questions")]
