"""
start_node.py - Start Node Implementation for SQL Query Agent

This is the entry point of the LangGraph workflow.
Responsibilities:
1. Accept user input
2. Validate database connection (optional)
3. Initialize session tracking
4. Create and return initial state
"""

import uuid
import re
from typing import Optional, Dict, Any
from datetime import datetime, UTC
from state import AgentState
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class StartNode:
    """
    Start Node: Entry point for the SQL Query Agent workflow.

    This node is responsible for:
    - Receiving user input
    - Validating database connection string format
    - Initializing session tracking
    - Creating the initial AgentState
    """

    def __init__(self):
        """Initialize the start node."""
        self.supported_databases = {
            'postgresql': r'^postgresql(\+\w+)?://',
            'mysql': r'^mysql(\+\w+)?://',
            'sqlite': r'^sqlite(\+\w+)?:///',
            'mssql': r'^mssql(\+\w+)?://',
            'oracle': r'^oracle(\+\w+)?://'
        }

    def validate_connection_string(self, connection_string: str) -> Dict[str, Any]:
        """
        Validate database connection string format.

        Args:
            connection_string: Database connection URI

        Returns:
            Dict with validation results:
            {
                'valid': bool,
                'database_type': str or None,
                'error': str or None
            }
        """
        if not connection_string:
            return {
                'valid': True,
                'database_type': None,
                'error': None
            }

        connection_string = connection_string.strip()

        # Check if connection string matches any supported database pattern
        for db_type, pattern in self.supported_databases.items():
            if re.match(pattern, connection_string, re.IGNORECASE):
                logger.info(f"Detected database type: {db_type}")
                return {
                    'valid': True,
                    'database_type': db_type,
                    'error': None
                }

        # If no pattern matches, it's an invalid connection string
        logger.warning(f"Invalid connection string format: {connection_string[:20]}...")
        return {
            'valid': False,
            'database_type': None,
            'error': f"Unsupported database connection format. Supported: {', '.join(self.supported_databases.keys())}"
        }

    def validate_user_question(self, question: str) -> Dict[str, Any]:
        """
        Validate user question.

        Args:
            question: User's natural language query

        Returns:
            Dict with validation results
        """
        if not question or not question.strip():
            return {
                'valid': False,
                'error': "Question cannot be empty"
            }

        question = question.strip()

        # Check minimum length
        if len(question) < 3:
            return {
                'valid': False,
                'error': "Question is too short (minimum 3 characters)"
            }

        # Check maximum length (reasonable limit)
        if len(question) > 1000:
            return {
                'valid': False,
                'error': "Question is too long (maximum 1000 characters)"
            }

        return {
            'valid': True,
            'error': None
        }

    def create_session_id(self, existing_session_id: Optional[str] = None) -> str:
        """
        Create or validate session ID.

        Args:
            existing_session_id: Optional existing session ID

        Returns:
            Session ID string
        """
        if existing_session_id and existing_session_id.strip():
            logger.info(f"Using existing session: {existing_session_id}")
            return existing_session_id.strip()

        new_session_id = f"session_{uuid.uuid4().hex[:8]}"
        logger.info(f"Created new session: {new_session_id}")
        return new_session_id

    def __call__(self, state: AgentState) -> AgentState:
        """
        Execute the start node logic.

        This is called by LangGraph when the workflow reaches this node.

        Args:
            state: Current AgentState (may be partially initialized)

        Returns:
            Updated AgentState with initialization complete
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
                # Set error but allow workflow to continue in generic mode
                state['connection_error'] = connection_validation['error']
                state['has_database'] = False
                state['database_type'] = None
                state['query_type'] = 'generic'
            else:
                # Update database info
                state['has_database'] = connection_string is not None and len(connection_string.strip()) > 0
                state['database_type'] = connection_validation['database_type']
                state['query_type'] = 'specific' if state['has_database'] else 'generic'

                if state['has_database']:
                    logger.info(f"Database type: {state['database_type']}")
                else:
                    logger.info("No database connection provided - will generate generic SQL")

            # 3. Initialize or validate session tracking
            session_id = self.create_session_id(state.get('session_id'))
            state['session_id'] = session_id

            # Generate request ID if not exists
            if not state.get('request_id'):
                state['request_id'] = f"req_{uuid.uuid4().hex[:8]}"

            # Set timestamp
            state['timestamp'] = datetime.now(UTC).isoformat()

            logger.info(f"Session ID: {state['session_id']}")
            logger.info(f"Request ID: {state['request_id']}")

            # 4. Initialize conversation context if not exists
            if 'conversation_context' not in state or state['conversation_context'] is None:
                state['conversation_context'] = []

            # Log conversation history
            context_length = len(state['conversation_context'])
            if context_length > 0:
                logger.info(f"Loaded {context_length} previous interactions from session")

            # 5. Update workflow control
            state['status'] = 'initialized'
            state['current_node'] = 'start'
            state['retry_count'] = 0

            if 'max_retries' not in state:
                state['max_retries'] = 3

            # 6. Log summary
            logger.info("=" * 60)
            logger.info("START NODE: Initialization complete")
            logger.info(f"  Status: {state['status']}")
            logger.info(f"  Query Type: {state['query_type']}")
            logger.info(f"  Has Database: {state['has_database']}")
            logger.info(f"  Session: {state['session_id']}")
            logger.info("=" * 60)

            return state

        except Exception as e:
            logger.error(f"Error in start node: {str(e)}", exc_info=True)
            state['status'] = 'failed'
            state['error_message'] = f"Start node error: {str(e)}"
            state['current_node'] = 'start'
            return state


# ==========================================
# HELPER FUNCTION FOR EASY USAGE
# ==========================================

def create_start_node() -> StartNode:
    """
    Factory function to create a start node instance.

    Returns:
        StartNode instance ready to be used in LangGraph
    """
    return StartNode()


