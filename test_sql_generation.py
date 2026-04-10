"""
test_sql_generation.py - Standalone Test for SQL Generation Node

Simple test script to test generic SQL generation without dependencies on other nodes.
Just input your question and get SQL!
"""
from dotenv import load_dotenv
import os
import sys
from typing import TypedDict, Optional, Dict, List, Any

load_dotenv()

# ==========================================
# MINIMAL STATE FOR TESTING
# ==========================================

class AgentState(TypedDict, total=False):
    """Minimal state required for SQL generation testing."""
    user_question: str
    intent: str
    complexity: str
    entities: Dict[str, List[str]]
    database_type: str
    database_connected: bool
    schema_context: Optional[str]
    current_node: str
    status: str
    query_type: str
    generated_sql: Optional[str]
    sql_explanation: Optional[str]
    llm_confidence: float
    schema_assumptions: Optional[str]
    detected_database_type: Optional[str]
    error_message: Optional[str]


def create_test_state(user_question: str) -> AgentState:
    """
    Create a minimal state for testing SQL generation.

    Args:
        user_question: The user's SQL question

    Returns:
        AgentState with minimal required fields
    """
    return {
        'user_question': user_question,
        'intent': 'unknown',
        'complexity': 'medium',
        'entities': {},
        'database_type': 'ansi',
        'database_connected': False,
        'schema_context': None  # No schema = generic SQL generation
    }


# ==========================================
# TEST FUNCTIONS
# ==========================================

def test_single_question(sql_node, question: str):
    """
    Test a single question and display results.

    Args:
        sql_node: SQLGenerationNode instance
        question: User question to test
    """
    print("\n" + "=" * 80)
    print(f" Question: {question}")
    print("=" * 80)

    # Create test state
    state = create_test_state(question)

    # Generate SQL
    print("\n Generating SQL...\n")
    result = sql_node.generate_generic_sql(state)

    # Display results
    sql = result.get('sql')
    explanation = result.get('explanation')
    confidence = result.get('confidence', 0.0)
    assumptions = result.get('assumptions')
    tables_used = result.get('tables_used', [])

    if sql:
        print(" SUCCESS!")
        print(f" Confidence: {confidence:.2f}")
        print(f" Tables: {', '.join(tables_used)}")

        print("\n Generated SQL:")
        print("-" * 80)
        print(sql)
        print("-" * 80)

        print("\n Explanation:")
        print("-" * 80)
        print(explanation)
        print("-" * 80)

        if assumptions:
            print("\n  Assumptions:")
            print("-" * 80)
            print(assumptions)
            print("-" * 80)
    else:
        print(" FAILED!")
        error = result.get('error', 'Unknown error')
        print(f" Error: {error}")

    print("\n" + "=" * 80)


def test_interactive_mode(sql_node):
    """
    Interactive mode - keep asking questions until user quits.

    Args:
        sql_node: SQLGenerationNode instance
    """
    print("\n" + "=" * 80)
    print(" INTERACTIVE MODE - Enter questions, type 'quit' to exit")
    print("=" * 80)

    while True:
        try:
            question = input("\n Enter your SQL question (or 'quit'): ").strip()

            if not question:
                print("  Please enter a question")
                continue

            if question.lower() in ['quit', 'exit', 'q']:
                print("\n Goodbye!")
                break

            test_single_question(sql_node, question)

        except KeyboardInterrupt:
            print("\n\n Goodbye!")
            break


def test_predefined_questions(sql_node):
    """
    Test a set of predefined questions.

    Args:
        sql_node: SQLGenerationNode instance
    """
    test_questions = [
        "Show me all customers from California",
        "Calculate total sales by product category for 2024",
        "Find the top 10 products by revenue",
        "Get all orders with status 'pending' in the last 30 days",
        "Count how many active users we have per country"
    ]

    print("\n" + "=" * 80)
    print(f" TESTING {len(test_questions)} PREDEFINED QUESTIONS")
    print("=" * 80)

    for i, question in enumerate(test_questions, 1):
        print(f"\n\n{'=' * 80}")
        print(f"TEST {i}/{len(test_questions)}")
        print(f"{'=' * 80}")
        test_single_question(sql_node, question)

        if i < len(test_questions):
            input("\n⏸  Press Enter to continue to next test...")


# ==========================================
# MAIN TEST SCRIPT
# ==========================================

def main():
    """Main test function."""
    print("\n" + "=" * 80)
    print(" SQL GENERATION NODE - STANDALONE TEST SCRIPT")
    print("=" * 80)

    # Check if we can import the SQL generation node
    try:
        from backend.sql_generation_node import create_sql_generation_node
    except ImportError:
        print("\n ERROR: Cannot import sql_generation_node.py")
        print("   Make sure sql_generation_node.py is in the same directory")
        sys.exit(1)

    # Check for API key
    api_key = os.getenv('GOOGLE_API_KEY')

    if not api_key:
        print("\n ERROR: No GOOGLE_API_KEY found!")
        print("\n HOW TO FIX:")
        print("  1. Get API key from: https://makersuite.google.com/app/apikey")
        print("  2. Set environment variable:")
        print("     ")
        print("     export GOOGLE_API_KEY='your-api-key-here'")
        print("     ")
        print("  3. Run this test script again:")
        print("     ")
        print("     python test_sql_generation.py")
        print("     ")
        sys.exit(1)

    # Show API key status
    masked_key = api_key[:15] + "..." + api_key[-4:] if len(api_key) > 20 else api_key[:10] + "..."
    print(f"\n API Key Detected: {masked_key}")

    # Create SQL generation node
    print("\n🔧 Initializing SQL Generator...")
    sql_node = create_sql_generation_node(
        llm_provider='google',
        model_name='gemini-2.5-flash',
        api_key=api_key,
        temperature=0.1
    )

    if not sql_node.llm:
        print(" Failed to initialize LLM - check API key")
        sys.exit(1)

    print(" SQL Generator Ready!")

    # Show test options
    print("\n" + "=" * 80)
    print(" TEST OPTIONS:")
    print("=" * 80)
    print("1. Interactive Mode (enter your own questions)")
    print("2. Test Predefined Questions (5 example questions)")
    print("3. Single Quick Test (one question)")
    print("=" * 80)

    choice = input("\n Select option (1-3): ").strip()

    if choice == '1':
        test_interactive_mode(sql_node)
    elif choice == '2':
        test_predefined_questions(sql_node)
    elif choice == '3':
        question = input("\n Enter your question: ").strip()
        if question:
            test_single_question(sql_node, question)
        else:
            print(" No question provided")
    else:
        print(f" Invalid choice: {choice}")
        sys.exit(1)

    print("\n" + "=" * 80)
    print(" Testing Complete!")
    print("=" * 80)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nTest interrupted by user")
    except Exception as e:
        print(f"\n\n Error: {str(e)}")
        import traceback

        traceback.print_exc()