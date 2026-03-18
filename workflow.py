
"""
workflow.py - Complete SQL Query Agent Workflow with FIXED VALIDATION BLOCKING

WHAT THIS FILE DOES:
====================
This is the MAIN file that ties all nodes together into a complete LangGraph workflow.

UPDATED WORKFLOW FLOW:
======================
START
  ↓
[Input Validation]
  ↓
Decision: Input Valid?
  ├─ YES → Continue
  └─ NO → [Error Handler] → END  ← Blocks here for invalid input
  ↓
[Database Check]
  ↓
Decision: Database Connected?
  ├─ YES → [Schema Retrieval] → [SQL Generation]
  └─ NO → [SQL Generation (Generic)]
  ↓
[SQL Validation]
  ↓
Decision: SQL Valid?
  ├─ YES → [Prepare Review]
  ├─ MINOR ISSUES → [Prepare Review] (with warnings)
  └─ CRITICAL ERRORS → [Error Handler] → END  ← Blocks here for bad SQL
  ↓
[Prepare Review]
  ↓
⏸ INTERRUPT (Human Review)
  ↓
[Process Decision]
  ↓
Decision: Human Decision?
  ├─ Approved/Edited → [Query Execution]
  ├─ Regenerate → Loop back to [SQL Generation]
  └─ Rejected → END
  ↓
[Result Processing + NL Response]
  ↓
END
"""

import os
from typing import Dict, Any, Optional
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

# Import state
from state import AgentState, create_initial_state

# Import all nodes
from start_node import create_start_node
from input_validation_node import create_input_validation_node
from database_check_node import create_database_check_node
from schema_retrieval_node import create_schema_retrieval_node
from sql_generation_node import create_sql_generation_node
from sql_validation_node import create_sql_validation_node
from human_review_node import create_prepare_review_node, create_process_decision_node
from query_execution_node import create_query_execution_node
from result_processing_node import create_result_processing_node

import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ==========================================
# NEW: ERROR HANDLING NODE
# ==========================================

def create_error_handler_node():
    """
    Node to handle validation failures and provide user feedback.
    """
    def error_handler(state: AgentState) -> AgentState:
        logger.info("=" * 60)
        logger.info("ERROR HANDLER NODE: Workflow terminated due to validation failure")
        logger.info("=" * 60)

        error_type = state.get('error_type', 'unknown')
        error_message = state.get('error_message', 'An error occurred')

        # Create user-friendly error response
        if error_type == 'invalid_input':
            intent_score = state.get('intent_score', 0)
            keyword_count = state.get('keyword_count', 0)

            final_response = f"""
# Invalid Input Detected

Your input: {state.get('user_question', 'N/A')}
Error: {error_message}
Your input does not appear to be a valid database-related question. It may be:
- Random text or gibberish
- Not related to data retrieval or database operations
- Missing context about what data you want


"""

        elif error_type == 'sql_validation_failed':
            validation_errors = state.get('validation_errors', [])
            errors_text = '\n'.join([f"   {i+1}. {err}" for i, err in enumerate(validation_errors)])

            final_response = f"""
# SQL Validation Failed
Generated SQL has critical errors and cannot be executed.
Validation Errors Found:
{errors_text}

"""

        else:
            final_response = f"""
# Workflow Error

Error Type: {error_type}
Error Message: {error_message}

An unexpected error occurred during workflow execution.
"""

        logger.info(f"Error Type: {error_type}")
        logger.info(f"Error Message: {error_message}")
        logger.info("=" * 60)

        return {
            'status': 'failed',
            'final_response': final_response,
            'error_handled': True
        }

    return error_handler


# ==========================================
# ROUTING FUNCTIONS
# ==========================================

def route_after_input_validation(state: AgentState) -> str:
    """
    Route after input validation.

    CRITICAL: This function receives the UPDATED state after the node executes.
    Check the 'input_validation_status' field to decide routing.

    Returns:
        'error_handler' if validation failed (rejected)
        'database_check' if validation passed
    """
    validation_status = state.get('input_validation_status')

    # Debug logging to see what we're getting
    logger.info(f"[ROUTING] input_validation_status = '{validation_status}'")
    logger.info(f"[ROUTING] validation_passed = {state.get('validation_passed')}")
    logger.info(f"[ROUTING] status = '{state.get('status')}'")

    # Check for rejection
    if validation_status == 'rejected':
        logger.error("✗ Input validation FAILED - terminating workflow")
        return 'error_handler'

    # Also check legacy fields for compatibility
    if state.get('validation_passed') == False:
        logger.error("✗ Input validation FAILED (legacy check) - terminating workflow")
        return 'error_handler'

    if state.get('status') == 'validation_failed':
        logger.error("✗ Input validation FAILED (status check) - terminating workflow")
        return 'error_handler'

    logger.info("✓ Input validation passed - continuing")
    return 'database_check'


def route_after_sql_validation(state: AgentState) -> str:
    """
    Route after SQL validation.

    Blocks workflow if SQL has critical errors.
    Allows workflow to continue with warnings for minor issues.
    """
    validation_errors = state.get('validation_errors', [])
    sql_valid = state.get('sql_valid', False)
    error_type = state.get('error_type')

    logger.info(f"[ROUTING] sql_valid = {sql_valid}")
    logger.info(f"[ROUTING] error_type = '{error_type}'")
    logger.info(f"[ROUTING] validation_errors count = {len(validation_errors)}")

    # If error_type is set, it means critical failure
    if error_type == 'sql_validation_failed':
        logger.error(f"✗ SQL validation FAILED - {len(validation_errors)} critical errors found")
        logger.error("  Blocking workflow to prevent execution of invalid SQL")
        return 'error_handler'

    # Define critical errors that should block execution
    critical_error_keywords = [
        'must start with SELECT',
        'Unbalanced',
        'Unclosed',
        'Invalid syntax',
        'forbidden operation',
        'not allowed in read-only mode',
        'DROP TABLE',
        'DROP DATABASE',
        'No SQL query'
    ]

    # Check for critical errors
    has_critical_error = False
    for error in validation_errors:
        if any(keyword in error for keyword in critical_error_keywords):
            has_critical_error = True
            break

    if has_critical_error and not sql_valid:
        logger.error(f"✗ SQL validation FAILED - {len(validation_errors)} critical errors found")
        logger.error("  Blocking workflow to prevent execution of invalid SQL")
        return 'error_handler'

    elif validation_errors:
        logger.warning(f" SQL validation passed with {len(validation_errors)} warnings")
        logger.info("  Continuing to review (human can decide)")
        return 'prepare_review'

    else:
        logger.info("✓ SQL validation passed - no errors")
        return 'prepare_review'


def route_after_database_check(state: AgentState) -> str:
    """
    Route after database check.

    If database connected → retrieve schema
    If no database → skip to SQL generation (generic mode)
    """
    if state.get('database_connected'):
        logger.info("✓ Database connected - retrieving schema")
        return 'schema_retrieval'
    else:
        logger.info("⊘ No database - generating generic SQL")
        return 'sql_generation'


def route_after_decision(state: AgentState) -> str:
    """
    Route after human decision processing.
    """
    status = state.get('human_approval_status')

    if status in ['approved', 'edited']:
        if state.get('database_connected'):
            logger.info("✓ Approved - executing query")
            return 'query_execution'
        else:
            logger.info("✓ Approved - no database, displaying generic SQL")
            state['generic_mode'] = True
            return 'result_processing'

    elif status == 'regenerate':
        logger.info(" Regenerating SQL...")
        return 'sql_generation'

    else:  # rejected or other
        logger.info(" Rejected - ending workflow")
        return END


# ==========================================
# WORKFLOW BUILDER
# ==========================================

def create_sql_agent(
        google_api_key: Optional[str] = None,
        max_rows: int = 1000,
        query_timeout: int = 30,
        read_only: bool = True
) -> StateGraph:
    """
    Create the complete SQL Query Agent workflow with FIXED VALIDATION BLOCKING.

    Args:
        google_api_key: Google API key for Gemini (or set GOOGLE_API_KEY env var)
        max_rows: Maximum rows to return from queries
        query_timeout: Query timeout in seconds
        read_only: Only allow SELECT queries

    Returns:
        Compiled LangGraph application with checkpointer
    """
    logger.info("=" * 60)
    logger.info("CREATING SQL QUERY AGENT WORKFLOW (FIXED)")
    logger.info("=" * 60)

    # Get API key
    api_key = google_api_key or os.getenv('GOOGLE_API_KEY')
    if not api_key:
        logger.warning(" No Google API key provided - some features will be limited")

    # Create workflow graph
    workflow = StateGraph(AgentState)

    # ==========================================
    # ADD NODES
    # ==========================================

    logger.info("Adding nodes to workflow...")

    # 1. Start node
    workflow.add_node("start", create_start_node())
    logger.info("  ✓ start")

    # 2. Input validation
    workflow.add_node("input_validation", create_input_validation_node())
    logger.info("  ✓ input_validation")

    # 3. NEW: Error handler
    workflow.add_node("error_handler", create_error_handler_node())
    logger.info("  ✓ error_handler (NEW)")

    # 4. Database check
    workflow.add_node("database_check", create_database_check_node())
    logger.info("  ✓ database_check")

    # 5. Schema retrieval
    workflow.add_node("schema_retrieval", create_schema_retrieval_node())
    logger.info("  ✓ schema_retrieval")

    # 6. SQL generation
    workflow.add_node("sql_generation", create_sql_generation_node(
        api_key=api_key
    ))
    logger.info("  ✓ sql_generation")

    # 7. SQL validation
    workflow.add_node("sql_validation", create_sql_validation_node())
    logger.info("  ✓ sql_validation")

    # 8. Prepare review
    workflow.add_node("prepare_review", create_prepare_review_node())
    logger.info("  ✓ prepare_review")

    # 9. Process decision
    workflow.add_node("process_decision", create_process_decision_node())
    logger.info("  ✓ process_decision")

    # 10. Query execution
    workflow.add_node("query_execution", create_query_execution_node(
        max_rows=max_rows,
        timeout_seconds=query_timeout,
        read_only=read_only
    ))
    logger.info("  ✓ query_execution")

    # 11. Result processing + NL response
    workflow.add_node("result_processing", create_result_processing_node(
        api_key=api_key
    ))
    logger.info("  ✓ result_processing")

    # ==========================================
    # SET ENTRY POINT
    # ==========================================

    workflow.set_entry_point("start")
    logger.info("\n✓ Entry point: start")

    # ==========================================
    # ADD EDGES (Sequential)
    # ==========================================

    logger.info("\nAdding sequential edges...")

    workflow.add_edge("start", "input_validation")
    # NOTE: input_validation → database_check is now CONDITIONAL (see below)
    workflow.add_edge("schema_retrieval", "sql_generation")
    workflow.add_edge("sql_generation", "sql_validation")
    # NOTE: sql_validation → prepare_review is now CONDITIONAL (see below)
    workflow.add_edge("prepare_review", "process_decision")
    workflow.add_edge("query_execution", "result_processing")
    workflow.add_edge("result_processing", END)
    workflow.add_edge("error_handler", END)  # NEW: Error handler terminates workflow

    logger.info("  ✓ Sequential edges added")

    # ==========================================
    # ADD CONDITIONAL EDGES (Routing)
    # ==========================================

    logger.info("\nAdding conditional edges...")

    # NEW: After input validation - block on invalid input
    workflow.add_conditional_edges(
        "input_validation",
        route_after_input_validation,
        {
            'database_check': 'database_check',
            'error_handler': 'error_handler'
        }
    )
    logger.info("  ✓ input_validation → database_check | error_handler (NEW)")

    # After database check: route based on connection
    workflow.add_conditional_edges(
        "database_check",
        route_after_database_check,
        {
            'schema_retrieval': 'schema_retrieval',
            'sql_generation': 'sql_generation'
        }
    )
    logger.info("  ✓ database_check → schema_retrieval | sql_generation")

    # NEW: After SQL validation - block on critical errors
    workflow.add_conditional_edges(
        "sql_validation",
        route_after_sql_validation,
        {
            'prepare_review': 'prepare_review',
            'error_handler': 'error_handler'
        }
    )
    logger.info("  ✓ sql_validation → prepare_review | error_handler (NEW)")

    # After decision: route based on human choice
    workflow.add_conditional_edges(
        "process_decision",
        route_after_decision,
        {
            'query_execution': 'query_execution',
            'sql_generation': 'sql_generation',  # Regenerate
            'result_processing': 'result_processing',  # Generic SQL (no execution)
            END: END  # Rejected
        }
    )
    logger.info("  ✓ process_decision → query_execution | sql_generation | result_processing | END")

    # ==========================================
    # COMPILE WORKFLOW
    # ==========================================

    logger.info("\nCompiling workflow with checkpointer...")

    # Create checkpointer for state persistence (required for interrupts)
    memory = MemorySaver()

    # Compile workflow with interrupt
    app = workflow.compile(
        checkpointer=memory,
        interrupt_before=["process_decision"]  # ⏸ PAUSE HERE for human review
    )

    logger.info("✓ Workflow compiled with interrupt at 'process_decision'")

    logger.info("\n" + "=" * 60)
    logger.info("SQL QUERY AGENT WORKFLOW CREATED (FIXED)")
    logger.info("=" * 60)
    logger.info("\nWorkflow nodes: 11 (added error_handler)")
    logger.info("Validation blocking: ENABLED ✓")
    logger.info("Interrupt points: 1 (process_decision)")
    logger.info("API key configured: " + ("Yes" if api_key else "No"))
    logger.info("Read-only mode: " + ("Yes" if read_only else "No"))
    logger.info("=" * 60 + "\n")

    return app


# ==========================================
# HELPER FUNCTIONS FOR RUNNING WORKFLOW
# ==========================================

def run_agent(
        agent,
        user_question: str,
        database_connection: Optional[str] = None,
        database_type: Optional[str] = None,
        session_id: Optional[str] = None,
        auto_decision: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Run the SQL agent workflow (with automatic human decision).
    """
    import uuid

    # Generate session ID if not provided
    if not session_id:
        session_id = f"session_{uuid.uuid4().hex[:8]}"

    config = {"configurable": {"thread_id": session_id}}

    logger.info("=" * 60)
    logger.info(f"RUNNING SQL AGENT - Session: {session_id}")
    logger.info("=" * 60)
    logger.info(f"Question: {user_question[:80]}...")
    logger.info(f"Database: {database_connection[:50] if database_connection else 'None (generic mode)'}...")
    logger.info("=" * 60 + "\n")

    # Create initial state
    initial_state = create_initial_state(
        user_question=user_question,
        database_connection=database_connection,
        database_type=database_type,
        session_id=session_id
    )

    # Run workflow until interrupt
    logger.info(" Starting workflow...\n")

    for event in agent.stream(initial_state, config):
        node_name = list(event.keys())[0]
        logger.info(f"✓ Completed: {node_name}")

    # Get current state (at interrupt or completion)
    current_state = agent.get_state(config)

    # Check if workflow failed early
    if current_state.values.get('status') == 'failed':
        logger.error("\n Workflow terminated due to validation failure")
        return current_state.values

    # Check if we're at interrupt
    if current_state.values.get('status') == 'awaiting_human_approval':
        logger.info("\n️ Workflow paused for human review")

        # If auto_decision provided, apply it
        if auto_decision:
            logger.info(f"✓ Auto-decision: {auto_decision.get('human_approval_status')}")
            agent.update_state(config, auto_decision)

            # Resume workflow
            logger.info("\n Resuming workflow...\n")
            for event in agent.stream(None, config):
                node_name = list(event.keys())[0]
                logger.info(f"✓ Completed: {node_name}")
        else:
            logger.info("\n Workflow paused - use agent.update_state() to resume")
            logger.info("   Example: agent.update_state(config, {'human_approval_status': 'approved'})")
            return current_state.values

    # Get final state
    final_state = agent.get_state(config)

    logger.info("\n" + "=" * 60)
    logger.info("WORKFLOW COMPLETE")
    logger.info("=" * 60)
    logger.info(f"Status: {final_state.values.get('status')}")

    # Show generated SQL if available
    if final_state.values.get('generated_sql'):
        logger.info("\nGenerated SQL:")
        logger.info("-" * 60)
        logger.info(final_state.values.get('generated_sql'))
        logger.info("-" * 60)

    # Show execution results if available
    if final_state.values.get('database_connected'):
        logger.info(f"Result Count: {final_state.values.get('result_count', 'N/A')}")
        execution_time = final_state.values.get('execution_time')
        if execution_time is not None:
            logger.info(f"Execution Time: {execution_time:.3f}s")
    else:
        logger.info("Mode: Generic SQL (no database execution)")

    logger.info("=" * 60 + "\n")

    return final_state.values


def run_agent_interactive(
        agent,
        user_question: str,
        database_connection: Optional[str] = None,
        database_type: Optional[str] = None
) -> Dict[str, Any]:
    """
    Run agent with interactive CLI-based human review.
    """
    import uuid

    session_id = f"session_{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": session_id}}

    logger.info("\n" + "=" * 60)
    logger.info("SQL AGENT - INTERACTIVE MODE")
    logger.info("=" * 60)
    logger.info(f"Question: {user_question}")
    logger.info("=" * 60 + "\n")

    # Create initial state
    initial_state = create_initial_state(
        user_question=user_question,
        database_connection=database_connection,
        database_type=database_type,
        session_id=session_id
    )

    # Run until interrupt
    logger.info("▶ Starting workflow...\n")
    for event in agent.stream(initial_state, config):
        node_name = list(event.keys())[0]
        logger.info(f"✓ {node_name}")

    # LOOP: Keep handling interrupts until workflow completes
    while True:
        # Check current state
        current_state = agent.get_state(config)

        # Check if workflow failed
        if current_state.values.get('status') == 'failed':
            print("\n" + "=" * 60)
            print(" WORKFLOW FAILED")
            print("=" * 60)
            print(current_state.values.get('final_response', 'Workflow failed'))
            print("=" * 60 + "\n")
            return current_state.values

        # If NOT at interrupt, workflow is complete
        if current_state.values.get('status') != 'awaiting_human_approval':
            logger.info("\n✓ Workflow completed - no more interrupts")
            break

        # Get review summary
        review_summary = current_state.values.get('review_summary', '')
        print("\n" + review_summary)

        # Get user input
        print("\n➤ Enter your decision (1-4): ", end='')
        choice = input().strip()

        decision = {}
        if choice == '1':
            decision = {'human_approval_status': 'approved', 'human_feedback': 'Approved'}
        elif choice == '2':
            print("Enter edited SQL: ")
            edited = input().strip()
            decision = {'human_approval_status': 'edited', 'edited_sql': edited, 'human_feedback': 'Edited'}
        elif choice == '3':
            decision = {'human_approval_status': 'regenerate', 'human_feedback': 'Regenerate'}
        elif choice == '4':
            decision = {'human_approval_status': 'rejected', 'human_feedback': 'Rejected'}
        else:
            decision = {'human_approval_status': 'rejected', 'human_feedback': 'Invalid choice'}

        # Resume with decision
        agent.update_state(config, decision)

        logger.info("\n Resuming workflow...\n")
        for event in agent.stream(None, config):
            node_name = list(event.keys())[0]
            logger.info(f"✓ {node_name}")

    # Get final result
    final_state = agent.get_state(config)

    print("\n" + "=" * 60)
    print("FINAL RESPONSE:")
    print("=" * 60)
    print(final_state.values.get('final_response', 'No response generated'))
    print("=" * 60 + "\n")

    return final_state.values
# ==========================================
# EXAMPLE USAGE
# ==========================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("SQL QUERY AGENT - MANUAL MODE")
    print("=" * 60)

    # Runtime input
    user_question = input("\nEnter your question: ").strip()

    use_db = input("Use database? (y/n): ").strip().lower()
    database_connection = None
    database_type = None

    if use_db == "y":
        database_connection = input("Enter DB connection string: ").strip()
        database_type = input("Enter DB type (postgresql/mysql/sqlite): ").strip()

    agent = create_sql_agent()

    # Run in interactive mode (real human interruption)
    run_agent_interactive(
        agent=agent,
        user_question=user_question,
        database_connection=database_connection,
        database_type=database_type
    )

"""

DB 
sqlite:///C:/Users/malya/Downloads/European_football.sqlite
sqlite:///C:/Users/malya/Downloads/tennis.sqlite
sqlite:///C:/Users/malya/Downloads/movie.sqlite
sqlite:///C:/Users/malya/Downloads/sports_league.sqlite
"sqlite:///C:/Users/malya/Downloads/database.sqlite/database.sqlite"
sqlite:///C:/Users/malya/Downloads/test.sqlite
sqlite:///C:/Users/malya/Downloads/sqlite-sakila.db
"sqlite:///C:/Users/malya/Downloads/university.db"
mysql+pymysql://root:root@127.0.0.1:3307/betaempower
if __name__ == "__main__":

    #Example usage of the SQL Query Agent.
    ""

    print("\n" + "=" * 80)
    print("SQL QUERY AGENT - Example Usage")
    print("=" * 80)
    
    # Example 1: Generic SQL (no database)
    print("\n1. EXAMPLE 1: Generic SQL Generation (no database)")
    print("-" * 80)

    agent = create_sql_agent()

    result1 = run_agent(
        agent=agent,
        user_question="Show me the name of top 5 employees who have highest salary and job title is manager",
        auto_decision={'human_approval_status': 'approved', 'human_feedback': 'Looks good'}
    )

    print("\nGenerated SQL:")
    print(result1.get('generated_sql') or 'N/A')
    print("\nResponse:")
    response = result1.get('final_response') or 'N/A'
    if len(response) > 200:
        print(response[:200] + "...")
    else:
        print(response)
    
    # Example 2: With database (uncomment and update connection string)

    print("2. EXAMPLE 2: With Database Connection")
    print("-" * 80)
    agent = create_sql_agent()

    result2 = run_agent(
        agent=agent,
        user_question="Show top 10 customers by revenue",
        database_connection="postgresql://user:pass@localhost/sales",
        database_type="postgresql",
        auto_decision={'human_approval_status': 'approved'}
    )

    print("\nFinal Response:")
    print(result2.get('final_response', 'N/A'))

    #Example 3: Interactive mode (real human review)
    print("\n3. EXAMPLE 3: Interactive Mode")
    print("-" * 80)
    
    result3 = run_agent_interactive(
        agent=agent,
        user_question="List all products with price > 100"
    )
    
    print("\n" + "=" * 80)
    print(" Examples complete!")
    print("=" * 80)
    print("\nTo use in your code:")
    print("  from workflow import create_sql_agent, run_agent")
    print("  agent = create_sql_agent()")
    print("  result = run_agent(agent, 'Your question here')")
    print("  print(result['final_response'])")
    print("=" * 80 + "\n")
    
"""