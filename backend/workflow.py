"""
workflow.py - SQL Query Agent Workflow

PHASE 1 CHANGES:
================
1. Mode support: 'developer' vs 'user'
   - developer: human-in-loop interrupt ACTIVE (existing behavior)
   - user: human review BYPASSED — SQL auto-approved after validation
2. route_after_sql_validation now routes differently based on mode
3. User mode: auto-sets human_approval_status = 'approved' and skips to execution
4. Two compiled workflow variants created based on mode
"""

import os
from typing import Dict, Any, Optional
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from backend.state import AgentState, create_initial_state
from backend.start_node import create_start_node
from backend.input_validation_node import create_input_validation_node
from backend.database_check_node import create_database_check_node
from backend.schema_retrieval_node import create_schema_retrieval_node
from backend.sql_generation_node import create_sql_generation_node
from backend.sql_validation_node import create_sql_validation_node
from backend.human_review_node import create_prepare_review_node, create_process_decision_node
from backend.query_execution_node import create_query_execution_node
from backend.result_processing_node import create_result_processing_node

import logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ==========================================
# ERROR HANDLER NODE
# ==========================================

def create_error_handler_node():
    """Node to handle validation failures."""
    def error_handler(state: AgentState) -> AgentState:
        logger.info("ERROR HANDLER: Workflow terminated")
        error_type = state.get('error_type', 'unknown')
        error_message = state.get('error_message', 'An error occurred')

        if error_type == 'invalid_input':
            final_response = f"Invalid input: {error_message}"
        elif error_type == 'sql_validation_failed':
            errors = state.get('validation_errors', [])
            errors_text = '; '.join(errors)
            final_response = f"SQL validation failed: {errors_text}"
        else:
            final_response = f"Error: {error_message}"

        return {
            **state,
            'status': 'failed',
            'final_response': final_response,
            'response_type': 'error',
            'response_data': {
                "response_type": "error",
                "explanation": final_response,
                "result_summary": "Workflow error.",
                "columns": [],
                "sample_rows": [],
                "full_data": [],
                "total_rows": 0,
                "generated_sql": state.get('generated_sql', ''),
                "execution_time": 0.0,
                "execution_id": None
            },
            'error_handled': True
        }
    return error_handler


# ==========================================
# AUTO-APPROVE NODE (User mode)
# ==========================================

def create_auto_approve_node():
    """
    Node that auto-approves SQL in user mode.
    Replaces the human review interrupt entirely.
    Only runs if mode == 'user'.
    """
    def auto_approve(state: AgentState) -> AgentState:
        logger.info("AUTO-APPROVE NODE: User mode — auto-approving validated SQL")
        state['human_approval_status'] = 'approved'
        state['human_feedback'] = 'Auto-approved (user mode)'
        state['status'] = 'approved'
        return state
    return auto_approve


# ==========================================
# ROUTING FUNCTIONS
# ==========================================

def route_after_input_validation(state: AgentState) -> str:
    validation_status = state.get('input_validation_status')
    if validation_status == 'rejected':
        return 'error_handler'
    if state.get('validation_passed') == False:
        return 'error_handler'
    if state.get('status') == 'validation_failed':
        return 'error_handler'
    return 'database_check'


def route_after_database_check(state: AgentState) -> str:
    if state.get('database_connected'):
        return 'schema_retrieval'
    return 'sql_generation'


def route_after_sql_validation(state: AgentState) -> str:
    """
    PHASE 1: Routes to different nodes based on mode.
    - developer mode: goes to prepare_review (triggers interrupt)
    - user mode: goes to auto_approve (bypasses human review)
    """
    error_type = state.get('error_type')
    validation_errors = state.get('validation_errors', [])

    # Block on critical SQL errors regardless of mode
    if error_type == 'sql_validation_failed':
        logger.error("SQL validation FAILED — blocking workflow")
        return 'error_handler'

    critical_keywords = [
        'must start with SELECT', 'Unbalanced', 'forbidden operation',
        'DROP TABLE', 'DROP DATABASE', 'No SQL query'
    ]
    sql_valid = state.get('sql_valid', False)
    has_critical = any(
        any(kw in err for kw in critical_keywords)
        for err in validation_errors
    )
    if has_critical and not sql_valid:
        return 'error_handler'

    # Route based on mode
    mode = state.get('mode', 'user')
    if mode == 'developer':
        logger.info("Developer mode — routing to human review")
        return 'prepare_review'
    else:
        logger.info("User mode — routing to auto-approve")
        return 'auto_approve'


def route_after_decision(state: AgentState) -> str:
    """Route after human decision (developer mode only)."""
    status = state.get('human_approval_status')
    if status in ['approved', 'edited']:
        if state.get('database_connected'):
            return 'query_execution'
        else:
            state['generic_mode'] = True
            return 'result_processing'
    elif status == 'regenerate':
        return 'sql_generation'
    else:
        return END


def route_after_auto_approve(state: AgentState) -> str:
    """Route after auto-approve (user mode only)."""
    if state.get('database_connected'):
        return 'query_execution'
    else:
        state['generic_mode'] = True
        return 'result_processing'


# ==========================================
# WORKFLOW BUILDER
# ==========================================

def create_sql_agent(
        google_api_key: Optional[str] = None,
        max_rows: int = 1000,
        query_timeout: int = 30,
        read_only: bool = True,
        mode: str = "user"
) -> StateGraph:
    """
    Create the SQL Query Agent workflow.

    Args:
        google_api_key: Google API key for Gemini
        max_rows: Maximum rows to return from queries
        query_timeout: Query timeout in seconds
        read_only: Only allow SELECT queries
        mode: 'developer' (human-in-loop) or 'user' (auto-approve)

    Returns:
        Compiled LangGraph application
    """
    logger.info("=" * 60)
    logger.info(f"CREATING WORKFLOW — Mode: {mode.upper()}")
    logger.info("=" * 60)

    api_key = google_api_key or os.getenv('GOOGLE_API_KEY')
    if not api_key:
        logger.warning("No Google API key — SQL generation will be limited")

    workflow = StateGraph(AgentState)

    # ── Add all nodes ──
    workflow.add_node("start", create_start_node())
    workflow.add_node("input_validation", create_input_validation_node())
    workflow.add_node("error_handler", create_error_handler_node())
    workflow.add_node("database_check", create_database_check_node())
    workflow.add_node("schema_retrieval", create_schema_retrieval_node())
    workflow.add_node("sql_generation", create_sql_generation_node(api_key=api_key))
    workflow.add_node("sql_validation", create_sql_validation_node())
    workflow.add_node("auto_approve", create_auto_approve_node())

    # Human review nodes — always added but only reachable in developer mode
    workflow.add_node("prepare_review", create_prepare_review_node())
    workflow.add_node("process_decision", create_process_decision_node())

    workflow.add_node("query_execution", create_query_execution_node(
        max_rows=max_rows,
        timeout_seconds=query_timeout,
        read_only=read_only
    ))
    workflow.add_node("result_processing", create_result_processing_node(api_key=api_key))

    # ── Entry point ──
    workflow.set_entry_point("start")

    # ── Sequential edges ──
    workflow.add_edge("start", "input_validation")
    workflow.add_edge("schema_retrieval", "sql_generation")
    workflow.add_edge("sql_generation", "sql_validation")
    workflow.add_edge("prepare_review", "process_decision")
    workflow.add_edge("query_execution", "result_processing")
    workflow.add_edge("result_processing", END)
    workflow.add_edge("error_handler", END)

    # ── Conditional edges ──
    workflow.add_conditional_edges(
        "input_validation",
        route_after_input_validation,
        {'database_check': 'database_check', 'error_handler': 'error_handler'}
    )
    workflow.add_conditional_edges(
        "database_check",
        route_after_database_check,
        {'schema_retrieval': 'schema_retrieval', 'sql_generation': 'sql_generation'}
    )
    workflow.add_conditional_edges(
        "sql_validation",
        route_after_sql_validation,
        {
            'prepare_review': 'prepare_review',   # developer mode
            'auto_approve': 'auto_approve',        # user mode
            'error_handler': 'error_handler'
        }
    )
    workflow.add_conditional_edges(
        "auto_approve",
        route_after_auto_approve,
        {'query_execution': 'query_execution', 'result_processing': 'result_processing'}
    )
    workflow.add_conditional_edges(
        "process_decision",
        route_after_decision,
        {
            'query_execution': 'query_execution',
            'sql_generation': 'sql_generation',
            'result_processing': 'result_processing',
            END: END
        }
    )

    # ── Compile ──
    memory = MemorySaver()

    if mode == "developer":
        # Developer mode: interrupt before process_decision for human review
        app = workflow.compile(
            checkpointer=memory,
            interrupt_before=["process_decision"]
        )
        logger.info("Compiled with interrupt at process_decision (developer mode)")
    else:
        # User mode: no interrupt — full pipeline runs automatically
        app = workflow.compile(checkpointer=memory)
        logger.info("Compiled without interrupt (user mode)")

    logger.info(f"Workflow ready — Mode: {mode}")
    return app


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def run_agent(
        agent,
        user_question: str,
        database_connection: Optional[str] = None,
        database_type: Optional[str] = None,
        session_id: Optional[str] = None,
        conversation_context: Optional[list] = None,
        turn_number: Optional[int] = None,
        mode: str = "user",
        auto_decision: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Run the SQL agent workflow.
    Used by FastAPI to execute the workflow for a given turn.
    """
    import uuid as _uuid

    if not session_id:
        session_id = f"session_{_uuid.uuid4().hex[:8]}"

    config = {"configurable": {"thread_id": session_id}}

    logger.info(f"Running agent — Session: {session_id} | Mode: {mode} | Turn: {turn_number}")

    initial_state = create_initial_state(
        user_question=user_question,
        database_connection=database_connection,
        database_type=database_type,
        session_id=session_id,
        conversation_context=conversation_context or [],
        mode=mode,
        turn_number=turn_number
    )

    # Run workflow
    for event in agent.stream(initial_state, config):
        node_name = list(event.keys())[0]
        logger.info(f"  Completed node: {node_name}")

    current_state = agent.get_state(config)

    # Developer mode: handle interrupt
    if (mode == "developer" and
        current_state.values.get('status') == 'awaiting_human_approval'):

        if auto_decision:
            agent.update_state(config, auto_decision)
            for event in agent.stream(None, config):
                node_name = list(event.keys())[0]
                logger.info(f"  Resumed: {node_name}")
            final_state = agent.get_state(config)
            return final_state.values
        else:
            # Return paused state for frontend to handle
            return {**current_state.values, 'awaiting_review': True}

    final_state = agent.get_state(config)
    return final_state.values


def resume_after_review(
        agent,
        session_id: str,
        decision: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Resume workflow after human review decision in developer mode.
    Called by FastAPI /review endpoint.
    """
    config = {"configurable": {"thread_id": session_id}}
    agent.update_state(config, decision)

    for event in agent.stream(None, config):
        node_name = list(event.keys())[0]
        logger.info(f"  Resumed: {node_name}")

    final_state = agent.get_state(config)
    return final_state.values
