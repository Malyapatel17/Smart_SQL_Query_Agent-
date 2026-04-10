"""
session_manager.py - Session Business Logic

Sits between FastAPI and SessionStore.
Handles: create, validate, save turn, change DB, export caching.
"""

import logging
from typing import Dict, Any, Optional, Tuple
from backend.session_store import SessionStore, SessionRecord, TurnRecord, ExportCacheEntry, store

logger = logging.getLogger(__name__)


class SessionManager:
    """
    High-level session operations used by FastAPI endpoints.
    """

    def __init__(self, session_store: SessionStore):
        self.store = session_store

    def create_session(
            self,
            mode: str,
            database_connection: str,
            database_type: str,
            database_metadata: Optional[Dict[str, Any]] = None
    ) -> Tuple[SessionRecord, str]:
        """
        Create a new session after successful DB connection.

        Args:
            mode: 'developer' | 'user'
            database_connection: Connection string
            database_type: DB dialect
            database_metadata: Info from database_check_node

        Returns:
            (SessionRecord, session_id)
        """
        record = self.store.create(
            mode=mode,
            database_connection=database_connection,
            database_type=database_type,
            database_metadata=database_metadata or {}
        )
        logger.info(f"Session created: {record.session_id}")
        return record, record.session_id

    def validate_session(self, session_id: str) -> Tuple[bool, Optional[str], Optional[SessionRecord]]:
        """
        Validate that a session is active and can accept queries.

        Returns:
            (is_valid, error_message, record)
        """
        record = self.store.get_active(session_id)

        if not record:
            raw = self.store.get(session_id)
            if not raw:
                return False, "Session not found. Please start a new session.", None
            if raw.status == "expired":
                return False, "Session has expired. You have used all 5 questions. Please start a new session.", None
            if raw.status == "terminated":
                return False, "Session was terminated.", None
            return False, "Session is no longer active.", None

        if record.is_turn_limit_reached():
            return False, f"Session limit reached ({record.turn_limit} questions). Start a new session.", None

        return True, None, record

    def get_session_context(self, session_id: str) -> Optional[Dict[str, Any]]:
        """
        Get everything needed to start a workflow run for a session.

        Returns dict with db info, mode, and conversation context for LLM injection.
        """
        record = self.store.get_active(session_id)
        if not record:
            return None

        return {
            "mode": record.mode,
            "database_connection": record.database_connection,
            "database_type": record.database_type,
            "database_metadata": record.database_metadata,
            "turn_number": record.turn_count + 1,
            "turns_remaining": record.turns_remaining,
            "conversation_context": record.get_context_for_llm()
        }

    def save_turn_result(
            self,
            session_id: str,
            question: str,
            final_state: Dict[str, Any]
    ) -> bool:
        """
        Save completed turn result to session store.
        Called after workflow completes successfully.

        Args:
            session_id: Active session ID
            question: Original user question
            final_state: Final LangGraph state dict

        Returns:
            True if saved, False if session not found
        """
        record = self.store.get(session_id)
        if not record:
            logger.error(f"Cannot save turn — session {session_id} not found")
            return False

        turn_number = record.turn_count + 1
        response_data = final_state.get('response_data') or {}

        turn = TurnRecord(
            turn_number=turn_number,
            question=question,
            generated_sql=final_state.get('generated_sql', ''),
            tables_used=final_state.get('relevant_tables', []),
            result_count=final_state.get('result_count', 0) or 0,
            result_summary=final_state.get('result_summary', ''),
            execution_time=final_state.get('execution_time', 0.0) or 0.0,
            intent=final_state.get('intent', 'unknown') or 'unknown'
        )

        # Cache query results for Excel export
        execution_id = final_state.get('execution_id')
        if execution_id and final_state.get('query_results'):
            response_data = final_state.get('response_data', {})
            export_entry = ExportCacheEntry(
                execution_id=execution_id,
                question=question,
                sql=final_state.get('generated_sql', ''),
                columns=response_data.get('columns', []),
                results=final_state.get('query_results', []),
                total_rows=final_state.get('result_count', 0) or 0
            )
            self.store.cache_export(session_id, export_entry)
            logger.info(f"Cached export data: {execution_id} ({export_entry.total_rows} rows)")

        success = self.store.save_turn(session_id, turn)
        logger.info(f"Turn {turn_number} saved for session {session_id}")
        return success

    def change_database(
            self,
            old_session_id: str,
            mode: str,
            database_connection: str,
            database_type: str,
            database_metadata: Optional[Dict[str, Any]] = None
    ) -> Tuple[SessionRecord, str]:
        """
        Handle database change mid-session.
        Deletes old session, creates new one.

        Returns:
            (new_record, new_session_id)
        """
        # Delete old session completely
        self.store.delete(old_session_id)
        logger.info(f"Old session {old_session_id} deleted for DB change")

        # Create fresh session
        new_record, new_session_id = self.create_session(
            mode=mode,
            database_connection=database_connection,
            database_type=database_type,
            database_metadata=database_metadata
        )
        logger.info(f"New session created: {new_session_id}")
        return new_record, new_session_id

    def terminate_session(self, session_id: str) -> bool:
        """Manually terminate a session (user clicks end session)."""
        record = self.store.get(session_id)
        if not record:
            return False
        self.store.delete(session_id)
        logger.info(f"Session manually terminated: {session_id}")
        return True

    def get_export_data(
            self,
            session_id: str,
            execution_id: str
    ) -> Optional[ExportCacheEntry]:
        """
        Retrieve cached export data for Excel generation.

        Returns None if not found or expired (10 min TTL).
        """
        entry = self.store.get_export(session_id, execution_id)
        if not entry:
            logger.warning(f"Export cache miss: {execution_id} (expired or not found)")
        return entry

    def get_status(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Get session status for frontend display."""
        record = self.store.get(session_id)
        if not record:
            return None
        return self.store.to_status_dict(record)


# Singleton manager — imported by main.py
manager = SessionManager(store)
