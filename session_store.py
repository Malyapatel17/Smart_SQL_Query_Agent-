"""
session_store.py - In-Memory Session Store

Stores all active sessions in memory.
Redis-ready interface: swap the dict for Redis client without changing callers.

Each session holds:
- Metadata (id, timestamps, status, mode, DB info)
- Turn history (up to 5 turns, last 3 injected into LLM context)
- Excel export cache (execution_id → query results, expires 10 min)
"""

import uuid
import asyncio
import logging
from datetime import datetime, UTC, timedelta
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

# Configuration
SESSION_TURN_LIMIT = 5
SESSION_IDLE_TIMEOUT_MINUTES = 30
EXPORT_CACHE_MINUTES = 10
CONTEXT_TURNS_FOR_LLM = 3  # Only last N turns injected into LLM


@dataclass
class TurnRecord:
    """Single turn record stored in session history."""
    turn_number: int
    question: str
    generated_sql: str
    tables_used: List[str]
    result_count: int
    result_summary: str
    execution_time: float
    intent: str
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass
class ExportCacheEntry:
    """Cached query results for Excel export."""
    execution_id: str
    question: str
    sql: str
    columns: List[str]
    results: List[Dict[str, Any]]
    total_rows: int
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def is_expired(self) -> bool:
        age = (datetime.now(UTC) - self.created_at).total_seconds()
        return age > (EXPORT_CACHE_MINUTES * 60)


@dataclass
class SessionRecord:
    """Complete session record."""
    session_id: str
    mode: str  # 'developer' | 'user'
    status: str  # 'active' | 'expired' | 'terminated'
    database_connection: str
    database_type: str
    database_metadata: Dict[str, Any]
    turn_count: int = 0
    turn_limit: int = SESSION_TURN_LIMIT
    turn_history: List[TurnRecord] = field(default_factory=list)
    export_cache: Dict[str, ExportCacheEntry] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    last_activity: datetime = field(default_factory=lambda: datetime.now(UTC))

    def is_idle_expired(self) -> bool:
        age_minutes = (datetime.now(UTC) - self.last_activity).total_seconds() / 60
        return age_minutes > SESSION_IDLE_TIMEOUT_MINUTES

    def is_turn_limit_reached(self) -> bool:
        return self.turn_count >= self.turn_limit

    @property
    def turns_remaining(self) -> int:
        return max(0, self.turn_limit - self.turn_count)

    def touch(self):
        """Update last activity timestamp."""
        self.last_activity = datetime.now(UTC)

    def get_context_for_llm(self) -> List[Dict[str, Any]]:
        """
        Return last N turns formatted for LLM injection.
        Only last CONTEXT_TURNS_FOR_LLM turns are included.
        """
        recent = self.turn_history[-CONTEXT_TURNS_FOR_LLM:]
        return [
            {
                "question": t.question,
                "sql": t.generated_sql,
                "result_count": t.result_count,
                "tables_used": t.tables_used,
                "result_summary": t.result_summary,
                "timestamp": t.timestamp
            }
            for t in recent
        ]

    def add_turn(self, turn: TurnRecord):
        """Add a turn record and increment counter."""
        self.turn_history.append(turn)
        self.turn_count += 1
        self.touch()

    def cache_export(self, entry: ExportCacheEntry):
        """Cache query results for Excel export."""
        self.export_cache[entry.execution_id] = entry
        # Clean up old entries while we're here
        expired = [k for k, v in self.export_cache.items() if v.is_expired()]
        for k in expired:
            del self.export_cache[k]

    def get_export(self, execution_id: str) -> Optional[ExportCacheEntry]:
        """Retrieve cached export entry if not expired."""
        entry = self.export_cache.get(execution_id)
        if entry and entry.is_expired():
            del self.export_cache[execution_id]
            return None
        return entry


class SessionStore:
    """
    In-memory session store.

    Interface is designed to be Redis-compatible for easy future swap:
    All operations are straightforward get/set/delete.
    """

    def __init__(self):
        self._store: Dict[str, SessionRecord] = {}
        logger.info("SessionStore initialized (in-memory)")

    def create(
            self,
            mode: str,
            database_connection: str,
            database_type: str,
            database_metadata: Dict[str, Any]
    ) -> SessionRecord:
        """Create a new session and store it."""
        session_id = f"sess_{uuid.uuid4().hex[:8]}"
        record = SessionRecord(
            session_id=session_id,
            mode=mode,
            status="active",
            database_connection=database_connection,
            database_type=database_type,
            database_metadata=database_metadata
        )
        self._store[session_id] = record
        logger.info(f"Session created: {session_id} | Mode: {mode} | DB: {database_type}")
        return record

    def get(self, session_id: str) -> Optional[SessionRecord]:
        """Retrieve a session by ID."""
        return self._store.get(session_id)

    def get_active(self, session_id: str) -> Optional[SessionRecord]:
        """
        Retrieve session only if active and not idle-expired.
        Returns None if session not found, expired, or idle.
        """
        record = self._store.get(session_id)
        if not record:
            return None
        if record.status != "active":
            return None
        if record.is_idle_expired():
            logger.info(f"Session {session_id} expired due to idle timeout")
            record.status = "expired"
            return None
        return record

    def expire(self, session_id: str):
        """Mark session as expired (turn limit reached or idle)."""
        record = self._store.get(session_id)
        if record:
            record.status = "expired"
            record.database_connection = ""  # Clear credentials
            logger.info(f"Session expired: {session_id}")

    def delete(self, session_id: str):
        """Hard delete a session (new DB or manual end)."""
        if session_id in self._store:
            del self._store[session_id]
            logger.info(f"Session deleted: {session_id}")

    def save_turn(self, session_id: str, turn: TurnRecord) -> bool:
        """Save a completed turn to session history."""
        record = self._store.get(session_id)
        if not record:
            return False
        record.add_turn(turn)

        # Check if turn limit reached and expire
        if record.is_turn_limit_reached():
            logger.info(f"Session {session_id} reached turn limit — expiring")
            self.expire(session_id)

        return True

    def cache_export(self, session_id: str, entry: ExportCacheEntry) -> bool:
        """Cache export data for a session."""
        record = self._store.get(session_id)
        if not record:
            return False
        record.cache_export(entry)
        return True

    def get_export(self, session_id: str, execution_id: str) -> Optional[ExportCacheEntry]:
        """Retrieve cached export entry."""
        record = self._store.get(session_id)
        if not record:
            return None
        return record.get_export(execution_id)

    def cleanup_expired(self):
        """Remove all expired/terminated sessions from memory."""
        before = len(self._store)
        self._store = {
            k: v for k, v in self._store.items()
            if v.status == "active" and not v.is_idle_expired()
        }
        removed = before - len(self._store)
        if removed:
            logger.info(f"Cleaned up {removed} expired sessions")

    def active_count(self) -> int:
        """Return count of active sessions."""
        return sum(1 for v in self._store.values() if v.status == "active")

    def to_status_dict(self, record: SessionRecord) -> Dict[str, Any]:
        """Convert session record to status response dict."""
        return {
            "session_id": record.session_id,
            "status": record.status,
            "mode": record.mode,
            "database_type": record.database_type,
            "database_name": record.database_metadata.get("database_name", ""),
            "turn_count": record.turn_count,
            "turn_limit": record.turn_limit,
            "turns_remaining": record.turns_remaining,
            "created_at": record.created_at.isoformat(),
            "last_activity": record.last_activity.isoformat(),
            "warn": record.turns_remaining == 1
        }


# Singleton instance — imported by session_manager and main.py
store = SessionStore()
