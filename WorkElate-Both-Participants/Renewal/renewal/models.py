"""Typed immutable record definitions for WorkElate Renewal."""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Tuple


@dataclass(frozen=True)
class Question:
    id: str
    org: str
    viewer: str
    task: str
    at: datetime
    text: str


@dataclass(frozen=True)
class Task:
    id: str
    org: str
    room: str
    at: datetime
    source: str
    origin: str
    owner: str
    due: datetime
    title: str
    summary: str


@dataclass(frozen=True)
class Access:
    id: str
    org: str
    room: str
    at: datetime
    viewer: str
    state: str


@dataclass(frozen=True)
class Document:
    id: str
    org: str
    room: str
    at: datetime
    kind: str
    title: str
    author: Optional[str]
    docket: str
    parent: Optional[str]
    status: str
    effective: datetime
    text: str
    revision: Optional[int] = None
    lot: Optional[str] = None
    access_ends: Optional[datetime] = None
    series: Optional[str] = None


@dataclass(frozen=True)
class Mail:
    id: str
    org: str
    room: str
    at: datetime
    thread: str
    sender: str
    to: str
    subject: str
    body: str
    delivery: str
    files: Tuple[str, ...]


@dataclass(frozen=True)
class Chat:
    id: str
    org: str
    room: str
    at: datetime
    writer: str
    text: str
    link: str


@dataclass(frozen=True)
class Signoff:
    id: str
    org: str
    room: str
    at: datetime
    quote: str
    by: str
    decision: str


@dataclass(frozen=True)
class Policy:
    id: str
    org: str
    room: str
    at: datetime
    vp: str
    finance: str
    max_bps: int
    year_one_limit: int
    note: str


@dataclass(frozen=True)
class Handoff:
    id: str
    org: str
    room: str
    at: datetime
    task: str
    to: str
    status: str


@dataclass(frozen=True)
class Reminder:
    id: str
    org: str
    room: str
    at: datetime
    task: str
    owner: str
    due: datetime
    status: str


@dataclass(frozen=True)
class Staff:
    id: str
    org: str
    name: str
    email: str
    role: str
    active: bool
