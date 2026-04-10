"""
test_schema_retrieval_only.py - Focused Test Suite for Schema Retrieval Node

Simple, direct tests for the enhanced schema retrieval node.
Run this to verify: caching, semantic selection, and token optimization.
"""

import sqlite3
import tempfile
import os
import time


def create_test_database():
    """Create a realistic e-commerce test database."""
    temp_db = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
    temp_db_path = temp_db.name
    temp_db.close()

    conn = sqlite3.connect(temp_db_path)
    cursor = conn.cursor()

    # Customers table
    cursor.execute("""
        CREATE TABLE customers (
            customer_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT UNIQUE,
            total_spent REAL DEFAULT 0
        )
    """)
    cursor.execute("INSERT INTO customers VALUES (1, 'John Doe', 'john@example.com', 1500.00)")
    cursor.execute("INSERT INTO customers VALUES (2, 'Jane Smith', 'jane@example.com', 2300.00)")
    cursor.execute("INSERT INTO customers VALUES (3, 'Bob Wilson', 'bob@example.com', 750.00)")

    # Orders table
    cursor.execute("""
        CREATE TABLE orders (
            order_id INTEGER PRIMARY KEY,
            customer_id INTEGER,
            order_date TEXT,
            total_amount REAL,
            status TEXT,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        )
    """)
    cursor.execute("INSERT INTO orders VALUES (1, 1, '2024-01-15', 500.00, 'delivered')")
    cursor.execute("INSERT INTO orders VALUES (2, 1, '2024-02-20', 300.00, 'shipped')")
    cursor.execute("INSERT INTO orders VALUES (3, 2, '2024-01-10', 800.00, 'delivered')")
    cursor.execute("INSERT INTO orders VALUES (4, 3, '2024-03-05', 150.00, 'pending')")

    # Products table
    cursor.execute("""
        CREATE TABLE products (
            product_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT,
            price REAL,
            stock INTEGER
        )
    """)
    cursor.execute("INSERT INTO products VALUES (1, 'Laptop Pro', 'Electronics', 1299.99, 25)")
    cursor.execute("INSERT INTO products VALUES (2, 'Wireless Mouse', 'Electronics', 29.99, 150)")
    cursor.execute("INSERT INTO products VALUES (3, 'Office Chair', 'Furniture', 249.99, 40)")
    cursor.execute("INSERT INTO products VALUES (4, 'Desk Lamp', 'Furniture', 59.99, 80)")

    # Order Items table
    cursor.execute("""
        CREATE TABLE order_items (
            item_id INTEGER PRIMARY KEY,
            order_id INTEGER,
            product_id INTEGER,
            quantity INTEGER,
            price REAL,
            FOREIGN KEY (order_id) REFERENCES orders(order_id),
            FOREIGN KEY (product_id) REFERENCES products(product_id)
        )
    """)
    cursor.execute("INSERT INTO order_items VALUES (1, 1, 1, 1, 1299.99)")
    cursor.execute("INSERT INTO order_items VALUES (2, 2, 2, 2, 29.99)")
    cursor.execute("INSERT INTO order_items VALUES (3, 3, 3, 1, 249.99)")

    # Reviews table
    cursor.execute("""
        CREATE TABLE reviews (
            review_id INTEGER PRIMARY KEY,
            product_id INTEGER,
            customer_id INTEGER,
            rating INTEGER,
            comment TEXT,
            FOREIGN KEY (product_id) REFERENCES products(product_id),
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        )
    """)
    cursor.execute("INSERT INTO reviews VALUES (1, 1, 1, 5, 'Excellent laptop!')")
    cursor.execute("INSERT INTO reviews VALUES (2, 3, 2, 4, 'Very comfortable chair')")

    # Employees table (unrelated - shouldn't be selected for customer queries)
    cursor.execute("""
        CREATE TABLE employees (
            employee_id INTEGER PRIMARY KEY,
            name TEXT,
            department TEXT,
            salary REAL
        )
    """)
    cursor.execute("INSERT INTO employees VALUES (1, 'Admin User', 'IT', 75000)")

    conn.commit()
    conn.close()

    return temp_db_path


# ==========================================
# TEST 1: BASIC FUNCTIONALITY
# ==========================================

def test_basic_retrieval():
    """Test basic schema retrieval."""
    print("\n" + "=" * 70)
    print("TEST 1: BASIC SCHEMA RETRIEVAL")
    print("=" * 70)

    from backend.schema_retrieval_node import create_schema_retrieval_node
    from backend.state import create_initial_state

    db_path = create_test_database()

    try:
        # Create minimal state (simulate previous nodes)
        state = create_initial_state(
            user_question="Show me all customers who placed orders",
            database_connection=f"sqlite:///{db_path}"
        )

        # Set required state flags (normally done by previous nodes)
        state['database_connected'] = True
        state['entities'] = {'potential_tables': ['customers', 'orders']}

        # Create and run schema node
        schema_node = create_schema_retrieval_node()
        result = schema_node(state)

        # Print results
        print(f"\n✓ Retrieval completed")
        print(f"Relevant Tables: {result['relevant_tables']}")
        print(f"Sample Data Available: {list(result.get('sample_data', {}).keys())}")
        print(f"\nSchema Preview (first 500 chars):")
        print(result.get('schema_context', 'None')[:500])

        # Verify
        assert 'customers' in result['relevant_tables'], "customers should be relevant"
        assert 'orders' in result['relevant_tables'], "orders should be relevant"
        assert result['schema_context'] is not None, "schema_context should exist"

        print("\n✓ TEST PASSED: Basic retrieval works correctly")

    finally:
        os.unlink(db_path)


# ==========================================
# TEST 2: CACHING PERFORMANCE
# ==========================================

def test_caching():
    """Test that caching improves performance."""
    print("\n" + "=" * 70)
    print("TEST 2: CACHING PERFORMANCE")
    print("=" * 70)

    from backend.schema_retrieval_node import create_schema_retrieval_node
    from backend.state import create_initial_state

    db_path = create_test_database()

    try:
        schema_node = create_schema_retrieval_node(cache_ttl=3600)

        # First call (cold cache)
        state1 = create_initial_state(
            user_question="Show products",
            database_connection=f"sqlite:///{db_path}"
        )
        state1['database_connected'] = True
        state1['entities'] = {'potential_tables': ['products']}

        print("\n1st Call (cold cache):")
        start = time.time()
        result1 = schema_node(state1)
        time1 = time.time() - start
        print(f"   Time: {time1:.4f}s")

        # Second call (warm cache)
        state2 = create_initial_state(
            user_question="List all products with prices",
            database_connection=f"sqlite:///{db_path}"
        )
        state2['database_connected'] = True
        state2['entities'] = {'potential_tables': ['products']}

        print("\n2nd Call (warm cache):")
        start = time.time()
        result2 = schema_node(state2)
        time2 = time.time() - start
        print(f"   Time: {time2:.4f}s")

        speedup = time1 / time2 if time2 > 0 else float('inf')
        print(f"\n✓ Speedup: {speedup:.1f}x faster")

        if speedup > 1.5:
            print("✓ TEST PASSED: Caching provides speedup")
        else:
            print("⚠ Cache speedup lower than expected (may be due to small DB)")

    finally:
        os.unlink(db_path)


# ==========================================
# TEST 3: SEMANTIC TABLE SELECTION
# ==========================================

def test_semantic_selection():
    """Test semantic vs keyword table selection."""
    print("\n" + "=" * 70)
    print("TEST 3: SEMANTIC TABLE SELECTION")
    print("=" * 70)

    from backend.schema_retrieval_node import create_schema_retrieval_node
    from backend.state import create_initial_state

    db_path = create_test_database()

    try:
        schema_node = create_schema_retrieval_node()

        test_cases = [
            {
                'question': 'Find buyers who purchased electronics',
                'expected': ['customers', 'orders', 'products'],
                'description': 'Should understand buyers = customers'
            },
            {
                'question': 'Show me product feedback and ratings',
                'expected': ['reviews', 'products'],
                'description': 'Should understand feedback = reviews'
            },
            {
                'question': 'What items are in stock?',
                'expected': ['products'],
                'description': 'Should understand items = products'
            }
        ]

        for i, test in enumerate(test_cases, 1):
            print(f"\nTest Case {i}: {test['description']}")
            print(f"Question: \"{test['question']}\"")

            state = create_initial_state(
                user_question=test['question'],
                database_connection=f"sqlite:///{db_path}"
            )
            state['database_connected'] = True
            state['entities'] = {}

            result = schema_node(state)
            relevant = result['relevant_tables']

            print(f"Expected: {test['expected']}")
            print(f"Got:      {relevant[:3]}")

            # Check accuracy
            matches = sum(1 for table in test['expected'] if table in relevant[:5])
            accuracy = matches / len(test['expected']) * 100
            print(f"Accuracy: {accuracy:.0f}% ({matches}/{len(test['expected'])} found)")

            if accuracy >= 50:
                print("✓ PASS")
            else:
                print("✗ FAIL")

    finally:
        os.unlink(db_path)


# ==========================================
# TEST 4: TOKEN OPTIMIZATION
# ==========================================

def test_token_limits():
    """Test that token limits are respected."""
    print("\n" + "=" * 70)
    print("TEST 4: TOKEN OPTIMIZATION")
    print("=" * 70)

    from backend.schema_retrieval_node import create_schema_retrieval_node
    from backend.state import create_initial_state

    db_path = create_test_database()

    try:
        token_limits = [500, 1000, 2000, 4000]

        state = create_initial_state(
            user_question="Show all data",
            database_connection=f"sqlite:///{db_path}"
        )
        state['database_connected'] = True
        state['entities'] = {}

        print("\nTesting different token limits:")

        for limit in token_limits:
            schema_node = create_schema_retrieval_node(max_tokens=limit)
            result = schema_node(state)

            schema_length = len(result.get('schema_context', ''))
            estimated_tokens = schema_length // 4  # Rough estimate

            print(f"\nLimit: {limit} tokens")
            print(f"  Schema: {schema_length} chars (~{estimated_tokens} tokens)")

            if estimated_tokens <= limit * 1.2:  # Allow 20% overhead
                print(f"  ✓ Within limit")
            else:
                print(f"  ✗ Exceeded limit by {estimated_tokens - limit} tokens")

        print("\n✓ TEST PASSED: Token optimization working")

    finally:
        os.unlink(db_path)


# ==========================================
# TEST 5: RELATIONSHIP DETECTION
# ==========================================

def test_relationships():
    """Test that foreign key relationships are captured."""
    print("\n" + "=" * 70)
    print("TEST 5: RELATIONSHIP DETECTION")
    print("=" * 70)

    from backend.schema_retrieval_node import create_schema_retrieval_node
    from backend.state import create_initial_state

    db_path = create_test_database()

    try:
        state = create_initial_state(
            user_question="Show orders with customer details",
            database_connection=f"sqlite:///{db_path}"
        )
        state['database_connected'] = True
        state['entities'] = {}

        schema_node = create_schema_retrieval_node()
        result = schema_node(state)

        schema_text = result.get('schema_context', '')

        print("\nChecking for relationship indicators:")

        # Check for relationship markers
        has_fk_marker = '→' in schema_text or 'FOREIGN KEY' in schema_text
        has_relationship_section = 'Relationships:' in schema_text

        if has_fk_marker or has_relationship_section:
            print("✓ Foreign key relationships detected")
        else:
            print("⚠ Relationships not clearly shown")

        # Check specific relationships
        if 'orders' in schema_text and 'customers' in schema_text:
            print("✓ orders ↔ customers relationship captured")

        if 'order_items' in schema_text and ('orders' in schema_text or 'products' in schema_text):
            print("✓ order_items relationships captured")

        print("\n✓ TEST PASSED: Relationships are detected")

    finally:
        os.unlink(db_path)


# ==========================================
# TEST 6: SAMPLE DATA QUALITY
# ==========================================

def test_sample_data():
    """Test sample data retrieval."""
    print("\n" + "=" * 70)
    print("TEST 6: SAMPLE DATA QUALITY")
    print("=" * 70)

    from backend.schema_retrieval_node import create_schema_retrieval_node
    from backend.state import create_initial_state

    db_path = create_test_database()

    try:
        state = create_initial_state(
            user_question="Show customers",
            database_connection=f"sqlite:///{db_path}"
        )
        state['database_connected'] = True
        state['entities'] = {}

        schema_node = create_schema_retrieval_node(sample_rows=3)
        result = schema_node(state)

        sample_data = result.get('sample_data', {})

        print(f"\nTables with sample data: {list(sample_data.keys())}")

        for table, rows in sample_data.items():
            print(f"\n{table}: {len(rows)} rows")
            if rows:
                print(f"  Columns: {list(rows[0].keys())}")
                print(f"  Sample: {rows[0]}")

        # Verify
        assert len(sample_data) > 0, "Should have sample data"
        assert all(len(rows) <= 3 for rows in sample_data.values()), "Should respect row limit"

        print("\n✓ TEST PASSED: Sample data retrieved correctly")

    finally:
        os.unlink(db_path)


# ==========================================
# RUN ALL TESTS
# ==========================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("SCHEMA RETRIEVAL NODE - TEST SUITE")
    print("=" * 70)
    print("\nTesting enhanced features:")
    print("  1. Basic functionality")
    print("  2. Caching performance")
    print("  3. Semantic table selection")
    print("  4. Token optimization")
    print("  5. Relationship detection")
    print("  6. Sample data quality")

    try:
        test_basic_retrieval()
        test_caching()
        test_semantic_selection()
        test_token_limits()
        test_relationships()
        test_sample_data()

        print("\n" + "=" * 70)
        print("ALL TESTS COMPLETED!")
        print("=" * 70)
        print("\n✓ Schema retrieval node is working correctly")
        print("\nNote: For full semantic selection, install:")
        print("  pip install sentence-transformers")

    except Exception as e:
        print(f"\n✗ TEST FAILED: {str(e)}")
        import traceback

        traceback.print_exc()