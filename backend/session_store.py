"""
In-memory session store.
Maps session_id -> SessionRecord.
Replace with Redis or a DB for production multi-instance deployments.
"""
from typing import Dict, Optional
from schemas import SessionRecord

_store: Dict[str, SessionRecord] = {}


def put(record: SessionRecord) -> None:
    _store[record.session_id] = record


def get(session_id: str) -> Optional[SessionRecord]:
    return _store.get(session_id)


def delete(session_id: str) -> None:
    _store.pop(session_id, None)


def list_sessions() -> list[str]:
    return list(_store.keys())
