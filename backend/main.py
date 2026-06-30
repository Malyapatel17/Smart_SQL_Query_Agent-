"""
main.py - FastAPI Backend for SQL Query Agent

Endpoints:
  POST   /session/start                          — Create session
  GET    /session/{session_id}/status            — Session status
  POST   /session/{session_id}/query             — Run query
  POST   /session/{session_id}/review            — Submit human review (developer mode)
  POST   /session/{session_id}/change-database   — Change DB mid-session
  DELETE /session/{session_id}                   — End session
  GET    /session/{session_id}/export/{exec_id}  — Download Excel

Run with: 


"""

import asyncio
import io
import os
import logging
from datetime import datetime, UTC
from typing import Optional, Dict, Any

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from backend.session_manager import manager
from backend.session_store import store
from backend.workflow import create_sql_agent, run_agent, resume_after_review

# Excel export
try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False
    logging.warning("openpyxl not installed — Excel export disabled")

from dotenv import load_dotenv
load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ── FastAPI app ──
app = FastAPI(
    title="SQL Query Agent API",
    description="Natural language to SQL with session management",
    version="1.0.0"
)

# ── CORS — allow the frontend origin ──
# Read from FRONTEND_URL so the allowed origin can change per environment
# (Docker, staging, prod). Falls back to the local Next.js dev server so
# running outside Docker keeps working unchanged.
frontend_url = os.getenv("FRONTEND_URL", "http://localhost:3000")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[frontend_url, "http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Workflow instances — one per mode ──
# Created once at startup and reused
_agents: Dict[str, Any] = {}

def get_agent(mode: str):
    """Get or create a workflow agent for the given mode."""
    if mode not in _agents:
        _agents[mode] = create_sql_agent(
            google_api_key=os.getenv('GOOGLE_API_KEY'),
            max_rows=1000,
            query_timeout=30,
            read_only=True,
            mode=mode
        )
        logger.info(f"Created agent for mode: {mode}")
    return _agents[mode]


# ==========================================
# BACKGROUND TASKS
# ==========================================

async def cleanup_sessions_periodically():
    """Background task: clean expired sessions every 10 minutes."""
    while True:
        await asyncio.sleep(600)
        store.cleanup_expired()


@app.on_event("startup")
async def startup_event():
    asyncio.create_task(cleanup_sessions_periodically())
    # Pre-create both agents at startup
    get_agent("user")
    get_agent("developer")
    logger.info("SQL Agent API started")


# ==========================================
# REQUEST / RESPONSE MODELS
# ==========================================

class StartSessionRequest(BaseModel):
    database_connection: str
    database_type: str
    mode: str = "user"  # 'user' | 'developer'


class StartSessionResponse(BaseModel):
    session_id: str
    mode: str
    database_type: str
    database_name: str
    table_count: int
    turn_limit: int
    message: str


class QueryRequest(BaseModel):
    question: str


class ReviewRequest(BaseModel):
    decision: str           # 'approved' | 'edited' | 'regenerate' | 'rejected'
    edited_sql: Optional[str] = None
    feedback: Optional[str] = None


class ChangeDatabaseRequest(BaseModel):
    database_connection: str
    database_type: str


# ==========================================
# HELPER: Build API response from workflow state
# ==========================================

def build_query_response(final_state: Dict[str, Any], turns_remaining: int, warn: bool) -> Dict[str, Any]:
    """Convert final workflow state to API response."""
    response_data = final_state.get('response_data') or {}

    return {
        "status": final_state.get('status', 'completed'),
        "response_type": final_state.get('response_type', 'error'),
        "explanation": response_data.get('explanation', ''),
        "result_summary": final_state.get('result_summary', ''),
        "columns": response_data.get('columns', []),
        "sample_rows": response_data.get('sample_rows', []),
        "full_data": response_data.get('full_data', []),
        "total_rows": response_data.get('total_rows', 0),
        "generated_sql": final_state.get('generated_sql', ''),
        "execution_time": final_state.get('execution_time') or 0.0,
        "execution_id": final_state.get('execution_id'),
        "turns_remaining": turns_remaining,
        "warn": warn,
        "error_message": final_state.get('error_message'),
        # Developer mode fields
        "awaiting_review": final_state.get('awaiting_review', False),
        "review_summary": final_state.get('review_summary'),
        "llm_confidence": final_state.get('llm_confidence'),
        "validation_warnings": final_state.get('validation_warnings', [])
    }


# ==========================================
# ENDPOINTS
# ==========================================

@app.get("/health")
async def health():
    return {"status": "ok", "active_sessions": store.active_count()}


@app.post("/session/start", response_model=StartSessionResponse)
async def start_session(request: StartSessionRequest):
    """
    Create a new session.
    Validates DB connection and returns session_id.
    """
    # Validate mode
    if request.mode not in ("user", "developer"):
        raise HTTPException(400, "mode must be 'user' or 'developer'")

    # Validate DB connection format with a quick connectivity test
    from backend.database_check_node import DatabaseCheckNode
    checker = DatabaseCheckNode()

    logger.info(f"Testing DB connection: {request.database_type}")
    success, error_msg, metadata = checker.test_database_connection(
        request.database_connection,
        request.database_type
    )

    if not success:
        raise HTTPException(400, f"Database connection failed: {error_msg}")

    # Create session
    record, session_id = manager.create_session(
        mode=request.mode,
        database_connection=request.database_connection,
        database_type=request.database_type,
        database_metadata=metadata or {}
    )

    db_name = (metadata or {}).get('database_name', request.database_type)
    table_count = (metadata or {}).get('table_count', 0)

    return StartSessionResponse(
        session_id=session_id,
        mode=record.mode,
        database_type=request.database_type,
        database_name=db_name,
        table_count=table_count,
        turn_limit=record.turn_limit,
        message=f"Connected to {db_name}. {table_count} tables found. You have {record.turn_limit} questions this session."
    )


@app.get("/session/{session_id}/status")
async def get_session_status(session_id: str):
    """Get current session status."""
    status = manager.get_status(session_id)
    if not status:
        raise HTTPException(404, "Session not found")
    return status


@app.post("/session/{session_id}/query")
async def run_query(session_id: str, request: QueryRequest):
    """
    Main query endpoint.
    Validates session, loads context, runs LangGraph workflow.
    """
    # Validate session
    is_valid, error_msg, record = manager.validate_session(session_id)
    if not is_valid:
        raise HTTPException(400, error_msg)

    # Load context for this turn
    context = manager.get_session_context(session_id)
    if not context:
        raise HTTPException(400, "Failed to load session context")

    logger.info(f"Query — Session: {session_id} | Turn: {context['turn_number']} | Mode: {context['mode']}")
    logger.info(f"Context turns injected: {len(context['conversation_context'])}")

    # Get appropriate agent
    agent = get_agent(context['mode'])

    # Run workflow
    try:
        final_state = run_agent(
            agent=agent,
            user_question=request.question,
            database_connection=context['database_connection'],
            database_type=context['database_type'],
            session_id=session_id,
            conversation_context=context['conversation_context'],
            turn_number=context['turn_number'],
            mode=context['mode']
        )
    except Exception as e:
        logger.error(f"Workflow error: {str(e)}", exc_info=True)
        raise HTTPException(500, f"Workflow execution failed: {str(e)}")

    # Check if paused for human review (developer mode)
    if final_state.get('awaiting_review'):
        # Don't save turn yet — waiting for human decision
        return {
            **build_query_response(final_state, context['turns_remaining'], record.turns_remaining == 1),
            "awaiting_review": True,
            "review_summary": final_state.get('review_summary', ''),
            "generated_sql": final_state.get('generated_sql', ''),
            "llm_confidence": final_state.get('llm_confidence', 0.0),
            "validation_warnings": final_state.get('validation_warnings', [])
        }

    # Save completed turn to session
    if final_state.get('status') not in ('failed',):
        manager.save_turn_result(session_id, request.question, final_state)

    # Get updated session status
    updated_record = store.get(session_id)
    turns_remaining = updated_record.turns_remaining if updated_record else 0
    warn = turns_remaining == 1

    return build_query_response(final_state, turns_remaining, warn)


@app.post("/session/{session_id}/review")
async def submit_review(session_id: str, request: ReviewRequest):
    """
    Submit human review decision (developer mode only).
    Resumes the paused workflow.
    """
    record = store.get(session_id)
    if not record:
        raise HTTPException(404, "Session not found")

    if record.mode != "developer":
        raise HTTPException(400, "Review endpoint only available in developer mode")

    if request.decision not in ("approved", "edited", "regenerate", "rejected"):
        raise HTTPException(400, "decision must be: approved | edited | regenerate | rejected")

    if request.decision == "edited" and not request.edited_sql:
        raise HTTPException(400, "edited_sql required when decision is 'edited'")

    # Build decision state update
    decision = {
        "human_approval_status": request.decision,
        "human_feedback": request.feedback or "",
    }
    if request.decision == "edited":
        decision["edited_sql"] = request.edited_sql

    # Resume workflow
    agent = get_agent("developer")
    try:
        final_state = resume_after_review(agent, session_id, decision)
    except Exception as e:
        logger.error(f"Resume error: {str(e)}", exc_info=True)
        raise HTTPException(500, f"Failed to resume workflow: {str(e)}")

    # Save turn if completed
    if final_state.get('status') not in ('failed', 'rejected'):
        question = final_state.get('user_question', '')
        manager.save_turn_result(session_id, question, final_state)

    updated_record = store.get(session_id)
    turns_remaining = updated_record.turns_remaining if updated_record else 0

    return build_query_response(final_state, turns_remaining, turns_remaining == 1)


@app.post("/session/{session_id}/change-database")
async def change_database(session_id: str, request: ChangeDatabaseRequest):
    """
    Change database mid-session.
    Deletes current session, creates new one.
    """
    # Validate new connection
    from backend.database_check_node import DatabaseCheckNode
    checker = DatabaseCheckNode()
    success, error_msg, metadata = checker.test_database_connection(
        request.database_connection,
        request.database_type
    )
    if not success:
        raise HTTPException(400, f"New database connection failed: {error_msg}")

    # Get current session mode
    old_record = store.get(session_id)
    mode = old_record.mode if old_record else "user"

    # Change database (deletes old, creates new)
    new_record, new_session_id = manager.change_database(
        old_session_id=session_id,
        mode=mode,
        database_connection=request.database_connection,
        database_type=request.database_type,
        database_metadata=metadata or {}
    )

    return {
        "new_session_id": new_session_id,
        "database_type": request.database_type,
        "database_name": (metadata or {}).get('database_name', ''),
        "message": f"Database changed. New session started: {new_session_id}"
    }


@app.delete("/session/{session_id}")
async def end_session(session_id: str):
    """Manually end a session."""
    success = manager.terminate_session(session_id)
    if not success:
        raise HTTPException(404, "Session not found")
    return {"message": "Session ended", "session_id": session_id}


@app.get("/session/{session_id}/export/{execution_id}")
async def export_to_excel(session_id: str, execution_id: str):
    """
    Generate and stream Excel file for query results.
    Only works within 10 minutes of the original query.
    """
    if not OPENPYXL_AVAILABLE:
        raise HTTPException(500, "Excel export unavailable — openpyxl not installed")

    entry = manager.get_export_data(session_id, execution_id)
    if not entry:
        raise HTTPException(
            404,
            "Export data not found or expired (10 minute limit). Please run the query again."
        )

    # Build Excel file
    wb = openpyxl.Workbook()

    # ── Sheet 1: Data ──
    ws_data = wb.active
    ws_data.title = "Data"

    # Header styling
    header_fill = PatternFill("solid", fgColor="1E3A5F")
    header_font = Font(color="FFFFFF", bold=True)

    if entry.columns:
        for col_idx, col_name in enumerate(entry.columns, 1):
            cell = ws_data.cell(row=1, column=col_idx, value=col_name)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")

    # Data rows
    for row_idx, row in enumerate(entry.results, 2):
        for col_idx, col_name in enumerate(entry.columns, 1):
            ws_data.cell(row=row_idx, column=col_idx, value=row.get(col_name))

    # Auto-fit column widths (approximate)
    for col_idx, col_name in enumerate(entry.columns, 1):
        max_len = max(
            len(str(col_name)),
            max((len(str(row.get(col_name, ''))) for row in entry.results[:50]), default=0)
        )
        ws_data.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = min(max_len + 4, 50)

    # ── Sheet 2: Query Info ──
    ws_info = wb.create_sheet("Query Info")
    ws_info.column_dimensions['A'].width = 20
    ws_info.column_dimensions['B'].width = 80

    info_rows = [
        ("Question", entry.question),
        ("SQL Query", entry.sql),
        ("Total Rows", entry.total_rows),
        ("Exported At", datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")),
        ("Session ID", session_id),
        ("Execution ID", execution_id),
    ]

    label_font = Font(bold=True)
    for row_idx, (label, value) in enumerate(info_rows, 1):
        ws_info.cell(row=row_idx, column=1, value=label).font = label_font
        cell = ws_info.cell(row=row_idx, column=2, value=str(value))
        cell.alignment = Alignment(wrap_text=True)

    # Stream as file download
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    filename = f"query_results_{execution_id[:8]}.xlsx"
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )
