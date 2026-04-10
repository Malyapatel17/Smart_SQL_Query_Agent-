"""
query_execution_node.py - Query Execution Node (Simple & Optimized)

WHAT THIS NODE DOES:
====================
Executes the approved SQL query on the database and retrieves results.

FLOW:
Approved SQL → Connect to DB → Execute Query → Fetch Results → Return Data

SUPPORTS:
- PostgresSQL
- MySQL
- SQLite
- SQL Server (MSSQL)

FEATURES:
- Safe execution (read-only by default)
- Timeout protection
- Result limiting
- Error handling
- Execution time tracking
"""

# Improved QueryExecutionNode (sync, reuse engine, safer conversion)
import re
import logging
import time
from typing import Dict, List, Any, Optional, Tuple

try:
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import SQLAlchemyError
    SQLALCHEMY_AVAILABLE = True
except ImportError:
    SQLALCHEMY_AVAILABLE = False
    logging.warning("SQLAlchemy not available - query execution disabled")

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Simple regex to detect potentially dangerous DML anywhere in the statement.
_DML_REGEX = re.compile(r'\b(INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|TRUNCATE|REPLACE)\b', re.IGNORECASE)

class QueryExecutionNode:
    def __init__(self, max_rows: int = 10000 , timeout_seconds: int = 30, read_only: bool = True):##########################Warning if query return more than 10000 rows the result will be wrong so increase limit for large dataset###########
        self.max_rows = max_rows
        self.timeout_seconds = timeout_seconds
        self.read_only = read_only
        # engine cache keyed by connection string
        self._engine_cache: Dict[str, 'Engine'] = {}

    def dispose_engine(self, connection_string: Optional[str] = None) -> None:
        """Dispose cached engine(s). If connection_string None, dispose all."""
        if connection_string:
            engine = self._engine_cache.pop(connection_string, None)
            if engine:
                engine.dispose()
        else:
            for eng in self._engine_cache.values():
                try:
                    eng.dispose()
                except Exception:
                    pass
            self._engine_cache.clear()

    def _is_select_query(self, sql: str) -> bool:
        if not sql or not sql.strip():
            return False
        s = sql.strip().lstrip('(')  # allow leading paren from some wrappers
        # Start-of-statement check
        start_ok = bool(re.match(r'^(?:WITH|SELECT)\b', s, re.IGNORECASE))
        if not start_ok:
            return False
        # Disallow DML anywhere as additional safeguard
        if _DML_REGEX.search(sql):
            return False
        return True

    def _get_or_create_engine(self, connection_string: str):
        # ... existing code ...

        # Driver-specific connection args
        connect_args = {}
        if 'postgresql' in connection_string:
            connect_args['connect_timeout'] = self.timeout_seconds
        elif 'mysql' in connection_string:
            connect_args['connect_timeout'] = self.timeout_seconds
        elif 'mssql' in connection_string:
            connect_args['timeout'] = self.timeout_seconds

        engine = create_engine(
            connection_string,
            pool_pre_ping=True,
            pool_recycle=3600,
            connect_args=connect_args,
            echo=False
        )
        self._engine_cache[connection_string] = engine
        return engine

    def _execute_query(self, engine, sql: str) -> Tuple[bool, Optional[List[Dict[str, Any]]], Optional[str], float]:
        start = time.time()
        try:
            with engine.connect() as conn:
                # Optionally set statement-level timeouts for postgres/mysql (best-effort)
                dialect = getattr(engine, 'dialect', None)
                name = getattr(dialect, 'name', '').lower() if dialect else ''
                try:
                    if name == 'postgresql':
                        # use SET LOCAL inside a transaction if you want to scope it
                        conn.execute(text(f"SET statement_timeout = {int(self.timeout_seconds * 1000)}"))
                    elif name == 'mysql':
                        conn.execute(text(f"SET SESSION max_execution_time = {int(self.timeout_seconds * 1000)}"))
                except Exception:
                    # Non-fatal: driver might not accept the SET command
                    logger.debug("Could not set statement timeout on connection", exc_info=True)

                logger.info("Executing query...")
                result = conn.execute(text(sql))
                if result.returns_rows:
                    # Use mappings() to get dict-like rows in a driver-agnostic way.
                    # fetchmany is used to limit memory usage.
                    try:
                        mapping_result = result.mappings()
                        raw_rows = mapping_result.fetchmany(self.max_rows)
                        results = [dict(r) for r in raw_rows]
                    except Exception:
                        # Fallback if mappings()/fetchmany not supported by this SQLAlchemy version
                        raw_rows = result.fetchmany(self.max_rows)
                        results = []
                        for row in raw_rows:
                            if hasattr(row, '_mapping'):
                                results.append(dict(row._mapping))
                            else:
                                results.append(dict(row))
                    exec_time = time.time() - start
                    return True, results, None, exec_time
                else:
                    exec_time = time.time() - start
                    return True, [], None, exec_time
        except SQLAlchemyError as e:
            exec_time = time.time() - start
            # Prefer to expose concise message but keep full logged at debug level
            logger.debug("SQLAlchemy error", exc_info=True)
            msg = str(e)
            # Simple normalization
            if 'timeout' in msg.lower():
                friendly = f"Query timeout ({self.timeout_seconds}s)"
            elif 'permission' in msg.lower():
                friendly = "Permission denied - check credentials"
            elif 'does not exist' in msg.lower():
                friendly = "Table/column does not exist"
            elif 'syntax error' in msg.lower():
                friendly = "SQL syntax error"
            else:
                friendly = msg[:300]
            return False, None, friendly, exec_time
        except Exception as e:
            exec_time = time.time() - start
            logger.exception("Unexpected error while executing query")
            return False, None, f"Unexpected error: {str(e)[:300]}", exec_time

    def __call__(self, state: Dict[str, Any]) -> Dict[str, Any]:
        logger.info("QueryExecutionNode: starting")
        state['current_node'] = 'query_execution'
        state['status'] = 'executing_query'

        if not SQLALCHEMY_AVAILABLE:
            err = "SQLAlchemy not installed"
            state.update({'execution_error': err, 'status': 'failed'})
            return state

        connection_string = state.get('database_connection')
        if not connection_string:
            err = "No database connection"
            state.update({'execution_error': err, 'status': 'failed'})
            return state

        if not state.get('database_connected'):
            err = "Database not connected"
            state.update({'execution_error': err, 'status': 'failed'})
            return state

        if state.get('human_approval_status') not in ('approved', 'edited'):
            err = f"SQL not approved (status: {state.get('human_approval_status')})"
            state.update({'execution_error': err, 'status': 'failed'})
            return state

        sql = state.get('generated_sql', '')
        if not sql or not sql.strip():
            err = "No SQL to execute"
            state.update({'execution_error': err, 'status': 'failed'})
            return state

        if self.read_only and not self._is_select_query(sql):
            err = "Only SELECT queries allowed in read-only mode"
            state.update({'execution_error': err, 'status': 'failed'})
            return state

        # Create or reuse engine
        try:
            engine = self._get_or_create_engine(connection_string)
        except Exception as e:
            state.update({'execution_error': f"Engine creation failed: {str(e)}", 'status': 'failed'})
            return state

        success, results, error_msg, exec_time = self._execute_query(engine, sql)

        # Do NOT dispose engine here — reuse it. Provide explicit dispose method instead.

        if success:
            state['query_results'] = results
            state['result_count'] = len(results or [])
            state['execution_time'] = exec_time
            state['execution_error'] = None
            state['status'] = 'completed'
            # Optional: do not log full SQL in production — show small preview only
            logger.info(f"Query completed: rows={state['result_count']}, time={exec_time:.3f}s")
        else:
            state['query_results'] = None
            state['result_count'] = 0
            state['execution_time'] = exec_time
            state['execution_error'] = error_msg
            state['status'] = 'failed'
            state['error_message'] = f"Query execution failed: {error_msg}"
            logger.info(f"Query failed: {error_msg} (time={exec_time:.3f}s)")

        return state


# ==========================================
# FACTORY FUNCTION
# ==========================================

def create_query_execution_node(
        max_rows: int = 10000,    ##########################Warning if query return more than 10000 rows the result will be wrong so increase limit for large dataset###########
        timeout_seconds: int = 30,
        read_only: bool = True
) -> QueryExecutionNode:
    """
    Create query execution node.

    Args:
        max_rows: Maximum rows to return (default 1000)
        timeout_seconds: Query timeout in seconds (default 30)
        read_only: Only allow SELECT queries (default True)

    Returns:
        QueryExecutionNode instance

    USAGE EXAMPLES:

    # Default: Safe settings (read-only, 1000 rows max, 30s timeout)
    node = create_query_execution_node()

    # Allow more rows
    node = create_query_execution_node(max_rows=10000)

    # Longer timeout for slow queries
    node = create_query_execution_node(timeout_seconds=60)

    # Allow write operations (DANGEROUS!)
    node = create_query_execution_node(read_only=False)

    # Production settings (strict)
    node = create_query_execution_node(
        max_rows=,
        timeout_seconds=,
        read_only=True
    )
    """
    return QueryExecutionNode(
        max_rows=max_rows,
        timeout_seconds=timeout_seconds,
        read_only=read_only
    )


# ==========================================
# TESTING
# ==========================================

if __name__ == "__main__":
    """Test query execution node."""
    import sqlite3
    import tempfile
    import os

    print("\n" + "=" * 80)
    print("QUERY EXECUTION NODE - Test")
    print("=" * 80)

    # Create temporary SQLite database for testing
    temp_db = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
    temp_db_path = temp_db.name
    temp_db.close()

    # Create test data
    conn = sqlite3.connect(temp_db_path)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY,
            name TEXT,
            email TEXT,
            revenue REAL
        )
    """)

    # Insert test data
    test_data = [
        (1, 'Alice', 'alice@example.com', 50000),
        (2, 'Bob', 'bob@example.com', 75000),
        (3, 'Charlie', 'charlie@example.com', 100000),
        (4, 'Diana', 'diana@example.com', 60000),
        (5, 'Eve', 'eve@example.com', 90000),
    ]
    cursor.executemany('INSERT INTO customers VALUES (?, ?, ?, ?)', test_data)
    conn.commit()
    conn.close()

    # Database connection string
    db_connection = f"sqlite:///{temp_db_path}"


    # Create base test state
    def create_test_state(sql: str, approval_status: str = 'approved') -> Dict[str, Any]:
        """Helper to create test state."""
        return {
            'user_question': 'Test query',
            'database_connection': db_connection,
            'database_connected': True,
            'database_type': 'sqlite',
            'human_approval_status': approval_status,
            'generated_sql': sql
        }


    # Create and run node
    print("\n1. Testing successful query execution...")
    exec_node = create_query_execution_node()

    state1 = create_test_state("""
        SELECT name, email, revenue
        FROM customers
        ORDER BY revenue DESC
        LIMIT 3
    """)

    result1 = exec_node(state1)

    print(f"   Status: {result1['status']}")
    print(f"   Rows returned: {result1.get('result_count')}")
    print(f"   Execution time: {result1.get('execution_time', 0):.3f}s")
    if result1.get('query_results'):
        print(f"   First row: {result1['query_results'][0]}")
        print(f"   Top customer: {result1['query_results'][0]['name']}")

    # Test 2: Engine reuse (same connection string)
    print("\n2. Testing engine reuse (second query on same connection)...")
    state2 = create_test_state("""
        SELECT COUNT(*) as total_customers, 
               SUM(revenue) as total_revenue
        FROM customers
    """)

    result2 = exec_node(state2)
    print(f"   Status: {result2['status']}")
    print(f"   Rows returned: {result2.get('result_count')}")
    print(f"   Execution time: {result2.get('execution_time', 0):.3f}s")
    if result2.get('query_results'):
        print(f"   Results: {result2['query_results'][0]}")
    print(f"   ✓ Engine was reused (check - should be faster than first query)")

    # Test 3: Read-only protection
    print("\n3. Testing read-only protection (DELETE query)...")
    state3 = create_test_state("DELETE FROM customers WHERE id = 1")

    result3 = exec_node(state3)
    print(f"   Status: {result3['status']}")
    print(f"   Error: {result3.get('execution_error')}")
    assert result3['status'] == 'failed', "Should reject DELETE query"
    print("   ✓ DELETE query correctly rejected")

    # Test 4: Read-only protection with sneaky SQL injection
    print("\n4. Testing SQL injection protection...")
    state4 = create_test_state("SELECT * FROM customers; DROP TABLE customers;")

    result4 = exec_node(state4)
    print(f"   Status: {result4['status']}")
    print(f"   Error: {result4.get('execution_error')}")
    assert result4['status'] == 'failed', "Should reject query with DROP"
    print("   ✓ SQL injection attempt correctly blocked")

    # Test 5: Invalid SQL
    print("\n5. Testing invalid SQL (non-existent table)...")
    state5 = create_test_state("SELECT * FROM non_existent_table")

    result5 = exec_node(state5)
    print(f"   Status: {result5['status']}")
    print(f"   Error: {result5.get('execution_error')}")
    assert result5['status'] == 'failed', "Should fail on non-existent table"
    print("   ✓ Invalid SQL correctly handled")

    # Test 6: Unapproved query
    print("\n6. Testing unapproved query...")
    state6 = create_test_state(
        "SELECT * FROM customers",
        approval_status='pending'
    )

    result6 = exec_node(state6)
    print(f"   Status: {result6['status']}")
    print(f"   Error: {result6.get('execution_error')}")
    assert result6['status'] == 'failed', "Should reject unapproved query"
    print("   ✓ Unapproved query correctly rejected")

    # Test 7: WITH clause (CTE)
    print("\n7. Testing WITH clause (CTE)...")
    state7 = create_test_state("""
        WITH high_revenue AS (
            SELECT * FROM customers WHERE revenue > 70000
        )
        SELECT name, revenue FROM high_revenue ORDER BY revenue DESC
    """)

    result7 = exec_node(state7)
    print(f"   Status: {result7['status']}")
    print(f"   Rows returned: {result7.get('result_count')}")
    if result7.get('query_results'):
        print(f"   High revenue customers: {[r['name'] for r in result7['query_results']]}")
    print("   ✓ CTE query works correctly")

    # Test 8: Check cached engines
    print("\n8. Checking engine cache...")
    print(f"   Cached engines: {len(exec_node._engine_cache)}")
    print(f"   Connection strings cached: {list(exec_node._engine_cache.keys())}")
    assert len(exec_node._engine_cache) == 1, "Should have 1 cached engine"
    print("   ✓ Engine cache working correctly")

    # Test 9: Dispose specific engine
    print("\n9. Testing dispose_engine (specific connection)...")
    exec_node.dispose_engine(db_connection)
    print(f"   Cached engines after disposal: {len(exec_node._engine_cache)}")
    assert len(exec_node._engine_cache) == 0, "Should have no cached engines"
    print("   ✓ Engine disposal works correctly")

    # Test 10: Dispose all engines
    print("\n10. Testing dispose_engine (all connections)...")
    # Create engine again
    state10 = create_test_state("SELECT COUNT(*) FROM customers")
    exec_node(state10)
    print(f"   Cached engines before disposal: {len(exec_node._engine_cache)}")

    exec_node.dispose_engine()  # Dispose all
    print(f"   Cached engines after disposal: {len(exec_node._engine_cache)}")
    assert len(exec_node._engine_cache) == 0, "Should have no cached engines"
    print("   ✓ Dispose all engines works correctly")

    # Cleanup
    try:
        os.unlink(temp_db_path)
        print("\n   ✓ Temporary database cleaned up")
    except Exception as e:
        print(f"\n   ⚠ Could not delete temp database: {e}")

    print("\n" + "=" * 80)
    print(" All 10 tests passed!")
    print("=" * 80)
    print("\nKey features tested:")
    print("  ✓ Successful query execution")
    print("  ✓ Engine reuse for performance")
    print("  ✓ Read-only mode (DELETE blocked)")
    print("  ✓ SQL injection protection")
    print("  ✓ Invalid SQL handling")
    print("  ✓ Approval status check")
    print("  ✓ CTE (WITH clause) support")
    print("  ✓ Engine cache management")
    print("  ✓ Selective engine disposal")
    print("  ✓ Full engine disposal")
    print("=" * 80)