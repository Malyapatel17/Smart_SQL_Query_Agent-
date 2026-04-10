"""
state.py - Complete Production-Ready State Definition for SQL Query Agent

VERSION: 3.0 (Phase 1 Update)
CHANGES FROM V2:
- Added mode field: developer | user
- Added turn_number, session_turn_limit
- Added execution_id for Excel export caching
- Added response_type for structured frontend rendering
- Added result_summary for session memory
- Added response_data structured output dict
"""

from typing import TypedDict, Optional, List, Dict, Any, Literal
from datetime import datetime, UTC


class AgentState(TypedDict, total=False):
    """
    Complete state that flows through the LangGraph workflow.
    Each node reads from and writes to this state.

    NOTE: total=False allows optional fields (TypedDict with partial keys)
    """

    # ==========================================
    # INPUT (Provided by user at start)
    # ==========================================
    user_question: str
    """Natural language query from user"""

    database_connection: Optional[str]
    """Database connection string (optional)"""

    database_type: Optional[str]
    """Database dialect: postgresql, mysql, sqlite, mssql"""

    # ==========================================
    # MODE (Developer vs User)
    # ==========================================
    mode: Literal["developer", "user"]
    """
    Workflow mode set at session creation:
    - developer: human-in-loop interrupt is ACTIVE (review SQL before execution)
    - user: human review is BYPASSED, auto-approves all validated SQL
    """

    # ==========================================
    # SESSION TRACKING
    # ==========================================
    session_id: str
    """Unique identifier for this conversation session"""

    request_id: str
    """Unique identifier for this specific request"""

    timestamp: str
    """ISO timestamp when request was created"""

    turn_number: Optional[int]
    """Current turn number within the session (1-5)"""

    session_turn_limit: Optional[int]
    """Maximum turns allowed in this session (default: 5)"""

    conversation_context: List[Dict[str, Any]]
    """
    Short-term memory: Last 3 Q&A pairs injected from session store.
    Format: [
        {
            "question": "...",
            "sql": "...",
            "result_count": 10,
            "tables_used": ["customers"],
            "result_summary": "Found 10 customers ordered by revenue.",
            "timestamp": "..."
        }
    ]
    Pre-loaded by FastAPI from session store — DO NOT overwrite in start_node.
    """

    # ==========================================
    # VALIDATION RESULTS (input_validation_node)
    # ==========================================
    validation_passed: bool
    is_safe: bool
    is_database_related: bool
    intent: Optional[str]
    entities: Optional[Dict[str, List[str]]]
    complexity: Optional[str]
    input_validation_status: Optional[str]
    intent_score: Optional[int]
    keyword_count: Optional[int]

    # ==========================================
    # DATABASE CONNECTION (database_check_node)
    # ==========================================
    has_database: bool
    database_connected: bool
    connection_error: Optional[str]
    database_metadata: Optional[Dict[str, Any]]

    # ==========================================
    # SCHEMA INFORMATION (schema_retrieval_node)
    # ==========================================
    schema_context: Optional[str]
    relevant_tables: List[str]
    sample_data: Optional[Dict[str, List[Dict]]]

    # ==========================================
    # SQL GENERATION (sql_generation_node)
    # ==========================================
    query_type: Literal["specific", "generic"]
    detected_database_type: Optional[str]
    generated_sql: Optional[str]
    sql_explanation: Optional[str]
    schema_assumptions: Optional[str]
    llm_confidence: Optional[float]

    # ==========================================
    # SQL VALIDATION (sql_validation_node)
    # ==========================================
    validation_errors: List[str]
    validation_warnings: List[str]
    sql_is_valid: bool
    sql_valid: Optional[bool]
    error_type: Optional[str]

    # ==========================================
    # HUMAN-IN-THE-LOOP (human_review_node)
    # Only active when mode == 'developer'
    # ==========================================
    human_approval_status: Optional[Literal["approved", "edited", "rejected", "regenerate", "pending"]]
    human_feedback: Optional[str]
    edited_sql: Optional[str]
    review_summary: Optional[str]
    can_auto_approve: Optional[bool]
    is_write_operation: Optional[bool]
    regeneration_feedback: Optional[str]

    # ==========================================
    # QUERY EXECUTION (query_execution_node)
    # ==========================================
    query_results: Optional[List[Dict]]
    result_count: Optional[int]
    execution_time: Optional[float]
    execution_error: Optional[str]

    # ==========================================
    # STRUCTURED RESULT OUTPUT (result_processing_node)
    # New in Phase 1 — replaces raw string final_response
    # ==========================================
    response_type: Optional[Literal["oneliner", "small_table", "medium_table", "large_table", "empty", "error"]]
    """
    Tells the frontend how to render the result:
    - oneliner:     1 row or single aggregation → stat card display
    - small_table:  2-5 rows → full inline table in chat bubble
    - medium_table: 6-100 rows → 5-row preview + popup modal button
    - large_table:  >100 rows → explanation + row count + Excel export only
    - empty:        0 rows → error/suggestions message
    - error:        query failed → error message
    """

    response_data: Optional[Dict[str, Any]]
    """
    Structured result data for frontend rendering:
    {
        "response_type": "medium_table",
        "explanation": "LLM explanation text (2-3 sentences)",
        "result_summary": "One sentence for session memory",
        "columns": ["name", "revenue", "region"],
        "sample_rows": [...first 5 rows...],
        "full_data": [...all rows, only for small/medium...],
        "total_rows": 87,
        "generated_sql": "SELECT ...",
        "execution_time": 0.142,
        "execution_id": "exec_abc123"   ← for Excel export endpoint
    }
    """

    result_summary: Optional[str]
    """
    One-sentence summary of what was found.
    Stored in session store for conversation memory.
    Example: "Found 10 customers ordered by revenue, led by Acme Corp at $2.1M."
    """

    execution_id: Optional[str]
    """
    Short-lived cache key for Excel export endpoint.
    Generated after successful query execution.
    Expires in 10 minutes server-side.
    """

    final_response: Optional[str]
    """Legacy string response — kept for backward compatibility"""

    response_format: str
    """How to present results: text, table, json"""

    # ==========================================
    # WORKFLOW CONTROL
    # ==========================================
    status: str
    current_node: str
    retry_count: int
    max_retries: int
    error_message: Optional[str]
    error_handled: Optional[bool]
    error_suggestions: Optional[List[str]]
    generic_mode: Optional[bool]


# ==========================================
# HELPER FUNCTION TO CREATE INITIAL STATE
# ==========================================

def create_initial_state(
        user_question: str,
        database_connection: Optional[str] = None,
        database_type: Optional[str] = None,
        session_id: Optional[str] = None,
        conversation_context: Optional[List[Dict]] = None,
        response_format: str = "text",
        mode: str = "user",
        turn_number: Optional[int] = None,
        session_turn_limit: int = 5
) -> AgentState:
    """
    Create initial state with sensible defaults.

    Args:
        user_question: Natural language query
        database_connection: Database URI (optional)
        database_type: Database dialect (optional)
        session_id: Existing session ID (optional)
        conversation_context: Pre-loaded from session store — injected by FastAPI
        response_format: How to present results
        mode: 'developer' (human-in-loop) or 'user' (auto-approve)
        turn_number: Current turn in session
        session_turn_limit: Max turns allowed (default 5)

    Returns:
        AgentState with all required fields initialized
    """
    import uuid

    if not session_id:
        session_id = f"session_{uuid.uuid4().hex[:8]}"

    return AgentState(
        # User input
        user_question=user_question,
        database_connection=database_connection,
        database_type=database_type,

        # Mode
        mode=mode,

        # Session tracking
        session_id=session_id,
        request_id=f"req_{uuid.uuid4().hex[:8]}",
        timestamp=datetime.now(UTC).isoformat(),
        # IMPORTANT: Use pre-loaded context from session store if provided
        # FastAPI injects this — start_node must NOT overwrite it
        conversation_context=conversation_context or [],
        turn_number=turn_number,
        session_turn_limit=session_turn_limit,

        # Validation defaults
        validation_passed=False,
        is_safe=True,
        is_database_related=False,
        intent=None,
        entities=None,
        complexity=None,
        input_validation_status=None,

        # Database defaults
        has_database=database_connection is not None,
        database_connected=False,
        connection_error=None,
        database_metadata=None,

        # Schema defaults
        schema_context=None,
        relevant_tables=[],
        sample_data=None,

        # SQL generation defaults
        query_type="specific" if database_connection else "generic",
        detected_database_type=None,
        generated_sql=None,
        sql_explanation=None,
        schema_assumptions=None,
        llm_confidence=None,

        # Validation defaults
        validation_errors=[],
        validation_warnings=[],
        sql_is_valid=False,
        sql_valid=False,
        error_type=None,

        # Human review defaults
        human_approval_status=None,
        human_feedback=None,
        edited_sql=None,
        review_summary=None,
        can_auto_approve=None,
        is_write_operation=None,
        regeneration_feedback=None,

        # Execution defaults
        query_results=None,
        result_count=None,
        execution_time=None,
        execution_error=None,

        # Structured result defaults (Phase 1)
        response_type=None,
        response_data=None,
        result_summary=None,
        execution_id=None,

        # Legacy
        final_response=None,
        response_format=response_format,

        # Workflow control
        status="initialized",
        current_node="start",
        retry_count=0,
        max_retries=3,
        error_message=None,
        error_handled=False,
        error_suggestions=None,
        generic_mode=False
    )


def validate_state(state: AgentState) -> tuple[bool, List[str]]:
    """Validate state has required fields."""
    errors = []
    required_fields = ['user_question', 'session_id', 'request_id', 'timestamp', 'status', 'current_node']
    for field in required_fields:
        if field not in state or state[field] is None:
            errors.append(f"Missing required field: {field}")
    return len(errors) == 0, errors


def get_state_summary(state: AgentState) -> str:
    """Get human-readable summary of state."""
    lines = [
        "=" * 60, "STATE SUMMARY", "=" * 60,
        f"Session ID: {state.get('session_id', 'N/A')}",
        f"Mode: {state.get('mode', 'N/A')}",
        f"Turn: {state.get('turn_number', 'N/A')} / {state.get('session_turn_limit', 5)}",
        f"Status: {state.get('status', 'N/A')}",
        f"Current Node: {state.get('current_node', 'N/A')}",
        "",
        f"User Question: {str(state.get('user_question', 'N/A'))[:80]}",
        f"Database Connected: {state.get('database_connected', False)}",
        f"Response Type: {state.get('response_type', 'N/A')}",
        f"Result Count: {state.get('result_count') or 0}",
        "=" * 60
    ]
    return "\n".join(lines)


def reset_for_regeneration(state: AgentState) -> AgentState:
    """Reset state fields for SQL regeneration."""
    state['generated_sql'] = None
    state['sql_explanation'] = None
    state['llm_confidence'] = None
    state['schema_assumptions'] = None
    state['validation_errors'] = []
    state['validation_warnings'] = []
    state['sql_is_valid'] = False
    state['human_approval_status'] = None
    state['human_feedback'] = None
    state['edited_sql'] = None
    state['review_summary'] = None
    state['query_results'] = None
    state['result_count'] = None
    state['execution_time'] = None
    state['execution_error'] = None
    state['final_response'] = None
    state['response_type'] = None
    state['response_data'] = None
    state['result_summary'] = None
    state['execution_id'] = None
    state['status'] = 'regenerating'
    state['current_node'] = 'sql_generation'
    return state
