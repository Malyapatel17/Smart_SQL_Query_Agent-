"""
start_node.py - Start Node Implementation for SQL Query Agent

PHASE 1 CHANGE:
- CRITICAL FIX: No longer overwrites conversation_context if it was pre-loaded
  by FastAPI from the session store. Previous version always reset it to [].
- Mode field (developer/user) is now preserved from state.
"""

import uuid
import re
from typing import Optional, Dict, Any
from datetime import datetime, UTC
from backend.state import AgentState
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class StartNode:
    """
    Start Node: Entry point for the SQL Query Agent workflow.

    Key behavior change in Phase 1:
    - conversation_context is INJECTED by FastAPI before workflow starts
    - This node must NOT overwrite it — only initialize if truly absent
    """

    def __init__(self):
        self.supported_databases = {
            'postgresql': r'^postgresql(\+\w+)?://',
            'mysql': r'^mysql(\+\w+)?://',
            'sqlite': r'^sqlite(\+\w+)?:///',
            'mssql': r'^mssql(\+\w+)?://',
            'oracle': r'^oracle(\+\w+)?://'
        }

    def validate_connection_string(self, connection_string: str) -> Dict[str, Any]:
        """Validate database connection string format."""
        if not connection_string:
            return {'valid': True, 'database_type': None, 'error': None}

        connection_string = connection_string.strip()
        for db_type, pattern in self.supported_databases.items():
            if re.match(pattern, connection_string, re.IGNORECASE):
                logger.info(f"Detected database type: {db_type}")
                return {'valid': True, 'database_type': db_type, 'error': None}

        logger.warning(f"Invalid connection string format: {connection_string[:20]}...")
        return {
            'valid': False,
            'database_type': None,
            'error': f"Unsupported database format. Supported: {', '.join(self.supported_databases.keys())}"
        }

    def validate_user_question(self, question: str) -> Dict[str, Any]:
        """Validate user question."""
        if not question or not question.strip():
            return {'valid': False, 'error': "Question cannot be empty"}
        if len(question.strip()) < 3:
            return {'valid': False, 'error': "Question is too short (minimum 3 characters)"}
        if len(question) > 1000:
            return {'valid': False, 'error': "Question is too long (maximum 1000 characters)"}
        return {'valid': True, 'error': None}

    def create_session_id(self, existing_session_id: Optional[str] = None) -> str:
        """Create or validate session ID."""
        if existing_session_id and existing_session_id.strip():
            return existing_session_id.strip()
        new_session_id = f"session_{uuid.uuid4().hex[:8]}"
        logger.info(f"Created new session: {new_session_id}")
        return new_session_id

    def __call__(self, state: AgentState) -> AgentState:
        """
        Execute the start node logic.

        PHASE 1 CRITICAL BEHAVIOR:
        - conversation_context is loaded by FastAPI BEFORE this node runs
        - This node checks if it already has data and preserves it
        - Only initializes to [] if it was never set
        """
        logger.info("=" * 60)
        logger.info("START NODE: Initializing workflow")
        logger.info("=" * 60)

        try:
            # 1. Validate user question
            question_validation = self.validate_user_question(state.get('user_question', ''))
            if not question_validation['valid']:
                logger.error(f"Question validation failed: {question_validation['error']}")
                state['status'] = 'failed'
                state['error_message'] = question_validation['error']
                state['current_node'] = 'start'
                return state

            logger.info(f"User question: {state['user_question'][:100]}...")

            # 2. Validate database connection (if provided)
            connection_string = state.get('database_connection')
            connection_validation = self.validate_connection_string(connection_string)

            if not connection_validation['valid']:
                logger.warning(f"Connection validation failed: {connection_validation['error']}")
                state['connection_error'] = connection_validation['error']
                state['has_database'] = False
                state['database_type'] = None
                state['query_type'] = 'generic'
            else:
                state['has_database'] = bool(connection_string and connection_string.strip())
                state['database_type'] = connection_validation['database_type']
                state['query_type'] = 'specific' if state['has_database'] else 'generic'

                if state['has_database']:
                    logger.info(f"Database type: {state['database_type']}")
                else:
                    logger.info("No database connection — generic SQL mode")

            # 3. Session tracking
            session_id = self.create_session_id(state.get('session_id'))
            state['session_id'] = session_id

            if not state.get('request_id'):
                state['request_id'] = f"req_{uuid.uuid4().hex[:8]}"

            state['timestamp'] = datetime.now(UTC).isoformat()

            logger.info(f"Session ID: {state['session_id']}")
            logger.info(f"Mode: {state.get('mode', 'user')}")
            logger.info(f"Turn: {state.get('turn_number', 'N/A')}")

            # 4. PHASE 1 CRITICAL: Preserve conversation_context if pre-loaded
            # FastAPI injects context from session store BEFORE workflow starts.
            # We only initialize to [] if it was never set at all.
            existing_context = state.get('conversation_context')
            if existing_context is None:
                # Truly absent — initialize empty
                state['conversation_context'] = []
                logger.info("No conversation context found — initialized empty")
            else:
                # Already set by FastAPI (even if empty list for turn 1)
                # DO NOT overwrite
                logger.info(f"Preserved {len(existing_context)} turns of conversation context from session store")

            # 5. Workflow control
            state['status'] = 'initialized'
            state['current_node'] = 'start'
            state['retry_count'] = 0
            if 'max_retries' not in state:
                state['max_retries'] = 3

            logger.info("=" * 60)
            logger.info("START NODE: Initialization complete")
            logger.info(f"  Status: {state['status']}")
            logger.info(f"  Query Type: {state['query_type']}")
            logger.info(f"  Has Database: {state['has_database']}")
            logger.info(f"  Context turns loaded: {len(state.get('conversation_context', []))}")
            logger.info("=" * 60)

            return state

        except Exception as e:
            logger.error(f"Error in start node: {str(e)}", exc_info=True)
            state['status'] = 'failed'
            state['error_message'] = f"Start node error: {str(e)}"
            state['current_node'] = 'start'
            return state


def create_start_node() -> StartNode:
    """Factory function."""
    return StartNode()
