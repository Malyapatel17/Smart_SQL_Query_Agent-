"""
schema_retrieval_node.py - Enhanced Schema Retrieval Node (Production-Ready)

This node:
1. Retrieves database schema with intelligent caching
2. Uses semantic similarity for table selection
3. Gets column descriptions and metadata
4. Optimizes token usage for LLM context
5. Filters schema based on relevance scoring
"""

import re
import json
import hashlib
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime, timedelta
from backend.state import AgentState
import logging

try:
    from sqlalchemy import create_engine, inspect, MetaData, Table, text
    from sqlalchemy.engine import Engine
    SQLALCHEMY_AVAILABLE = True
except ImportError:
    SQLALCHEMY_AVAILABLE = False

try:
    from sentence_transformers import SentenceTransformer, util
    import numpy as np
    EMBEDDINGS_AVAILABLE = True
except ImportError:
    EMBEDDINGS_AVAILABLE = False
    logging.warning("sentence-transformers not available. Install with: pip install sentence-transformers")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class SchemaCache:
    """
    Intelligent schema caching system to avoid repeated database queries.
    """

    def __init__(self, ttl_seconds: int = 3600):
        """
        Initialize cache with TTL (time-to-live).

        Args:
            ttl_seconds: Cache expiration time in seconds (default: 1 hour)
        """
        self.cache = {}
        self.ttl_seconds = ttl_seconds

    def _get_cache_key(self, connection_string: str, table_name: Optional[str] = None) -> str:
        """Generate cache key from connection string and table name."""
        key_parts = [connection_string]
        if table_name:
            key_parts.append(table_name)
        key_str = "|".join(key_parts)
        return hashlib.md5(key_str.encode()).hexdigest()

    def get(self, connection_string: str, table_name: Optional[str] = None) -> Optional[Any]:
        """Get cached value if not expired."""
        cache_key = self._get_cache_key(connection_string, table_name)

        if cache_key in self.cache:
            cached_data, timestamp = self.cache[cache_key]
            age = (datetime.now() - timestamp).total_seconds()

            if age < self.ttl_seconds:
                logger.info(f"✓ Cache hit: {table_name or 'all_tables'} (age: {age:.0f}s)")
                return cached_data
            else:
                logger.info(f"Cache expired: {table_name or 'all_tables'}")
                del self.cache[cache_key]

        return None

    def set(self, connection_string: str, data: Any, table_name: Optional[str] = None):
        """Store value in cache with timestamp."""
        cache_key = self._get_cache_key(connection_string, table_name)
        self.cache[cache_key] = (data, datetime.now())
        logger.info(f"✓ Cached: {table_name or 'all_tables'}")

    def clear(self):
        """Clear all cached data."""
        self.cache.clear()
        logger.info("Cache cleared")


class SemanticTableSelector:
    """
    Uses semantic embeddings to find relevant tables based on question similarity.
    """

    def __init__(self):
        """Initialize semantic selector with embedding model."""
        self.model = None
        if EMBEDDINGS_AVAILABLE:
            try:
                # Use lightweight model for speed
                self.model = SentenceTransformer('all-MiniLM-L6-v2')
                logger.info("✓ Semantic table selector initialized")
            except Exception as e:
                logger.warning(f"Failed to load embedding model: {str(e)}")

    def compute_relevance_scores(
        self,
        question: str,
        table_metadata: List[Dict[str, Any]]
    ) -> List[Tuple[str, float]]:
        """
        Compute semantic similarity scores between question and tables.

        Args:
            question: User's natural language query
            table_metadata: List of dicts with table name, columns, descriptions

        Returns:
            List of (table_name, score) tuples sorted by relevance
        """
        if not self.model:
            # Fallback to keyword matching
            return self._keyword_based_scoring(question, table_metadata)

        try:
            # Encode question once
            question_embedding = self.model.encode(question, convert_to_tensor=True)

            # Batch encode all table descriptions for efficiency
            table_texts = [self._create_table_description(meta) for meta in table_metadata]
            table_embeddings = self.model.encode(table_texts, convert_to_tensor=True)

            # Compute cosine similarities using optimized utility
            similarities = util.cos_sim(question_embedding, table_embeddings)[0]

            # Create scored list
            scores = [
                (table_metadata[i]['table_name'], float(similarities[i]))
                for i in range(len(table_metadata))
            ]

            # Sort by score descending
            scores.sort(key=lambda x: x[1], reverse=True)

            logger.info(f"Semantic scores computed for {len(scores)} tables")
            return scores

        except Exception as e:
            logger.error(f"Error computing semantic scores: {str(e)}")
            return self._keyword_based_scoring(question, table_metadata)

    def _create_table_description(self, table_meta: Dict[str, Any]) -> str:
        """Create rich text description of table for embedding."""
        parts = [table_meta['table_name']]

        # Add column names
        if 'columns' in table_meta:
            col_names = [col['name'] for col in table_meta['columns']]
            parts.extend(col_names)

        # Add table comment if available
        if 'comment' in table_meta and table_meta['comment']:
            parts.append(table_meta['comment'])

        return " ".join(parts)

    def _keyword_based_scoring(
        self,
        question: str,
        table_metadata: List[Dict[str, Any]]
    ) -> List[Tuple[str, float]]:
        """Fallback keyword-based scoring when embeddings unavailable."""
        question_lower = question.lower()
        question_words = set(re.findall(r'\b\w+\b', question_lower))

        scores = []
        for table_meta in table_metadata:
            table_name = table_meta['table_name']
            table_lower = table_name.lower()

            # Count word overlaps
            table_words = set(re.findall(r'\b\w+\b', table_lower))

            # Add column words
            if 'columns' in table_meta:
                for col in table_meta['columns']:
                    col_words = set(re.findall(r'\b\w+\b', col['name'].lower()))
                    table_words.update(col_words)

            overlap = len(question_words & table_words)
            score = overlap / max(len(question_words), 1)

            scores.append((table_name, score))

        scores.sort(key=lambda x: x[1], reverse=True)
        return scores


class SchemaRetrievalNode:
    """
    Enhanced Schema Retrieval Node with production features.
    """

    def __init__(
        self,
        max_tables: int = 10,
        sample_rows: int = 3,
        max_tokens: int = 4000,
        cache_ttl: int = 3600
    ):
        """
        Initialize schema retrieval node.

        Args:
            max_tables: Maximum tables to retrieve
            sample_rows: Sample rows per table
            max_tokens: Maximum tokens for schema context
            cache_ttl: Cache time-to-live in seconds
        """
        self.max_tables_to_retrieve = max_tables
        self.sample_rows_per_table = sample_rows
        self.max_tokens = max_tokens

        # Initialize caching and semantic selection
        self.cache = SchemaCache(ttl_seconds=cache_ttl)
        self.semantic_selector = SemanticTableSelector()

    def create_engine_from_state(self, state: AgentState) -> Optional[Engine]:
        """Create SQLAlchemy engine from state."""
        if not SQLALCHEMY_AVAILABLE:
            logger.error("SQLAlchemy not available")
            return None

        try:
            connection_string = state.get('database_connection')
            if not connection_string:
                return None

            engine = create_engine(
                connection_string,
                pool_pre_ping=True,
                pool_recycle=3600,
                echo=False
            )
            return engine

        except Exception as e:
            logger.error(f"Error creating engine: {str(e)}")
            return None

    def get_all_tables_with_metadata(self, engine: Engine) -> List[Dict[str, Any]]:
        """
        Get all tables with basic metadata for semantic selection.

        Args:
            engine: SQLAlchemy engine

        Returns:
            List of table metadata dicts
        """
        try:
            inspector = inspect(engine)
            tables = inspector.get_table_names()

            table_metadata = []
            for table_name in tables:
                # Get basic column info (lightweight)
                columns = inspector.get_columns(table_name)

                # Try to get table comment
                table_comment = None
                try:
                    table_comment = inspector.get_table_comment(table_name)
                    if isinstance(table_comment, dict):
                        table_comment = table_comment.get('text')
                except:
                    pass

                table_metadata.append({
                    'table_name': table_name,
                    'columns': columns,
                    'comment': table_comment
                })

            logger.info(f"Retrieved metadata for {len(table_metadata)} tables")
            return table_metadata

        except Exception as e:
            logger.error(f"Error retrieving table metadata: {str(e)}")
            return []

    def get_table_schema_enhanced(
        self,
        engine: Engine,
        table_name: str,
        connection_string: str
    ) -> Dict[str, Any]:
        """
        Get enhanced schema with column descriptions and constraints.

        Args:
            engine: SQLAlchemy engine
            table_name: Table name
            connection_string: Connection string for caching

        Returns:
            Enhanced schema dict
        """
        # Check cache first
        cached = self.cache.get(connection_string, table_name)
        if cached:
            return cached

        try:
            inspector = inspect(engine)

            # Get columns with enhanced info
            columns = inspector.get_columns(table_name)

            # Enhance columns with descriptions (PostgresSQL example)
            try:
                with engine.connect() as conn:
                    if engine.dialect.name == 'postgresql':
                        query = text("""
                            SELECT 
                                a.attname as column_name,
                                d.description as column_description
                            FROM pg_class c
                            JOIN pg_attribute a ON a.attrelid = c.oid
                            LEFT JOIN pg_description d ON d.objoid = c.oid 
                                AND d.objsubid = a.attnum
                            WHERE c.relname = :table_name
                                AND a.attnum > 0
                                AND NOT a.attisdropped
                        """)
                        result = conn.execute(query, {"table_name": table_name})
                        descriptions = {row[0]: row[1] for row in result if row[1]}

                        # Add descriptions to columns
                        for col in columns:
                            col['description'] = descriptions.get(col['name'])
            except:
                pass  # Descriptions are optional

            # Get primary keys
            pk_constraint = inspector.get_pk_constraint(table_name)
            primary_keys = pk_constraint.get('constrained_columns', [])

            # Get foreign keys
            foreign_keys = inspector.get_foreign_keys(table_name)

            # Get indexes
            indexes = inspector.get_indexes(table_name)

            # Get unique constraints
            unique_constraints = []
            try:
                unique_constraints = inspector.get_unique_constraints(table_name)
            except:
                pass

            # Get check constraints
            check_constraints = []
            try:
                check_constraints = inspector.get_check_constraints(table_name)
            except:
                pass

            schema = {
                'table_name': table_name,
                'columns': columns,
                'primary_keys': primary_keys,
                'foreign_keys': foreign_keys,
                'indexes': indexes,
                'unique_constraints': unique_constraints,
                'check_constraints': check_constraints
            }

            # Cache the result
            self.cache.set(connection_string, schema, table_name)

            logger.info(f"Retrieved enhanced schema for '{table_name}': {len(columns)} columns")
            return schema

        except Exception as e:
            logger.error(f"Error retrieving schema for '{table_name}': {str(e)}")
            return {}

    def get_sample_data(self, engine: Engine, table_name: str, limit: int = 3) -> List[Dict]:
        """Get sample rows from table."""
        try:
            with engine.connect() as conn:
                dialect = engine.dialect.name

                if dialect == 'mssql':
                    query = text(f"SELECT TOP {limit} * FROM {table_name}")
                elif dialect == 'oracle':
                    query = text(f"SELECT * FROM {table_name} WHERE ROWNUM <= {limit}")
                else:
                    query = text(f"SELECT * FROM {table_name} LIMIT {limit}")

                result = conn.execute(query)

                rows = []
                for row in result:
                    if hasattr(row, '_mapping'):
                        rows.append(dict(row._mapping))
                    else:
                        rows.append(dict(row))

                logger.info(f"Retrieved {len(rows)} sample rows from '{table_name}'")
                return rows

        except Exception as e:
            logger.error(f"Error retrieving sample data from '{table_name}': {str(e)}")
            return []

    def identify_relevant_tables(
        self,
        table_metadata: List[Dict[str, Any]],
        user_question: str,
        entities: Dict[str, List[str]]
    ) -> List[str]:
        """
        Identify relevant tables using semantic similarity.

        Args:
            table_metadata: All table metadata
            user_question: User's question
            entities: Extracted entities

        Returns:
            List of relevant table names
        """
        # Use semantic selector to score tables
        scores = self.semantic_selector.compute_relevance_scores(
            user_question,
            table_metadata
        )

        # Filter tables with score above threshold
        threshold = 0.1  # Adjust based on testing
        relevant_tables = [
            table_name for table_name, score in scores
            if score > threshold
        ][:self.max_tables_to_retrieve]

        # If no tables pass threshold, take top N
        if not relevant_tables:
            relevant_tables = [table_name for table_name, _ in scores[:self.max_tables_to_retrieve]]

        logger.info(f"Identified {len(relevant_tables)} relevant tables")
        for table_name, score in scores[:len(relevant_tables)]:
            logger.info(f"  - {table_name}: {score:.3f}")

        return relevant_tables

    def format_schema_for_llm(
        self,
        table_schemas: List[Dict[str, Any]],
        sample_data: Dict[str, List[Dict]],
        max_tokens: int
    ) -> str:
        """
        Format schema with token optimization.

        Args:
            table_schemas: Table schemas
            sample_data: Sample data
            max_tokens: Maximum tokens allowed

        Returns:
            Optimized schema string
        """
        schema_text = "DATABASE SCHEMA:\n\n"
        estimated_tokens = 10

        for schema in table_schemas:
            table_name = schema['table_name']
            columns = schema['columns']
            primary_keys = schema['primary_keys']
            foreign_keys = schema['foreign_keys']

            # Start building table section
            table_section = f"Table: {table_name}\n"
            table_section += "-" * 60 + "\n"
            table_section += "Columns:\n"

            for col in columns:
                col_name = col['name']
                col_type = str(col['type'])
                nullable = "NULL" if col['nullable'] else "NOT NULL"
                pk_marker = " [PK]" if col_name in primary_keys else ""

                # Add column description if available
                desc = ""
                if 'description' in col and col['description']:
                    desc = f" -- {col['description'][:50]}"

                table_section += f"  - {col_name}: {col_type} {nullable}{pk_marker}{desc}\n"

            # Foreign Keys (abbreviated)
            if foreign_keys:
                table_section += "\nRelationships:\n"
                for fk in foreign_keys[:3]:  # Limit to 3 FKs
                    constrained = ', '.join(fk['constrained_columns'])
                    referred = fk['referred_table']
                    table_section += f"  - {constrained} → {referred}\n"

            # Sample Data (compact format)
            if table_name in sample_data and sample_data[table_name]:
                table_section += "\nSample (3 rows):\n"
                rows = sample_data[table_name][:2]  # Reduce to 2 rows for space

                if rows:
                    # Show only first 5 columns
                    col_names = list(rows[0].keys())[:5]

                    for row in rows:
                        values = [str(row.get(col, 'NULL'))[:20] for col in col_names]
                        table_section += f"  {' | '.join(values)}\n"

            table_section += "\n"

            # Estimate tokens (rough: 1 token ≈ 4 characters)
            section_tokens = len(table_section) // 4

            if estimated_tokens + section_tokens > max_tokens:
                logger.warning(f"Token limit reached. Truncating schema at table '{table_name}'")
                break

            schema_text += table_section
            estimated_tokens += section_tokens

        logger.info(f"Schema formatted (~{estimated_tokens} tokens)")
        return schema_text

    def __call__(self, state: AgentState) -> AgentState:
        """Execute schema retrieval with enhancements."""
        logger.info("=" * 60)
        logger.info("SCHEMA RETRIEVAL NODE: Enhanced retrieval starting")
        logger.info("=" * 60)

        try:
            state['current_node'] = 'schema_retrieval'
            state['status'] = 'retrieving_schema'

            if not state.get('database_connected'):
                logger.info("Database not connected - skipping")
                state['schema_context'] = None
                state['relevant_tables'] = []
                state['sample_data'] = None
                return state

            if not SQLALCHEMY_AVAILABLE:
                logger.error("SQLAlchemy not available")
                state['connection_error'] = "SQLAlchemy required"
                state['schema_context'] = None
                state['relevant_tables'] = []
                return state

            engine = self.create_engine_from_state(state)
            if not engine:
                logger.error("Failed to create engine")
                state['schema_context'] = None
                state['relevant_tables'] = []
                return state

            connection_string = state['database_connection']

            # Step 1: Get all tables with metadata (check cache)
            logger.info("Step 1: Getting table metadata...")
            cached_metadata = self.cache.get(connection_string, 'all_tables')

            if cached_metadata:
                table_metadata = cached_metadata
            else:
                table_metadata = self.get_all_tables_with_metadata(engine)
                self.cache.set(connection_string, table_metadata, 'all_tables')

            if not table_metadata:
                logger.warning("No tables found")
                state['schema_context'] = "No tables found."
                state['relevant_tables'] = []
                return state

            # Step 2: Semantic table selection
            logger.info("Step 2: Semantic table selection...")
            relevant_tables = self.identify_relevant_tables(
                table_metadata,
                state['user_question'],
                state.get('entities', {})
            )

            state['relevant_tables'] = relevant_tables

            # Step 3: Get enhanced schemas
            logger.info("Step 3: Getting enhanced schemas...")
            table_schemas = []
            for table in relevant_tables:
                schema = self.get_table_schema_enhanced(engine, table, connection_string)
                if schema:
                    table_schemas.append(schema)

            # Step 4: Get sample data
            logger.info("Step 4: Getting sample data...")
            sample_data = {}
            for table in relevant_tables:
                samples = self.get_sample_data(engine, table, self.sample_rows_per_table)
                if samples:
                    sample_data[table] = samples

            state['sample_data'] = sample_data

            # Step 5: Format with token optimization
            logger.info("Step 5: Formatting schema (token-optimized)...")
            schema_context = self.format_schema_for_llm(
                table_schemas,
                sample_data,
                self.max_tokens
            )
            state['schema_context'] = schema_context

            engine.dispose()

            logger.info("=" * 60)
            logger.info("SCHEMA RETRIEVAL NODE: Complete")
            logger.info(f"  Tables found: {len(table_metadata)}")
            logger.info(f"  Relevant tables: {len(relevant_tables)}")
            logger.info(f"  Schema size: {len(schema_context)} chars")
            logger.info("=" * 60)

            return state

        except Exception as e:
            logger.error(f"Error: {str(e)}", exc_info=True)
            state['schema_context'] = None
            state['relevant_tables'] = []
            state['error_message'] = f"Schema error: {str(e)}"
            return state


def create_schema_retrieval_node(
    max_tables: int = 10,
    sample_rows: int = 3,
    max_tokens: int = 4000,
    cache_ttl: int = 3600
) -> SchemaRetrievalNode:
    """Factory function."""
    return SchemaRetrievalNode(
        max_tables=max_tables,
        sample_rows=sample_rows,
        max_tokens=max_tokens,
        cache_ttl=cache_ttl
    )


if __name__ == "__main__":
    """Test enhanced schema retrieval."""
    print("\n" + "=" * 60)
    print("PRODUCTION-READY SCHEMA RETRIEVAL - Demo")
    print("=" * 60)
    print("\nKey Features:")
    print("✓ Intelligent caching (1 hour TTL)")
    print("✓ Semantic table selection with embeddings")
    print("✓ Column descriptions support")
    print("✓ Token optimization (~4000 token limit)")
    print("✓ Enhanced metadata (constraints, indexes)")
    print("\nInstall for full features:")
    print("  pip install sentence-transformers")
    print("=" * 60)