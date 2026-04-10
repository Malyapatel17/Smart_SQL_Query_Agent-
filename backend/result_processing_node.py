"""
result_processing_node.py - PHASE 1 REWRITE

KEY CHANGES FROM PREVIOUS VERSION:
====================================
1. Returns structured response_data dict instead of raw string
2. LLM token optimization — LLM only sees sample rows, not full dataset
3. Response type thresholds:
   - 0 rows       → empty
   - 1 row        → oneliner (stat card)
   - 2-5 rows     → small_table (full inline)
   - 6-100 rows   → medium_table (5-row preview + popup)
   - >100 rows    → large_table (explanation + Excel export only)
4. Generates result_summary (1 sentence) for session memory
5. Generates execution_id for Excel export caching
"""

from typing import Dict, List, Any, Optional
from backend.state import AgentState
import logging
import json
import uuid
import os
from dotenv import load_dotenv
load_dotenv()

try:
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_google_genai import ChatGoogleGenerativeAI
    LANGCHAIN_AVAILABLE = True
except ImportError:
    LANGCHAIN_AVAILABLE = False
    logging.warning("LangChain not available")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Row count thresholds
THRESHOLD_ONELINER = 1
THRESHOLD_SMALL = 5
THRESHOLD_MEDIUM = 100


class ResultProcessingNode:
    """
    Result Processing Node — Phase 1.

    Determines response_type based on row count, optimizes token usage,
    and returns structured response_data for the frontend.
    """

    def __init__(
            self,
            llm_provider: str = "google",
            model_name: str = "gemini-2.5-flash-lite",
            api_key: Optional[str] = None,
            sample_rows_for_llm: int = 5
    ):
        self.llm_provider = llm_provider
        self.model_name = model_name
        self.sample_rows_for_llm = sample_rows_for_llm
        self.api_key = api_key or os.getenv('GOOGLE_API_KEY')

        if LANGCHAIN_AVAILABLE and self.api_key:
            self.llm = self._initialize_llm()
        else:
            self.llm = None
            logger.warning("LLM not available — using fallback formatting")

    def _initialize_llm(self):
        try:
            return ChatGoogleGenerativeAI(
                model=self.model_name,
                temperature=0.3,
                google_api_key=self.api_key
            )
        except Exception as e:
            logger.error(f"LLM initialization failed: {str(e)}")
            return None

    def _determine_response_type(self, total_rows: int, database_connected: bool) -> str:
        """Determine response type based on row count."""
        if not database_connected:
            return "generic"
        if total_rows == 0:
            return "empty"
        if total_rows == THRESHOLD_ONELINER:
            return "oneliner"
        if total_rows <= THRESHOLD_SMALL:
            return "small_table"
        if total_rows <= THRESHOLD_MEDIUM:
            return "medium_table"
        return "large_table"

    def _get_llm_explanation(
            self,
            user_question: str,
            sql_query: str,
            response_type: str,
            results: List[Dict],
            total_rows: int,
            columns: List[str]
    ) -> Dict[str, str]:
        """
        Get LLM explanation and one-sentence summary.

        TOKEN OPTIMIZATION:
        - small_table/oneliner: send all rows (max 5, cheap)
        - medium_table: send first 5 rows only
        - large_table: send column names + first 3 rows + total count only
        - LLM never sees full dataset for medium/large
        """
        if not self.llm:
            return self._fallback_explanation(response_type, total_rows, results, columns)

        # Determine how many rows to send to LLM
        if response_type in ("oneliner", "small_table"):
            llm_rows = results
        elif response_type == "medium_table":
            llm_rows = results[:self.sample_rows_for_llm]
        else:  # large_table
            llm_rows = results[:3]

        rows_json = json.dumps(llm_rows, indent=2, default=str)

        system_prompt = f"""You are a data analyst assistant. Analyze query results and respond in JSON.

User Question: {user_question}
Response Type: {response_type}
Total Rows: {total_rows}
Columns: {', '.join(columns)}
Sample Data (first {len(llm_rows)} rows):
{rows_json}

Return ONLY valid JSON with exactly these two fields:
{{
  "explanation": "2-3 sentence explanation answering the user's question directly. Mention key findings. For large_table (>100 rows), explain what the data contains and recommend downloading via Excel. Do NOT use asterisks.",
  "result_summary": "One sentence summary for memory storage. Example: Found 87 customers with revenue above $10K, led by Acme Corp."
}}

Rules:
- explanation: Direct, insightful, no asterisks (*), no markdown headers
- result_summary: Exactly one sentence, factual
- Return ONLY the JSON object, no other text"""

        try:
            response = self.llm.invoke(system_prompt)
            content = response.content.strip()
            # Strip markdown fences if present
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
            parsed = json.loads(content.strip())
            return {
                "explanation": parsed.get("explanation", ""),
                "result_summary": parsed.get("result_summary", "")
            }
        except Exception as e:
            logger.error(f"LLM explanation failed: {str(e)}")
            return self._fallback_explanation(response_type, total_rows, results, columns)

    def _fallback_explanation(
            self,
            response_type: str,
            total_rows: int,
            results: List[Dict],
            columns: List[str]
    ) -> Dict[str, str]:
        """Fallback explanation without LLM."""
        if response_type == "empty":
            return {
                "explanation": "No results found for your query. Try adjusting your filters or check if the data exists.",
                "result_summary": "Query returned no results."
            }
        if response_type == "oneliner":
            vals = list(results[0].values()) if results else []
            return {
                "explanation": f"Query returned 1 result with values: {', '.join(str(v) for v in vals)}.",
                "result_summary": f"Single result: {', '.join(str(v) for v in vals[:3])}."
            }
        if response_type == "large_table":
            return {
                "explanation": f"Query returned {total_rows:,} rows across {len(columns)} columns. This is a large dataset — use the Excel export button to download and explore the full results.",
                "result_summary": f"Large query returned {total_rows:,} rows."
            }
        return {
            "explanation": f"Query returned {total_rows} rows.",
            "result_summary": f"Found {total_rows} rows."
        }

    def _get_llm_generic_explanation(self, user_question: str, sql_query: str) -> Dict[str, str]:
        """Get explanation for generic SQL (no database connected)."""
        if not self.llm:
            return {
                "explanation": "SQL query generated. Please verify table and column names match your schema before running.",
                "result_summary": "Generic SQL generated."
            }

        prompt = f"""You are a SQL expert. Explain this generated SQL query briefly.

User Question: {user_question}
SQL Query: {sql_query}

Return ONLY valid JSON:
{{
  "explanation": "2-3 sentence explanation of what this SQL does. Mention it was generated without a real schema and table/column names should be verified.",
  "result_summary": "Generic SQL generated for: [brief description]."
}}"""

        try:
            response = self.llm.invoke(prompt)
            content = response.content.strip()
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
            parsed = json.loads(content.strip())
            return {
                "explanation": parsed.get("explanation", ""),
                "result_summary": parsed.get("result_summary", "")
            }
        except Exception as e:
            logger.error(f"Generic explanation failed: {str(e)}")
            return {
                "explanation": "SQL query generated without access to your database. Please verify table and column names match your actual schema.",
                "result_summary": "Generic SQL generated."
            }

    def __call__(self, state: AgentState) -> AgentState:
        """Execute result processing with structured output."""
        logger.info("=" * 60)
        logger.info("RESULT PROCESSING NODE (PHASE 1)")
        logger.info("=" * 60)

        try:
            state['current_node'] = 'result_processing'
            state['status'] = 'processing_results'

            database_connected = state.get('database_connected', False)
            user_question = state.get('user_question', '')
            sql_query = state.get('generated_sql', '')
            execution_time = state.get('execution_time', 0.0)

            # Generate execution_id for Excel export caching
            exec_id = f"exec_{uuid.uuid4().hex[:12]}"
            state['execution_id'] = exec_id

            # ── GENERIC MODE (no database) ──
            if not database_connected:
                logger.info("Generic mode — no database execution")
                llm_result = self._get_llm_generic_explanation(user_question, sql_query)

                response_data = {
                    "response_type": "generic",
                    "explanation": llm_result["explanation"],
                    "result_summary": llm_result["result_summary"],
                    "columns": [],
                    "sample_rows": [],
                    "full_data": [],
                    "total_rows": 0,
                    "generated_sql": sql_query,
                    "execution_time": 0.0,
                    "execution_id": exec_id
                }

                state['response_type'] = "generic"
                state['response_data'] = response_data
                state['result_summary'] = llm_result["result_summary"]
                # Legacy compatibility
                state['final_response'] = llm_result["explanation"]
                state['status'] = 'completed'
                logger.info("Generic response prepared")
                return state

            # ── EXECUTION MODE (database connected) ──

            # PHASE 1 FIX: If SQL generation failed (no SQL), surface that error
            # directly instead of crashing in result processing.
            if not state.get('generated_sql'):
                sql_error_msg = state.get('error_message') or "SQL could not be generated for your question."
                response_data = {
                    "response_type": "error",
                    "explanation": sql_error_msg,
                    "result_summary": "SQL generation failed.",
                    "columns": [],
                    "sample_rows": [],
                    "full_data": [],
                    "total_rows": 0,
                    "generated_sql": "",
                    "execution_time": 0.0,
                    "execution_id": exec_id
                }
                state['response_type'] = "error"
                state['response_data'] = response_data
                state['result_summary'] = "SQL generation failed."
                state['final_response'] = sql_error_msg
                state['status'] = 'completed'
                logger.info(f"SQL generation error surfaced to user: {sql_error_msg}")
                return state

            results = state.get('query_results') or []
            # PHASE 1 FIX: result_count can be None when SQL failed — always default to 0
            total_rows = state.get('result_count') or len(results)
            columns = list(results[0].keys()) if results else []

            response_type = self._determine_response_type(total_rows, database_connected)
            logger.info(f"Response type: {response_type} ({total_rows} rows)")

            # Handle error case
            if state.get('execution_error'):
                response_data = {
                    "response_type": "error",
                    "explanation": f"Query execution failed: {state.get('execution_error')}",
                    "result_summary": "Query execution failed.",
                    "columns": [],
                    "sample_rows": [],
                    "full_data": [],
                    "total_rows": 0,
                    "generated_sql": sql_query,
                    "execution_time": execution_time,
                    "execution_id": exec_id
                }
                state['response_type'] = "error"
                state['response_data'] = response_data
                state['result_summary'] = "Query execution failed."
                state['final_response'] = response_data["explanation"]
                state['status'] = 'completed'
                return state

            # Handle empty results
            if response_type == "empty":
                response_data = {
                    "response_type": "empty",
                    "explanation": "No results found. The query ran successfully but returned no data. Try adjusting your filters or date ranges.",
                    "result_summary": "Query returned no results.",
                    "columns": columns,
                    "sample_rows": [],
                    "full_data": [],
                    "total_rows": 0,
                    "generated_sql": sql_query,
                    "execution_time": execution_time,
                    "execution_id": exec_id
                }
                state['response_type'] = "empty"
                state['response_data'] = response_data
                state['result_summary'] = "Query returned no results."
                state['final_response'] = response_data["explanation"]
                state['status'] = 'completed'
                return state

            # Get LLM explanation (token-optimized)
            llm_result = self._get_llm_explanation(
                user_question, sql_query, response_type,
                results, total_rows, columns
            )

            # Build full_data based on response type
            # small/medium: include full data (frontend renders it)
            # large: do NOT include full data in response (on-demand export only)
            if response_type in ("oneliner", "small_table"):
                full_data = results  # All rows, safe to include
                sample_rows = results
            elif response_type == "medium_table":
                full_data = results  # Up to 100 rows — frontend popup handles it
                sample_rows = results[:5]
            else:  # large_table
                full_data = []  # NOT sent in response — export endpoint fetches separately
                sample_rows = results[:5]

            response_data = {
                "response_type": response_type,
                "explanation": llm_result["explanation"],
                "result_summary": llm_result["result_summary"],
                "columns": columns,
                "sample_rows": sample_rows,
                "full_data": full_data,
                "total_rows": total_rows,
                "generated_sql": sql_query,
                "execution_time": execution_time,
                "execution_id": exec_id
            }

            state['response_type'] = response_type
            state['response_data'] = response_data
            state['result_summary'] = llm_result["result_summary"]
            # Legacy compatibility
            state['final_response'] = llm_result["explanation"]
            state['status'] = 'completed'

            logger.info("=" * 60)
            logger.info("RESULT PROCESSING NODE: Complete")
            logger.info(f"  Type: {response_type}")
            logger.info(f"  Rows: {total_rows}")
            logger.info(f"  Execution ID: {exec_id}")
            logger.info(f"  LLM saw: {min(total_rows, self.sample_rows_for_llm)} rows")
            logger.info("=" * 60)

            return state

        except Exception as e:
            logger.error(f"Result processing error: {str(e)}", exc_info=True)
            exec_id = state.get('execution_id') or f"exec_{uuid.uuid4().hex[:12]}"
            state['response_type'] = "error"
            state['response_data'] = {
                "response_type": "error",
                "explanation": f"Result processing failed: {str(e)}",
                "result_summary": "Processing error.",
                "columns": [],
                "sample_rows": [],
                "full_data": [],
                "total_rows": 0,
                "generated_sql": state.get('generated_sql', ''),
                "execution_time": 0.0,
                "execution_id": exec_id
            }
            state['result_summary'] = "Processing error."
            state['final_response'] = f"Error: {str(e)}"
            state['status'] = 'completed'
            state['current_node'] = 'result_processing'
            return state


def create_result_processing_node(
        llm_provider: str = "google",
        model_name: str = "gemini-2.5-flash-lite",
        api_key: Optional[str] = None,
        sample_rows_for_llm: int = 5
) -> ResultProcessingNode:
    """Factory function."""
    return ResultProcessingNode(
        llm_provider=llm_provider,
        model_name=model_name,
        api_key=api_key,
        sample_rows_for_llm=sample_rows_for_llm
    )