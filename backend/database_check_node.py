"""
database_check_node.py - Database Availability Check Node (COMPLETE FIXED VERSION)

This node:
1. Tests database connection if provided
2. Verifies database accessibility
3. Retrieves basic database information
4. Handles connection errors gracefully
5. Sets appropriate flags for downstream nodes
"""

import re
from typing import Dict, Any, Optional, Tuple
from backend.state import AgentState
import logging

try:
    from sqlalchemy.engine import make_url
    from sqlalchemy.engine.url import URL
    SQLALCHEMY_AVAILABLE = True
except ImportError:
    SQLALCHEMY_AVAILABLE = False

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class DatabaseCheckNode:
    """
    Database Availability Check Node: Tests and validates database connection.

    Responsibilities:
    - Test database connection
    - Verify credentials and permissions
    - Get database metadata (name, version, etc.)
    - Handle connection errors
    - Set routing flags for next nodes
    """

    def __init__(self):
        """Initialize database check node."""
        self.connection_timeout = 5  # seconds
        self.max_connection_attempts = 2

        # Database-specific connection libraries
        self.db_drivers = {
            'postgresql': 'psycopg2',
            'mysql': 'pymysql',
            'sqlite': 'sqlite3',
            'mssql': 'pyodbc',
            'oracle': 'cx_Oracle'
        }

    def parse_connection_string(self, connection_string: str) -> Dict[str, Any]:
        """
        Parse database connection string into components using SQLAlchemy.

        Args:
            connection_string: Database URI

        Returns:
            Dict with connection components
        """
        try:
            if SQLALCHEMY_AVAILABLE:
                # Use SQLAlchemy's make_url for robust parsing
                url = make_url(connection_string)

                return {
                    'scheme': url.drivername.split('+')[0],
                    'driver': url.drivername,
                    'username': url.username,
                    'password': url.password,
                    'hostname': url.host,
                    'port': url.port,
                    'database': url.database,
                    'query_params': dict(url.query) if url.query else {},
                    'raw': connection_string
                }
            else:
                # Fallback to basic parsing if SQLAlchemy not available
                from urllib.parse import urlparse, parse_qs
                parsed = urlparse(connection_string)

                # Parse query string
                query_params = {}
                if parsed.query:
                    query_dict = parse_qs(parsed.query)
                    # Convert lists to single values
                    query_params = {k: v[0] if isinstance(v, list) and len(v) == 1 else v
                                  for k, v in query_dict.items()}

                return {
                    'scheme': parsed.scheme.split('+')[0],
                    'driver': parsed.scheme,
                    'username': parsed.username,
                    'password': parsed.password,
                    'hostname': parsed.hostname,
                    'port': parsed.port,
                    'database': parsed.path.lstrip('/') if parsed.path else None,
                    'query_params': query_params,
                    'raw': connection_string
                }
        except Exception as e:
            logger.error(f"Error parsing connection string: {str(e)}")
            return {}

    def test_postgresql_connection(self, conn_info: Dict[str, Any]) -> Tuple[bool, Optional[str], Optional[Dict]]:
        """Test PostgreSQL connection."""
        try:
            import psycopg2
            from psycopg2 import sql

            logger.info("Attempting PostgreSQL connection...")

            # Validate required fields
            if not conn_info.get('hostname'):
                return False, "Hostname is required for PostgreSQL connection", None
            if not conn_info.get('database'):
                return False, "Database name is required for PostgreSQL connection", None

            # Build connection parameters
            conn_params = {
                'host': conn_info['hostname'],
                'port': conn_info['port'] or 5432,
                'user': conn_info['username'] or 'postgres',
                'password': conn_info['password'] or '',
                'database': conn_info['database'],
                'connect_timeout': self.connection_timeout
            }

            # Add any query parameters (e.g., sslmode)
            for key, value in conn_info.get('query_params', {}).items():
                conn_params[key] = value

            conn = psycopg2.connect(**conn_params)

            # Get database info
            cursor = conn.cursor()
            cursor.execute("SELECT version();")
            version = cursor.fetchone()[0]

            cursor.execute("SELECT current_database();")
            db_name = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public';")
            table_count = cursor.fetchone()[0]

            metadata = {
                'version': version,
                'database_name': db_name,
                'table_count': table_count,
                'type': 'PostgreSQL'
            }

            cursor.close()
            conn.close()

            logger.info(f"✓ PostgreSQL connection successful: {db_name} ({table_count} tables)")
            return True, None, metadata

        except ImportError:
            error_msg = "PostgreSQL driver (psycopg2) not installed. Install with: pip install psycopg2-binary"
            logger.error(error_msg)
            return False, error_msg, None
        except Exception as e:
            error_msg = f"PostgreSQL connection failed: {str(e)}"
            logger.error(error_msg)
            return False, error_msg, None

    def test_mysql_connection(self, conn_info: Dict[str, Any]) -> Tuple[bool, Optional[str], Optional[Dict]]:
        """Test MySQL connection with comprehensive error handling."""
        try:
            import pymysql
            from pymysql import cursors

            logger.info("Attempting MySQL connection...")

            # Validate required fields
            if not conn_info.get('hostname'):
                return False, "Hostname is required for MySQL connection", None
            if not conn_info.get('database'):
                return False, "Database name is required for MySQL connection", None

            # Build connection parameters with safe defaults
            conn_params = {
                'host': conn_info['hostname'],
                'port': int(conn_info['port']) if conn_info.get('port') else 3306,
                'user': conn_info['username'] or 'root',
                'password': conn_info['password'] or '',
                'database': conn_info['database'],
                'connect_timeout': self.connection_timeout,
                'charset': 'utf8mb4',  # Default charset supporting full Unicode
                'cursorclass': cursors.Cursor,
                'autocommit': False
            }

            # Override charset if specified in query params
            if 'charset' in conn_info.get('query_params', {}):
                conn_params['charset'] = conn_info['query_params']['charset']

            # Add SSL settings if provided
            if 'ssl' in conn_info.get('query_params', {}):
                conn_params['ssl'] = {'ssl': True}

            # Handle other common query parameters
            query_params = conn_info.get('query_params', {})
            if 'unix_socket' in query_params:
                conn_params['unix_socket'] = query_params['unix_socket']
            if 'read_timeout' in query_params:
                conn_params['read_timeout'] = int(query_params['read_timeout'])
            if 'write_timeout' in query_params:
                conn_params['write_timeout'] = int(query_params['write_timeout'])

            # Attempt connection
            conn = pymysql.connect(**conn_params)

            try:
                # Get database info
                cursor = conn.cursor()

                # Get MySQL version
                cursor.execute("SELECT VERSION();")
                version = cursor.fetchone()[0]

                # Get current database name
                cursor.execute("SELECT DATABASE();")
                db_name = cursor.fetchone()[0]

                # Get table count - using uppercase column names for consistency
                cursor.execute(
                    "SELECT COUNT(*) FROM information_schema.tables "
                    "WHERE TABLE_SCHEMA = %s AND TABLE_TYPE = 'BASE TABLE';",
                    (db_name,)
                )
                table_count = cursor.fetchone()[0]

                # Get additional MySQL-specific info
                cursor.execute("SELECT @@character_set_database, @@collation_database;")
                charset_info = cursor.fetchone()

                metadata = {
                    'version': version,
                    'database_name': db_name,
                    'table_count': table_count,
                    'type': 'MySQL',
                    'charset': charset_info[0] if charset_info else 'unknown',
                    'collation': charset_info[1] if charset_info else 'unknown'
                }

                cursor.close()
                logger.info(f"✓ MySQL connection successful: {db_name} ({table_count} tables)")
                return True, None, metadata

            finally:
                # Always close connection
                conn.close()

        except ImportError:
            error_msg = "MySQL driver (pymysql) not installed. Install with: pip install pymysql"
            logger.error(error_msg)
            return False, error_msg, None
        except pymysql.Error as e:
            # Handle specific MySQL errors
            error_code = e.args[0] if e.args else None
            error_msg = str(e)

            if error_code == 1045:  # Access denied
                error_msg = f"MySQL authentication failed: Access denied for user '{conn_info.get('username')}'"
            elif error_code == 1049:  # Unknown database
                error_msg = f"MySQL database '{conn_info.get('database')}' does not exist"
            elif error_code == 2003:  # Can't connect
                error_msg = f"Cannot connect to MySQL server at {conn_info.get('hostname')}:{conn_params['port']}"
            elif error_code == 2005:  # Unknown host
                error_msg = f"Unknown MySQL host: {conn_info.get('hostname')}"
            elif error_code == 2013:  # Lost connection
                error_msg = "Lost connection to MySQL server during query"
            else:
                error_msg = f"MySQL error ({error_code}): {error_msg}"

            logger.error(error_msg)
            return False, error_msg, None
        except Exception as e:
            error_msg = f"MySQL connection failed: {str(e)}"
            logger.error(error_msg)
            return False, error_msg, None

    def test_sqlite_connection(self, conn_info: Dict[str, Any]) -> Tuple[bool, Optional[str], Optional[Dict]]:
        """Test SQLite connection."""
        try:
            import sqlite3
            import os

            logger.info("Attempting SQLite connection...")

            # SQLite path is in the connection string after sqlite:///
            db_path = conn_info['raw'].replace('sqlite:///', '')

            # Handle relative paths and special cases
            if db_path == ':memory:':
                # In-memory database
                pass
            else:
                # Check if file exists for read operations
                if not os.path.exists(db_path):
                    logger.warning(f"SQLite database file does not exist, will be created: {db_path}")

                # Check if directory exists
                db_dir = os.path.dirname(db_path)
                if db_dir and not os.path.exists(db_dir):
                    return False, f"Directory does not exist: {db_dir}", None

            conn = sqlite3.connect(db_path, timeout=self.connection_timeout)

            # Get database info
            cursor = conn.cursor()
            cursor.execute("SELECT sqlite_version();")
            version = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table';")
            table_count = cursor.fetchone()[0]

            # Get database size
            db_size = 0
            if db_path != ':memory:' and os.path.exists(db_path):
                db_size = os.path.getsize(db_path)

            metadata = {
                'version': f"SQLite {version}",
                'database_name': db_path.split('/')[-1] if db_path != ':memory:' else ':memory:',
                'table_count': table_count,
                'type': 'SQLite',
                'size_bytes': db_size
            }

            cursor.close()
            conn.close()

            logger.info(f"✓ SQLite connection successful: {db_path} ({table_count} tables)")
            return True, None, metadata

        except sqlite3.Error as e:
            error_msg = f"SQLite error: {str(e)}"
            logger.error(error_msg)
            return False, error_msg, None
        except Exception as e:
            error_msg = f"SQLite connection failed: {str(e)}"
            logger.error(error_msg)
            return False, error_msg, None

    def test_mssql_connection(self, conn_info: Dict[str, Any]) -> Tuple[bool, Optional[str], Optional[Dict]]:
        """Test Microsoft SQL Server connection."""
        try:
            import pyodbc

            logger.info("Attempting MS SQL Server connection...")

            # Validate required fields
            if not conn_info.get('hostname'):
                return False, "Hostname is required for SQL Server connection", None
            if not conn_info.get('database'):
                return False, "Database name is required for SQL Server connection", None

            # Build connection string for pyodbc
            conn_str = (
                f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                f"SERVER={conn_info['hostname']},{conn_info['port'] or 1433};"
                f"DATABASE={conn_info['database']};"
                f"UID={conn_info['username'] or 'sa'};"
                f"PWD={conn_info['password'] or ''}"
            )

            # Add encryption settings if specified
            if conn_info.get('query_params', {}).get('encrypt'):
                conn_str += ";Encrypt=yes"
            if conn_info.get('query_params', {}).get('TrustServerCertificate'):
                conn_str += ";TrustServerCertificate=yes"

            conn = pyodbc.connect(conn_str, timeout=self.connection_timeout)

            # Get database info
            cursor = conn.cursor()
            cursor.execute("SELECT @@VERSION;")
            version = cursor.fetchone()[0].split('\n')[0]

            cursor.execute("SELECT DB_NAME();")
            db_name = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE = 'BASE TABLE';")
            table_count = cursor.fetchone()[0]

            metadata = {
                'version': version,
                'database_name': db_name,
                'table_count': table_count,
                'type': 'SQL Server'
            }

            cursor.close()
            conn.close()

            logger.info(f"✓ SQL Server connection successful: {db_name} ({table_count} tables)")
            return True, None, metadata

        except ImportError:
            error_msg = "MS SQL Server driver (pyodbc) not installed. Install with: pip install pyodbc"
            logger.error(error_msg)
            return False, error_msg, None
        except pyodbc.Error as e:
            error_msg = f"SQL Server error: {str(e)}"
            logger.error(error_msg)
            return False, error_msg, None
        except Exception as e:
            error_msg = f"MS SQL Server connection failed: {str(e)}"
            logger.error(error_msg)
            return False, error_msg, None

    def test_database_connection(
            self,
            connection_string: str,
            database_type: str
    ) -> Tuple[bool, Optional[str], Optional[Dict]]:
        """
        Test database connection based on database type.

        Args:
            connection_string: Database URI
            database_type: Type of database (postgresql, mysql, etc.)

        Returns:
            Tuple of (success, error_message, metadata)
        """
        conn_info = self.parse_connection_string(connection_string)

        if not conn_info:
            return False, "Invalid connection string format", None

        # Route to appropriate database test function
        db_type = database_type.lower()

        if db_type in ['postgresql', 'postgres']:
            return self.test_postgresql_connection(conn_info)
        elif db_type == 'mysql':
            return self.test_mysql_connection(conn_info)
        elif db_type == 'sqlite':
            return self.test_sqlite_connection(conn_info)
        elif db_type in ['mssql', 'sqlserver']:
            return self.test_mssql_connection(conn_info)
        else:
            return False, f"Unsupported database type: {database_type}", None

    def __call__(self, state: AgentState) -> AgentState:
        """
        Execute the database availability check node logic.

        Args:
            state: Current AgentState

        Returns:
            Updated AgentState with connection status
        """
        logger.info("=" * 60)
        logger.info("DATABASE CHECK NODE: Checking database availability")
        logger.info("=" * 60)

        try:
            state['current_node'] = 'database_check'
            state['status'] = 'checking_database'

            # Check if database connection is provided
            if not state.get('has_database') or not state.get('database_connection'):
                logger.info("No database connection provided - will generate generic SQL")
                state['database_connected'] = False
                state['connection_error'] = None
                state['status'] = 'validated'

                logger.info("=" * 60)
                logger.info("DATABASE CHECK NODE: Skipping (no database)")
                logger.info("  Mode: Generic SQL Generation")
                logger.info("=" * 60)

                return state

            # Get connection details
            connection_string = state['database_connection']
            database_type = state.get('database_type')

            if not database_type:
                logger.error("Database type not specified")
                state['database_connected'] = False
                state['connection_error'] = "Database type not specified"
                state['status'] = 'validated'
                return state

            logger.info(f"Testing {database_type} connection...")

            # Attempt connection with retry logic
            success = False
            error_msg = None
            metadata = None

            for attempt in range(1, self.max_connection_attempts + 1):
                logger.info(f"Connection attempt {attempt}/{self.max_connection_attempts}")

                success, error_msg, metadata = self.test_database_connection(
                    connection_string,
                    database_type
                )

                if success:
                    break

                if attempt < self.max_connection_attempts:
                    logger.warning(f"Attempt {attempt} failed, retrying...")

            # Update state based on connection result
            state['database_connected'] = success

            if success:
                state['connection_error'] = None

                # Store database metadata
                if metadata:
                    state['database_metadata'] = metadata
                    logger.info(f"Database info: {metadata}")

                logger.info("=" * 60)
                logger.info("DATABASE CHECK NODE: Connection successful")
                logger.info(f"  Database: {metadata.get('database_name')}")
                logger.info(f"  Version: {metadata.get('version')}")
                logger.info(f"  Tables: {metadata.get('table_count')}")
                logger.info("=" * 60)

            else:
                state['connection_error'] = error_msg
                logger.error(f"Connection failed: {error_msg}")

                # Provide helpful error messages
                if "not installed" in error_msg.lower():
                    state['error_message'] = (
                        f"Database driver not installed. {error_msg} "
                        "Alternatively, I can generate generic SQL without database connection."
                    )
                elif "timeout" in error_msg.lower():
                    state['error_message'] = (
                        "Database connection timeout. Please check: "
                        "1) Database server is running, "
                        "2) Network connectivity, "
                        "3) Firewall settings"
                    )
                elif "authentication" in error_msg.lower() or "password" in error_msg.lower() or "access denied" in error_msg.lower():
                    state['error_message'] = (
                        "Database authentication failed. Please verify your username and password."
                    )
                elif "does not exist" in error_msg.lower():
                    state['error_message'] = (
                        f"Database does not exist. Please verify the database name."
                    )
                else:
                    state['error_message'] = f"Database connection failed: {error_msg}"

                logger.info("=" * 60)
                logger.info("DATABASE CHECK NODE: Connection failed")
                logger.info(f"  Error: {error_msg}")
                logger.info("  Fallback: Will generate generic SQL")
                logger.info("=" * 60)

            return state

        except Exception as e:
            logger.error(f"Error in database check node: {str(e)}", exc_info=True)
            state['database_connected'] = False
            state['connection_error'] = str(e)
            state['status'] = 'validated'
            state['current_node'] = 'database_check'
            return state


# ==========================================
# HELPER FUNCTION
# ==========================================

def create_database_check_node() -> DatabaseCheckNode:
    """
    Factory function to create a database check node instance.

    Returns:
        DatabaseCheckNode instance ready to be used in LangGraph
    """
    return DatabaseCheckNode()


# ==========================================
# EXAMPLE USAGE
# ==========================================

if __name__ == "__main__":
    """Test the database check node independently."""
    from backend.state import create_initial_state
    from backend.start_node import create_start_node
    from backend.input_validation_node import create_input_validation_node

    print("\n" + "=" * 60)
    print("TEST 1: No database connection (generic mode)")
    print("=" * 60)

    # Test 1: No database
    state = create_initial_state(
        user_question="Show me all customers"
    )

    start_node = create_start_node()
    state = start_node(state)

    validation_node = create_input_validation_node()
    state = validation_node(state)

    db_check_node = create_database_check_node()
    result = db_check_node(state)

    print(f"\nDatabase Connected: {result['database_connected']}")
    print(f"Has Database: {result['has_database']}")
    print(f"Status: {result['status']}")

    print("\n" + "=" * 60)
    print("TEST 2: SQLite database (likely to work)")
    print("=" * 60)

    # Test 2: SQLite (create a test database)
    import sqlite3
    import tempfile
    import os

    # Create temporary SQLite database
    temp_db = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
    temp_db_path = temp_db.name
    temp_db.close()

    # Create a test table
    conn = sqlite3.connect(temp_db_path)
    cursor = conn.cursor()
    cursor.execute("CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT, email TEXT)")
    cursor.execute("INSERT INTO customers VALUES (1, 'John Doe', 'john@example.com')")
    conn.commit()
    conn.close()

    state = create_initial_state(
        user_question="Show me all customers",
        database_connection=f"sqlite:///{temp_db_path}"
    )

    state = start_node(state)
    state = validation_node(state)
    result = db_check_node(state)

    print(f"\nDatabase Connected: {result['database_connected']}")
    print(f"Connection Error: {result.get('connection_error')}")

    # Cleanup
    os.unlink(temp_db_path)

    print("\n" + "=" * 60)
    print("TEST 3: Invalid PostgreSQL connection")
    print("=" * 60)

    # Test 3: Invalid connection
    state = create_initial_state(
        user_question="Show me all orders",
        database_connection="postgresql://invalid:invalid@localhost:5432/invalid_db"
    )

    state = start_node(state)
    state = validation_node(state)
    result = db_check_node(state)

    print(f"\nDatabase Connected: {result['database_connected']}")
    print(f"Connection Error: {result.get('connection_error')}")
    print(f"Error Message: {result.get('error_message')}")

    print("\n" + "=" * 60)
    print("TEST 4: MySQL connection (driver check)")
    print("=" * 60)

    # Test 4: MySQL (will likely fail with driver not installed)
    state = create_initial_state(
        user_question="Show sales data",
        database_connection="mysql+pymysql://root:root@127.0.0.1:3307/betaempower",
        database_type = "mysql"
    )

    state = start_node(state)
    state = validation_node(state)
    result = db_check_node(state)

    print(f"\nDatabase Connected: {result['database_connected']}")
    print(f"Connection Error: {result.get('connection_error')}")

    print("\n" + "=" * 60)
    print("All tests completed!")
    print("=" * 60)