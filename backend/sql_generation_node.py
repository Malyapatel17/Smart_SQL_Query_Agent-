"""
sql_generation_node.py - FIXED: Error Response Handling

FIXES APPLIED:
✓ Added proper handling for LLM error responses
✓ Handles all error types: NOT_DATABASE_RELATED, AMBIGUOUS_QUERY, SCHEMA_MISMATCH, etc.
✓ Added debug logging to see raw LLM responses
✓ Improved error propagation to workflow
"""

from pydantic import BaseModel, Field
from typing import Dict, List, Any, Optional
from backend.state import AgentState
import logging
import json
import re
import os
from dotenv import load_dotenv
load_dotenv()

try:
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_core.prompts.chat import SystemMessagePromptTemplate, HumanMessagePromptTemplate
    from langchain_google_genai import ChatGoogleGenerativeAI
    from langchain_anthropic import ChatAnthropic
    from langchain_core.output_parsers import JsonOutputParser

    LANGCHAIN_AVAILABLE = True
except ImportError:
    LANGCHAIN_AVAILABLE = False
    logging.warning("LangChain not available. Install with: pip install langchain langchain-google-genai langchain-anthropic")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ==========================================
# OUTPUT SCHEMA
# ==========================================

class SQLGenerationOutput(BaseModel):
    """Structured output for SQL generation."""
    sql: str = Field(description="The complete SQL query")
    explanation: str = Field(description="Plain English explanation of what the query does")
    confidence: float = Field(description="Confidence score between 0.0 and 1.0")
    tables_used: List[str] = Field(description="List of tables used in the query")
    assumptions: Optional[str] = Field(default=None, description="Any assumptions made (for generic SQL)")


# ==========================================
# MAIN SQL GENERATION NODE
# ==========================================

class SQLGenerationNode:
    """
    Fixed SQL Generation Node: Generates SQL queries using LLM.
    """

    # Class-level constants for database syntax guides
    DB_SYNTAX_GUIDES = {
        "postgresql": """
**PostgreSQL Syntax Rules:**
• String operations: Use || for concatenation, ILIKE for case-insensitive matching
• Limit/Offset: LIMIT n OFFSET m
• Date functions: NOW(), CURRENT_DATE, INTERVAL '1 day', DATE_TRUNC()
• JSON operations: ->>, ->, jsonb_agg(), jsonb_build_object()
• Aggregate filters: Use FILTER (WHERE condition) with aggregates
• Window functions: OVER (PARTITION BY ... ORDER BY ...)
        """,
        "mysql": """
**MySQL Syntax Rules:**
• String operations: CONCAT() for concatenation, LOWER() for case-insensitive
• Limit/Offset: LIMIT m, n or LIMIT n OFFSET m  
• Date functions: NOW(), CURDATE(), DATE_ADD(), DATE_FORMAT()
• Group concat: GROUP_CONCAT(column SEPARATOR ',')
• Backticks for identifiers: `table_name`, `column_name`
        """,
        "sqlite": """
**SQLite Syntax Rules:**
• String operations: || for concatenation, COLLATE NOCASE for case-insensitive
• Limit/Offset: LIMIT n OFFSET m
• Date functions: datetime('now'), date('now'), strftime()
• Limited window function support (version 3.25+)
• No RIGHT JOIN support (rewrite as LEFT JOIN)
        """,
        "mssql": """
**SQL Server Syntax Rules:**
• String operations: + for concatenation, UPPER()/LOWER() for case handling
• Limit syntax: TOP n or OFFSET m ROWS FETCH NEXT n ROWS ONLY
• Date functions: GETDATE(), DATEADD(), DATEDIFF(), FORMAT()
• Square brackets for identifiers: [table_name], [column_name]
• Use ISNULL() or COALESCE() for NULL handling
        """,
        "ansi": """
**ANSI SQL (Standard SQL) Syntax:**
• Use standard ANSI SQL syntax that works across most databases
• String operations: || for concatenation
• Limit/Offset: FETCH FIRST n ROWS ONLY or LIMIT n (if supported)
• Date functions: CURRENT_DATE, CURRENT_TIMESTAMP
• Avoid database-specific functions
        """
    }

    def __init__(
            self,
            llm_provider: str = "google",
            model_name: str = "gemini-2.5-flash",
            temperature: float = 0.1,
            api_key: Optional[str] = None,
            max_retries: int = 2
    ):
        """
        Initialize SQL generation node.

        Args:
            llm_provider: "google" or "anthropic"
            model_name: Model to use
            temperature: Temperature for generation
            api_key: API key for LLM provider (REQUIRED)
            max_retries: Maximum retry attempts
        """
        self.llm_provider = llm_provider.lower()
        self.model_name = model_name
        self.temperature = temperature
        self.max_retries = max_retries

        # Get API key from parameter or environment
        if api_key:
            self.api_key = api_key
        elif self.llm_provider == "google":
            self.api_key = os.getenv('GOOGLE_API_KEY')
        elif self.llm_provider == "anthropic":
            self.api_key = os.getenv('ANTHROPIC_API_KEY')
        else:
            self.api_key = None

        # Validate API key presence
        if not self.api_key:
            logger.error(f"   No API key provided for {self.llm_provider}")
            logger.error(f"   Please set {self.llm_provider.upper()}_API_KEY environment variable")
            logger.error(f"   Or pass api_key parameter directly")
            self.llm = None
            self.parser = None
            return

        if LANGCHAIN_AVAILABLE:
            self.llm = self._initialize_llm()
            self.parser = JsonOutputParser(pydantic_object=SQLGenerationOutput)
        else:
            self.llm = None
            self.parser = None
            logger.warning("LangChain not available - using mock SQL generation")

    def _initialize_llm(self):
        """Initialize the LLM based on provider with proper API key handling."""
        try:
            if self.llm_provider == "google":
                llm = ChatGoogleGenerativeAI(
                    model=self.model_name,
                    temperature=self.temperature,
                    google_api_key=self.api_key
                )
                logger.info(f"✓ Initialized Google LLM: {self.model_name}")
                return llm

            elif self.llm_provider == "anthropic":
                llm = ChatAnthropic(
                    model=self.model_name,
                    temperature=self.temperature,
                    api_key=self.api_key
                )
                logger.info(f" Initialized Anthropic LLM: {self.model_name}")
                return llm
            else:
                logger.error(f"Unsupported LLM provider: {self.llm_provider}")
                return None

        except Exception as e:
            logger.error(f"   Error initializing LLM: {str(e)}")
            logger.error(f"   Provider: {self.llm_provider}")
            logger.error(f"   Model: {self.model_name}")
            logger.error(f"   API Key Present: {bool(self.api_key)}")
            return None

    @staticmethod
    def _format_entities_for_prompt(entities: Dict[str, List[str]]) -> str:
        """Format entities dictionary for display in prompts."""
        if not entities:
            return "None"

        lines = []
        for key, values in entities.items():
            if values:
                values_str = ', '.join(str(v) for v in values)
                lines.append(f"  - {key}: {values_str}")

        return '\n'.join(lines) if lines else "None"

    def generate_specific_sql(self, state: AgentState) -> Dict[str, Any]:
        """Generate SQL with schema context."""
        logger.info("Generating specific SQL with schema context...")

        if not self.llm:
            logger.error("LLM not initialized - check API key")
            return self._mock_sql_generation(state)

        try:
            user_question = state['user_question']
            schema_context = state.get('schema_context', '')
            database_type = state.get('database_type', 'SQL')
            intent = state.get('intent', 'unknown')
            complexity = state.get('complexity', 'medium')
            entities_dict = state.get('entities', {})
            conversation_context = state.get('conversation_context', [])

            entities_display = self._format_entities_for_prompt(entities_dict)

            # Format conversation context
            context_str = ""
            if conversation_context:
                context_str = "\n\nPrevious conversation:\n"
                for i, ctx in enumerate(conversation_context[-3:], 1):
                    context_str += f"{i}. Q: {ctx.get('question', 'N/A')}\n"
                    sql_preview = ctx.get('sql') or 'N/A'
                    if sql_preview and len(sql_preview) > 100:
                        sql_preview = sql_preview[:100] + "..."
                    context_str += f"   SQL: {sql_preview}\n"

            db_syntax = self.DB_SYNTAX_GUIDES.get(database_type.lower(), "")

            system_template = f"""**Role**
You are an expert SQL query generator specialized in creating accurate, efficient SQL queries.

**CRITICAL RULES - MUST FOLLOW:**

1. **Data Boundary Constraints:**
   - Generate queries ONLY for tables, columns, and data present in the provided schema
   - NEVER invent or assume table names, column names, or relationships not in schema
   - If requested entity doesn't exist, return error response (see Error Response Format below)

2. **Query Scope Validation:**
   - Only generate SQL for questions answerable using the provided database schema
   - For non-database questions, return NOT_DATABASE_RELATED error

3. **No Hallucination Policy:**
   - NEVER generate WHERE clauses with values not mentioned by user
   - NEVER add JOIN conditions unless relationships are explicit in schema
   - NEVER assume default values, date ranges, or filtering conditions

4. **Error Response Format:**
   When you cannot generate SQL, return:
   {{{{
       "error": "ERROR_CODE",
       "message": "Clear explanation of the issue",
       "sql": null,
       "explanation": "Why SQL cannot be generated",
       "confidence": 0.0,
       "tables_used": [],
       "suggestions": ["suggestion1", "suggestion2"]
   }}}}
   
   Error codes:
   - NOT_DATABASE_RELATED: Question not about database/data
   - AMBIGUOUS_QUERY: Multiple interpretations possible
   - SCHEMA_MISMATCH: Requested data not in schema
   - INSUFFICIENT_DATA: Missing required information
   - NEEDS_CLARIFICATION: Need more details

5. **Success Response Format:**
   When you CAN generate SQL, return:
   {{{{
       "sql": "The complete SQL query",
       "explanation": "Clear explanation",
       "confidence": 0.8,
       "tables_used": ["table1", "table2"]
   }}}}

**Context:**
- Database Type: {database_type}
- Query Intent: {intent}
- Query Complexity: {complexity}
- Extracted Entities: {entities_display}
{context_str}

**Database Schema:**
{schema_context}

{db_syntax}

**Chain-of-Thought Process:**

STEP 1: SCHEMA LINKING
- Map user's question to schema elements
- Verify all required tables/columns exist
- If anything is missing, return SCHEMA_MISMATCH error

STEP 2: QUERY STRUCTURE PLANNING
- Design query architecture
- Identify JOINs, aggregations, filters needed

STEP 3: SQL CONSTRUCTION
- Build query following {database_type} syntax
- Add appropriate WHERE, GROUP BY, ORDER BY clauses

STEP 4: VALIDATION
- Verify query completeness
- Check for syntax errors
- Estimate confidence

**IMPORTANT:** Return ONLY valid JSON. No markdown, no extra text."""

            human_template = f"""Generate SQL for: {user_question}"""

            prompt = ChatPromptTemplate.from_messages([
                SystemMessagePromptTemplate.from_template(system_template),
                HumanMessagePromptTemplate.from_template(human_template)
            ])

            messages = prompt.format_messages()

            for attempt in range(1, self.max_retries + 1):
                try:
                    logger.info(f"Attempt {attempt}/{self.max_retries}")
                    response = self.llm.invoke(messages)

                    # DEBUG: Log raw response
                    logger.info(f"Raw LLM response (first 500 chars): {response.content[:500]}")

                    result = self.parse_llm_response(response.content)

                    # Check if LLM returned an error
                    if result.get('error'):
                        error_code = result.get('error')
                        error_message = result.get('message', 'The LLM could not generate SQL')
                        suggestions = result.get('suggestions', [])

                        logger.warning(f" LLM returned error: {error_code}")
                        logger.warning(f"   Message: {error_message}")

                        # Return structured error for workflow to handle
                        return {
                            "sql": None,
                            "explanation": error_message,
                            "confidence": 0.0,
                            "tables_used": [],
                            "error": error_code,
                            "error_message": error_message,
                            "suggestions": suggestions
                        }

                    if result.get('sql'):
                        logger.info(f" SQL generated successfully (attempt {attempt})")
                        return result
                    else:
                        logger.warning(f" No SQL in response (attempt {attempt})")

                except Exception as e:
                    logger.error(f"Attempt {attempt} error: {str(e)}")
                    if attempt == self.max_retries:
                        raise

            return {
                "sql": None,
                "explanation": "Failed to generate SQL after all retries",
                "confidence": 0.0,
                "error": "MAX_RETRIES_EXCEEDED",
                "error_message": "Failed after maximum retry attempts"
            }

        except Exception as e:
            logger.error(f"Error generating SQL: {str(e)}")
            return {
                "sql": None,
                "explanation": f"Error: {str(e)}",
                "confidence": 0.0,
                "error": "GENERATION_ERROR",
                "error_message": str(e)
            }

    def generate_generic_sql(self, state: AgentState) -> Dict[str, Any]:
        """Generate generic SQL without schema context."""
        logger.info("Generating generic SQL without schema context...")

        if not self.llm:
            logger.error("LLM not initialized - check API key")
            return self._mock_sql_generation(state)

        try:
            user_question = state['user_question']
            intent = state.get('intent', 'unknown')
            complexity = state.get('complexity', 'medium')
            entities_dict = state.get('entities', {})

            detected_db_type = 'ansi'
            state['detected_database_type'] = detected_db_type

            entities_display = self._format_entities_for_prompt(entities_dict)
            db_syntax = self.DB_SYNTAX_GUIDES.get(detected_db_type, self.DB_SYNTAX_GUIDES['ansi'])

            system_template = f"""Generate generic MySQL-compatible SQL without a specific schema.

**Context:**
- Intent: {intent}
- Complexity: {complexity}
- Entities: {entities_display}

### MySQL Dialect Rules:
1. Syntax: Use `LIMIT` for pagination. Use backticks (`) for identifiers only if they are reserved words.
2. Safety: Read-only queries only. No `DROP`, `TRUNCATE`, or `DELETE`. 
3. Logic: 
   - For `ORDER BY`, always include a primary key or unique column as a tie-breaker.
   - Use standard JOIN syntax (INNER JOIN, LEFT JOIN).

### Schema Handling (No Schema Provided):
Since no database schema was provided, you must:
1. Invent a logical, industry-standard schema (e.g., e-commerce, HR, or finance).
2. Use descriptive table and column names (e.g., `orders`, `total_amount`, `created_at`).
3. Document this assumed schema in the 'assumptions' field.

**Output Format:**
Return ONLY valid JSON:
{{{{
    "sql": "SQL with comments explaining assumed schema",
    "explanation": "Explanation",
    "confidence": 0.7,
    "tables_used": ["table1"],
    "assumptions": "Detailed description of assumed schema"
}}}}

**IMPORTANT:** Return ONLY JSON. No markdown, no extra text."""

            human_template = f"""Generate SQL for: {user_question}"""

            prompt = ChatPromptTemplate.from_messages([
                SystemMessagePromptTemplate.from_template(system_template),
                HumanMessagePromptTemplate.from_template(human_template)
            ])

            messages = prompt.format_messages()

            for attempt in range(1, self.max_retries + 1):
                try:
                    logger.info(f"Attempt {attempt}/{self.max_retries}")
                    response = self.llm.invoke(messages)

                    # DEBUG: Log raw response
                    logger.info(f"Raw LLM response (first 500 chars): {response.content[:500]}")

                    result = self.parse_llm_response(response.content)

                    if result.get('sql'):
                        logger.info(f"✓ SQL generated (attempt {attempt})")
                        return result

                except Exception as e:
                    logger.error(f"Attempt {attempt} error: {str(e)}")
                    if attempt == self.max_retries:
                        raise

            return {
                "sql": None,
                "explanation": "Failed after retries",
                "confidence": 0.0,
                "error": "MAX_RETRIES_EXCEEDED"
            }

        except Exception as e:
            logger.error(f"Error: {str(e)}")
            return {
                "sql": None,
                "explanation": f"Error: {str(e)}",
                "confidence": 0.0,
                "error": "GENERATION_ERROR",
                "error_message": str(e)
            }

    def parse_llm_response(self, response: str) -> Dict[str, Any]:
        """Parse LLM response into structured format."""
        try:
            # Remove markdown code blocks if present
            response = response.strip()
            if response.startswith('```'):
                # Remove opening ```json or ```
                response = re.sub(r'^```(?:json)?\s*\n', '', response)
                # Remove closing ```
                response = re.sub(r'\n```\s*$', '', response)

            # Try to find JSON object
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                json_str = json_match.group(0)
                parsed = json.loads(json_str)

                # Check if this is an error response
                if 'error' in parsed:
                    logger.info(f"Detected error response: {parsed.get('error')}")
                    # Ensure all required fields are present
                    parsed.setdefault('sql', None)
                    parsed.setdefault('explanation', parsed.get('message', 'Error occurred'))
                    parsed.setdefault('confidence', 0.0)
                    parsed.setdefault('tables_used', [])
                    parsed.setdefault('suggestions', [])
                    return parsed

                # Normal SQL response - validate required fields
                if 'sql' not in parsed:
                    raise ValueError("Missing 'sql' field in response")

                parsed.setdefault('explanation', 'SQL query generated')
                parsed.setdefault('confidence', 0.7)
                parsed.setdefault('tables_used', [])
                parsed.setdefault('assumptions', None)

                return parsed
            else:
                raise ValueError("No JSON found in response")

        except json.JSONDecodeError as e:
            logger.error(f"JSON parse error: {str(e)}")
            logger.error(f"Response was: {response[:200]}")

            # Try to extract SQL from code block
            sql_match = re.search(r'```sql\s*(.*?)\s*```', response, re.DOTALL)
            if sql_match:
                return {
                    "sql": sql_match.group(1),
                    "explanation": "Extracted from code block",
                    "confidence": 0.6,
                    "tables_used": [],
                    "assumptions": None
                }

            return {
                "sql": None,
                "explanation": "Failed to parse LLM response",
                "confidence": 0.0,
                "error": "PARSE_ERROR",
                "error_message": f"JSON parse error: {str(e)}"
            }

        except Exception as e:
            logger.error(f"Parse error: {str(e)}")
            return {
                "sql": None,
                "explanation": f"Error: {str(e)}",
                "confidence": 0.0,
                "error": "PARSE_ERROR",
                "error_message": str(e)
            }

    def _mock_sql_generation(self, state: AgentState) -> Dict[str, Any]:
        """Mock SQL generation for testing."""
        logger.warning("Using mock SQL (no LLM/API key)")

        intent = state.get('intent', 'simple_select')

        if intent == 'aggregation':
            mock_sql = """SELECT 
    category,
    COUNT(*) as total_count,
    SUM(amount) as total_amount
FROM transactions
WHERE date >= '2024-01-01'
GROUP BY category
ORDER BY total_amount DESC
LIMIT 10"""
        else:
            mock_sql = """SELECT *
FROM customers
WHERE status = 'active'
LIMIT 100"""

        return {
            "sql": mock_sql.strip(),
            "explanation": f"Mock SQL ({intent})",
            "confidence": 0.5,
            "tables_used": ["mock_table"],
            "assumptions": "Mock data - no API key provided"
        }

    def __call__(self, state: AgentState) -> AgentState:
        """Execute SQL generation node."""
        logger.info("="*60)
        logger.info("SQL GENERATION NODE")
        logger.info("="*60)

        try:
            state['current_node'] = 'sql_generation'
            state['status'] = 'generating_sql'

            has_schema = state.get('schema_context') and state.get('database_connected')
            query_type = 'specific' if has_schema else 'generic'
            state['query_type'] = query_type

            if query_type == 'specific':
                result = self.generate_specific_sql(state)
            else:
                result = self.generate_generic_sql(state)

            # Handle LLM errors
            if result.get('error'):
                error_code = result.get('error')
                error_message = result.get('error_message', result.get('message', 'Unknown error'))

                logger.error(f"✗ SQL generation failed: {error_code}")
                logger.error(f"   Message: {error_message}")

                state['generated_sql'] = None
                state['sql_explanation'] = error_message
                state['llm_confidence'] = 0.0
                state['error_type'] = 'llm_error'
                state['error_message'] = f"{error_code}: {error_message}"
                state['status'] = 'sql_generation_failed'

                # Add suggestions if available
                if result.get('suggestions'):
                    state['error_suggestions'] = result.get('suggestions')

                return state

            # Normal successful generation
            state['generated_sql'] = result.get('sql')
            state['sql_explanation'] = result.get('explanation')
            state['llm_confidence'] = result.get('confidence', 0.0)

            if result.get('assumptions'):
                state['schema_assumptions'] = result.get('assumptions')

            if state['generated_sql']:
                logger.info("✓ Success")
                logger.info(f"  Confidence: {state['llm_confidence']:.2f}")
                state['status'] = 'sql_generated'
            else:
                logger.error("✗ Failed - no SQL generated")
                state['error_message'] = "No SQL generated"
                state['status'] = 'sql_generation_failed'

            return state

        except Exception as e:
            logger.error(f"Unexpected error: {str(e)}", exc_info=True)
            state['generated_sql'] = None
            state['error_type'] = 'unexpected_error'
            state['error_message'] = f"Unexpected error: {str(e)}"
            state['status'] = 'failed'
            return state


# ==========================================
# FACTORY FUNCTION
# ==========================================

def create_sql_generation_node(
        llm_provider: str = "google",
        model_name: str = "gemini-2.5-flash",
        temperature: float = 0.1,
        api_key: Optional[str] = None,
        max_retries: int = 2
) -> SQLGenerationNode:
    """
    Create SQL generation node.

    Args:
        llm_provider: "google" or "anthropic"
        model_name: Model name
        temperature: 0.0-1.0
        api_key: API key (or set GOOGLE_API_KEY/ANTHROPIC_API_KEY env var)
        max_retries: Retry attempts

    Returns:
        SQLGenerationNode instance
    """
    return SQLGenerationNode(
        llm_provider=llm_provider,
        model_name=model_name,
        temperature=temperature,
        api_key=api_key,
        max_retries=max_retries
    )


# ==========================================
# TESTING
# ==========================================
if __name__ == "__main__":
    """
    Simple test for generic SQL generation.
    """
    print("\n" + "=" * 60)
    print("SQL GENERATION NODE - TEST")
    print("=" * 60)

    from backend.state import create_initial_state

    # Your test question
    question = "Show me the top 5 customers by revenue"

    print(f"\nQuestion: {question}")
    print("-" * 60)

    # Create node
    node = create_sql_generation_node()

    # Create state
    state = create_initial_state(
        user_question=question,
        session_id="test_001"
    )

    # Generate SQL
    result = node(state)

    # Show results
    print("\n Generated SQL:")
    print("-" * 60)
    print(result.get('generated_sql') or "No SQL generated")
    print("-" * 60)

    print(f"\n Explanation: {result.get('sql_explanation')}")
    print(f" Confidence: {result.get('llm_confidence', 0.0):.2f}")

    if result.get('error_message'):
        print(f"\n Error: {result.get('error_message')}")

    print("\n" + "=" * 60)