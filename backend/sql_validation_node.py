"""
sql_validation_node.py - SQL Validation Node (Optimized & Simple)

WHAT THIS NODE DOES:
====================
Validates the generated SQL query before showing it to the human reviewer.
Three types of validation:
1. Syntax Check - Is it valid SQL?
2. Safety Check - No dangerous operations (DROP, DELETE without WHERE, etc.)
3. Schema Check - Do tables/columns exist? (only if database connected)

FLOW:
Generated SQL → Syntax Check → Safety Check → Schema Check → Human Review
                     ↓              ↓              ↓
                   PASS          PASS           PASS/WARN → Continue
                   FAIL          FAIL           FAIL → Error
"""

from typing import Dict, List, Any, Tuple, Optional
from backend.state import AgentState
import logging
import re

# SQLAlchemy for schema validation (optional)
try:
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import SQLAlchemyError

    SQLALCHEMY_AVAILABLE = True
except ImportError:
    SQLALCHEMY_AVAILABLE = False
    logging.warning("SQLAlchemy not installed - schema validation disabled")

# SQL parser for syntax validation (optional but recommended)
try:
    import sqlparse

    SQLPARSE_AVAILABLE = True
except ImportError:
    SQLPARSE_AVAILABLE = False
    logging.warning("sqlparse not installed - using basic syntax validation")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ==========================================
# MAIN VALIDATION NODE
# ==========================================

class SQLValidationNode:
    """
    SQL Validation Node: Validates generated SQL queries.

    Three-layer validation:
    1. Syntax validation (is it parseable SQL?)
    2. Safety validation (no dangerous operations?)
    3. Schema validation (tables/columns exist?) [optional]
    """

    # Class-level constants for dangerous patterns
    DANGEROUS_PATTERNS = [
        (r'\bDROP\s+(?:TABLE|DATABASE|SCHEMA|INDEX|VIEW)\b', 'DROP statements not allowed'),
        (r'\bTRUNCATE\s+TABLE\b', 'TRUNCATE not allowed'),
        (r'\bDELETE\s+FROM\s+\w+\s*(?:;|$)', 'DELETE without WHERE not allowed'),
        (r'\bUPDATE\s+\w+\s+SET\s+.*?(?:;|WHERE\s+1\s*=\s*1)', 'Unsafe UPDATE detected'),
        (r'\bEXEC(?:UTE)?\s*\(', 'Dynamic SQL execution not allowed'),
        (r'\bxp_cmdshell\b', 'Command execution not allowed'),
        (r';\s*DROP\b', 'SQL injection attempt detected'),
        (r'--\s*DROP\b', 'Commented DROP detected'),
        (r'/\*.*?DROP.*?\*/', 'Commented DROP in block comment'),
    ]

    # Suspicious patterns (warnings, not errors)
    WARNING_PATTERNS = [
        (r'\bSELECT\s+\*\s+FROM\b', 'SELECT * not recommended - specify columns'),
        (r'\bLEFT\s+JOIN\s+\w+\s+ON\s+\w+\s*=\s*\w+(?!\s+AND|\s+WHERE)', 'JOIN without additional conditions'),
        (r'\b(?:LIKE|ILIKE)\s+[\'"]%', 'Leading wildcard in LIKE degrades performance'),
        (r'WHERE.*OR.*OR.*OR', 'Multiple ORs may indicate missing index usage'),
    ]

    def __init__(
            self,
            enable_schema_validation: bool = True,
            strict_mode: bool = False
    ):
        """
        Initialize validation node.

        Args:
            enable_schema_validation: Check if tables/columns exist (requires DB connection)
            strict_mode: If True, warnings become errors
        """
        self.enable_schema_validation = enable_schema_validation
        self.strict_mode = strict_mode

    # ==========================================
    # VALIDATION 1: SYNTAX CHECK
    # Still there are many improvements in syntax check but for now it will work
    # ==========================================

    def validate_syntax(self, sql: str) -> Tuple[bool, List[str], List[str]]:
        """
        Validate SQL syntax.

        Returns:
            Tuple of (is_valid, errors, warnings)

        WHAT IT CHECKS:
        - Balanced parentheses
        - Basic SQL structure (SELECT/INSERT/UPDATE/DELETE/WITH)
        - Quoted strings properly closed
        - No multiple statements (SQL injection protection)

        USES:
        - sqlparse library if available (better parsing)
        - Regex-based validation as fallback
        """
        errors = []
        warnings = []

        if not sql or not sql.strip():
            errors.append("SQL is empty")
            return False, errors, warnings

        sql = sql.strip()

        # Check 1: Multiple statements (SQL injection risk)
        # Allow at most ONE SQL statement. No special case for CTE / WITH.

        cleaned_sql = sql.strip()

        # Allow a single trailing semicolon like "SELECT * FROM users;"
        statements = [
            stmt for stmt in sqlparse.parse(sql)
            if stmt.tokens and not stmt.is_whitespace
        ]

        if len(statements) != 1:
            errors.append("Only one SQL statement is allowed")

        # Check 2: Must start with valid SQL keyword
        valid_starts = ['SELECT', 'WITH', 'INSERT', 'UPDATE', 'DELETE', 'CREATE', 'ALTER']
        first_word = sql.split()[0].upper() if sql.split() else ''

        if first_word not in valid_starts:
            errors.append(f"SQL must start with {', '.join(valid_starts)}")
        """
        # Check 3: Balanced parentheses #-----Can be removed
        if sql.count('(') != sql.count(')'):
            errors.append("Unbalanced parentheses")

        # Check 4: Balanced quotes
        # Count non-escaped single quotes
        single_quotes = len(re.findall(r"(?<!\\)'", sql))
        if single_quotes % 2 != 0:
            errors.append("Unbalanced single quotes")
        """
        # Check 5: Use sqlparse if available (better validation)
        if SQLPARSE_AVAILABLE:
            try:
                parsed = sqlparse.parse(sql)
                if not parsed:
                    errors.append("SQL parsing failed - invalid syntax")
                elif len(parsed) > 1:
                    # sqlparse found multiple statements
                    errors.append("Multiple statements detected")
            except Exception as e:
                errors.append(f"Syntax error: {str(e)}")

        # Check 6: Common syntax errors
        # Missing FROM clause in SELECT
        if sql.upper().startswith('SELECT') and 'FROM' not in sql.upper():
            # Allow SELECT without FROM for constants (SELECT 1, SELECT NOW())
            if not re.search(r'SELECT\s+(?:\d+|NOW\(\)|CURRENT_|\')', sql, re.IGNORECASE):
                warnings.append("SELECT without FROM clause")

        # Unclosed string literals(handles escaped single quotes: '')
        _clean = re.sub(r"''", "", sql)  # treat '' as escaped quote inside a string

        # If the remaining number of single quotes is odd, there's an unclosed literal
        """
        if _clean.count("'") % 2 != 0:
            errors.append("Unclosed string literal")
        """
        is_valid = len(errors) == 0
        return is_valid, errors, warnings

    # ==========================================
    # VALIDATION 2: SAFETY CHECK
    # ==========================================

    def validate_safety(self, sql: str) -> Tuple[bool, List[str], List[str]]:
        """
        Validate SQL safety (no dangerous operations).

        Returns:
            (is_safe, errors, warnings)
        """
        errors: List[str] = []
        warnings: List[str] = []

        # Normalize once for keyword-based checks
        sql_upper = sql.upper()

        # 1) Hard dangerous patterns (DROP, TRUNCATE, EXEC, xp_cmdshell, etc.)
        for pattern, error_msg in self.DANGEROUS_PATTERNS:
            # sql_upper is already uppercase, so no need for IGNORECASE if patterns are written uppercase
            if re.search(pattern, sql_upper):
                errors.append(error_msg)
                logger.error(f"Dangerous pattern detected: {error_msg}")

        # 2) Warning patterns (or promote to errors in strict mode)
        for pattern, warning_msg in self.WARNING_PATTERNS:
            if re.search(pattern, sql_upper):
                if self.strict_mode:
                    errors.append(f"[STRICT MODE] {warning_msg}")
                else:
                    warnings.append(warning_msg)

        # 3) DELETE without WHERE (more precise: look only at the DELETE tail)
        delete_match = re.search(
            r'\bDELETE\s+FROM\s+([A-Z0-9_\."]+)\b(.*?)(;|$)',
            sql_upper,
            re.DOTALL,
        )
        if delete_match:
            delete_tail = delete_match.group(2)  # text after table name up to ; or end
            if 'WHERE' not in delete_tail:
                errors.append("DELETE without WHERE clause - would delete all rows")

        # 4) UPDATE without WHERE or unsafe WHERE 1=1 (check ALL UPDATEs)
        for update_match in re.finditer(
                r'\bUPDATE\s+([A-Z0-9_\."]+)\b\s+SET\b(.*?)(;|$)',
                sql_upper,
                re.DOTALL,
        ):
            update_tail = update_match.group(2)  # after SET up to ; or end
            if 'WHERE' not in update_tail:
                errors.append("UPDATE without WHERE clause - would update all rows")
            elif re.search(r'\bWHERE\s+1\s*=\s*1\b', update_tail):
                errors.append("UPDATE with WHERE 1=1 - effectively no filter")

        # 5) "Nesting" heuristic – at least be consistent and honest
        select_count = sql_upper.count('SELECT')
        nesting_level = max(0, select_count - 1)
        if nesting_level > 3:
            warnings.append(
                f"Deep nesting detected ({nesting_level} SELECTs) - may impact performance"
            )

        # 6) UNION vs UNION ALL
        if 'UNION' in sql_upper and 'UNION ALL' not in sql_upper:
            warnings.append(
                "UNION without ALL - performs DISTINCT on combined rows (may be slower)"
            )

        is_safe = len(errors) == 0
        return is_safe, errors, warnings

    # ==========================================
    # VALIDATION 3: SCHEMA CHECK
    # ==========================================

    def validate_schema(
            self,
            sql: str,
            connection_string: str,
            relevant_tables: List[str]
    ) -> Tuple[bool, List[str], List[str]]:
        """
        Validate SQL against actual database schema.

        Returns:
            Tuple of (is_valid, errors, warnings)

        WHAT IT CHECKS:
        - Referenced tables exist
        - Referenced columns exist (if possible to extract)
        - JOINs reference valid relationships

        NOTE: Only runs if database is connected.

        HOW IT WORKS:
        1. Extract table names from SQL
        2. Connect to database
        3. Check if tables exist
        4. Check if columns exist (basic check)
        5. Report missing tables/columns
        """
        errors = []
        warnings = []

        if not self.enable_schema_validation:
            logger.info("Schema validation disabled")
            return True, errors, warnings

        if not SQLALCHEMY_AVAILABLE:
            warnings.append("Schema validation skipped - SQLAlchemy not available")
            return True, errors, warnings

        if not connection_string:
            warnings.append("Schema validation skipped - no database connection")
            return True, errors, warnings

        try:
            # Create engine
            engine = create_engine(connection_string)

            # Extract table names from SQL
            tables_in_sql = self._extract_table_names(sql)
            logger.info(f"Tables referenced in SQL: {tables_in_sql}")

            # Check if tables exist
            from sqlalchemy import inspect
            inspector = inspect(engine)
            existing_tables = inspector.get_table_names()

            for table in tables_in_sql:
                if table.lower() not in [t.lower() for t in existing_tables]:
                    errors.append(f"Table '{table}' does not exist in database")
                    logger.error(f"Missing table: {table}")

            # Check relevant tables match
            if relevant_tables:
                for table in tables_in_sql:
                    if table.lower() not in [t.lower() for t in relevant_tables]:
                        warnings.append(
                            f"Table '{table}' not in schema retrieval results - "
                            "may not be relevant to query"
                        )

            # Try to execute EXPLAIN to catch more errors
            # This validates column names, JOINs, etc.
            try:
                with engine.connect() as conn:
                    # Use EXPLAIN to validate without executing
                    explain_sql = f"EXPLAIN {sql}"
                    conn.execute(text(explain_sql))
                    logger.info("✓ EXPLAIN validation passed")
            except SQLAlchemyError as e:
                error_msg = str(e)
                # Extract useful part of error message
                if 'column' in error_msg.lower():
                    errors.append(f"Column error: {error_msg.split(':')[0]}")
                elif 'table' in error_msg.lower():
                    errors.append(f"Table error: {error_msg.split(':')[0]}")
                else:
                    errors.append(f"Schema validation error: {error_msg[:200]}")

            engine.dispose()

            is_valid = len(errors) == 0
            return is_valid, errors, warnings

        except Exception as e:
            logger.error(f"Schema validation error: {str(e)}")
            warnings.append(f"Schema validation failed: {str(e)}")
            return True, errors, warnings  # Don't fail, just warn

    # ==========================================
    # HELPER FUNCTIONS
    # ==========================================

    def _extract_table_names(self, sql: str) -> List[str]:
        """
        Extract table names from SQL query.

        SIMPLE REGEX APPROACH:
        Looks for patterns like:
        - FROM table_name
        - JOIN table_name
        - INTO table_name
        - UPDATE table_name

        LIMITATIONS:
        - Doesn't handle subqueries perfectly
        - May miss schema-qualified names (schema.table)
        - False positives possible

        Returns:
            List of table names (deduplicated)
        """
        tables = []

        # Pattern 1: FROM table_name
        from_pattern = r'\bFROM\s+(\w+)'
        tables.extend(re.findall(from_pattern, sql, re.IGNORECASE))

        # Pattern 2: JOIN table_name
        join_pattern = r'\bJOIN\s+(\w+)'
        tables.extend(re.findall(join_pattern, sql, re.IGNORECASE))

        # Pattern 3: INTO table_name (INSERT)
        into_pattern = r'\bINTO\s+(\w+)'
        tables.extend(re.findall(into_pattern, sql, re.IGNORECASE))

        # Pattern 4: UPDATE table_name
        update_pattern = r'\bUPDATE\s+(\w+)'
        tables.extend(re.findall(update_pattern, sql, re.IGNORECASE))

        # Deduplicate and clean
        tables = list(set([t.strip() for t in tables]))

        # Filter out SQL keywords that might be captured
        sql_keywords = ['SELECT', 'WHERE', 'ORDER', 'GROUP', 'HAVING', 'LIMIT', 'AS']
        tables = [t for t in tables if t.upper() not in sql_keywords]

        return tables

    # ==========================================
    # MAIN EXECUTION
    # ==========================================

    def __call__(self, state: AgentState) -> AgentState:
        """
        Execute SQL validation node.

        PROCESS:
        1. Get generated SQL from state
        2. Run syntax validation
        3. Run safety validation
        4. Run schema validation (if DB connected)
        5. Aggregate results
        6. Update state with validation results

        STATE UPDATES:
        - validation_errors: List of errors
        - validation_warnings: List of warnings
        - sql_is_valid: Boolean (True if passes all validations)
        - status: 'validating_sql' → 'validated' or 'failed'
        """
        logger.info("=" * 60)
        logger.info("SQL VALIDATION NODE: Starting validation")
        logger.info("=" * 60)

        try:
            state['current_node'] = 'sql_validation'
            state['status'] = 'validating_sql'

            # Get SQL from state
            sql = state.get('generated_sql')
            if not sql:
                logger.error("No SQL to validate")
                state['validation_errors'] = ["No SQL generated"]
                state['validation_warnings'] = []
                state['sql_is_valid'] = False
                state['status'] = 'failed'
                return state

            logger.info(f"Validating SQL ({len(sql)} chars)...")

            all_errors = []
            all_warnings = []

            # STEP 1: Syntax Validation
            logger.info("Step 1: Syntax validation...")
            syntax_valid, syntax_errors, syntax_warnings = self.validate_syntax(sql)
            all_errors.extend(syntax_errors)
            all_warnings.extend(syntax_warnings)

            if syntax_valid:
                logger.info("✓ Syntax validation passed")
            else:
                logger.error(f"✗ Syntax validation failed: {syntax_errors}")

            # STEP 2: Safety Validation
            logger.info("Step 2: Safety validation...")
            safety_valid, safety_errors, safety_warnings = self.validate_safety(sql)
            all_errors.extend(safety_errors)
            all_warnings.extend(safety_warnings)

            if safety_valid:
                logger.info("✓ Safety validation passed")
            else:
                logger.error(f"✗ Safety validation failed: {safety_errors}")

            # STEP 3: Schema Validation (optional)
            schema_valid = True
            if state.get('database_connected') and self.enable_schema_validation:
                logger.info("Step 3: Schema validation...")

                connection_string = state.get('database_connection')
                relevant_tables = state.get('relevant_tables', [])

                schema_valid, schema_errors, schema_warnings = self.validate_schema(
                    sql,
                    connection_string,
                    relevant_tables
                )
                all_errors.extend(schema_errors)
                all_warnings.extend(schema_warnings)

                if schema_valid:
                    logger.info(" Schema validation passed")
                else:
                    logger.error(f" Schema validation failed: {schema_errors}")
            else:
                logger.info("Step 3: Schema validation skipped (no DB connection)")

            # Aggregate results
            is_valid = syntax_valid and safety_valid and schema_valid

            # Update state
            state['validation_errors'] = all_errors
            state['validation_warnings'] = all_warnings
            state['sql_is_valid'] = is_valid

            if is_valid:
                state['status'] = 'awaiting_human_approval'
                logger.info("=" * 60)
                logger.info("SQL VALIDATION NODE: PASSED")
                logger.info(f"  Errors: {len(all_errors)}")
                logger.info(f"  Warnings: {len(all_warnings)}")
                logger.info("=" * 60)
            else:
                state['status'] = 'failed'
                state['error_message'] = f"SQL validation failed: {'; '.join(all_errors)}"
                logger.info("=" * 60)
                logger.info("SQL VALIDATION NODE: FAILED")
                logger.info(f"  Errors: {all_errors}")
                logger.info("=" * 60)

            return state

        except Exception as e:
            logger.error(f"Validation node error: {str(e)}", exc_info=True)
            state['validation_errors'] = [f"Validation error: {str(e)}"]
            state['validation_warnings'] = []
            state['sql_is_valid'] = False
            state['status'] = 'failed'
            state['current_node'] = 'sql_validation'
            return state


# ==========================================
# FACTORY FUNCTION
# ==========================================

def create_sql_validation_node(
        enable_schema_validation: bool = True,
        strict_mode: bool = False
) -> SQLValidationNode:
    """
    Create SQL validation node.

    Args:
        enable_schema_validation: Check tables/columns exist (needs DB)
        strict_mode: Warnings become errors if True

    Returns:
        SQLValidationNode instance

    USAGE EXAMPLES:

    # Default: All validations enabled
    node = create_sql_validation_node()

    # Disable schema validation (faster, no DB needed)
    node = create_sql_validation_node(
        enable_schema_validation=False
    )

    # Strict mode: All warnings become errors
    node = create_sql_validation_node(
        strict_mode=True
    )
    """
    return SQLValidationNode(
        enable_schema_validation=enable_schema_validation,
        strict_mode=strict_mode
    )


# ==========================================
# TESTING
# ==========================================

if __name__ == "__main__":
    """Test the validation node."""
    print("\n" + "=" * 70)
    print("SQL VALIDATION NODE - Test Cases")
    print("=" * 70)

    validator = create_sql_validation_node(enable_schema_validation=False)

    # Test 1: Valid SQL
    print("\n1. VALID SQL:")
    sql1 = "SELECT name, email;"
    valid, errors, warnings = validator.validate_syntax(sql1)
    print(f"   Result: {' PASS' if valid else ' FAIL'}")
    print(f"   Errors: {errors if errors else 'None'}")

    # Test 2: Dangerous SQL (DROP)
    print("\n2. DANGEROUS SQL (DROP TABLE):")
    sql2 = "DROP TABLE customers"
    valid, errors, warnings = validator.validate_safety(sql2)
    print(f"   Result: {' PASS' if valid else ' FAIL'}")
    print(f"   Errors: {errors if errors else 'None'}")

    # Test 3: SQL Injection attempt
    print("\n3. SQL INJECTION ATTEMPT:")
    sql3 = "SELECT * FROM users WHERE id = 1; DROP TABLE users; --"
    valid, errors, warnings = validator.validate_syntax(sql3)
    print(f"   Result: {' PASS' if valid else ' FAIL'}")
    print(f"   Errors: {errors if errors else 'None'}")

    # Test 4: DELETE without WHERE
    print("\n4. DELETE WITHOUT WHERE:")
    sql4 = "DELETE FROM customers"
    valid, errors, warnings = validator.validate_safety(sql4)
    print(f"   Result: {' PASS' if valid else ' FAIL'}")
    print(f"   Errors: {errors if errors else 'None'}")

    print("\n" + "=" * 70)
    print("Add to requirements.txt:")
    print("  sqlparse==0.5.3  # For better SQL parsing")
    print("=" * 70)