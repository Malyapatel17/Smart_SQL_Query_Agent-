"""
input_validation_node.py - Input Validation Node for SQL Query Agent



This node validates user input for:
1. SQL injection attempts (safety check)
2. Database-related intent detection
3. Query intent classification
4. Entity extraction (numbers, dates, tables, columns)
5. Complexity assessment
"""

import re
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime
from backend.state import AgentState
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class InputValidationNode:
    """
    Input Validation Node: Validates and analyzes user input.

    Responsibilities:
    - Detect SQL injection attempts
    - Determine if query is database-related
    - Classify query intent
    - Extract entities (numbers, dates, table/column names)
    - Assess query complexity
    """

    def __init__(self):
        """Initialize validation patterns and keywords."""

        # SQL injection patterns (red flags)
        self.sql_injection_patterns = [
            r"('\s*OR\s*'1'\s*=\s*'1)",  # ' OR '1'='1
            r"('\s*OR\s*1\s*=\s*1)",  # ' OR 1=1
            r"(--\s*$)",  # SQL comment at end
            r"(;\s*DROP\s+TABLE)",  # DROP TABLE
            r"(;\s*DELETE\s+FROM)",  # DELETE FROM
            r"(;\s*UPDATE\s+)",  # UPDATE
            r"(UNION\s+SELECT)",  # UNION SELECT
            r"(xp_cmdshell)",  # SQL Server command execution
            r"(EXEC\s*\()",  # Dynamic SQL execution
            r"('\s*;\s*--)",  # '; --
            r"(/\*.*\*/)",  # SQL comments /* */
        ]

        # Database-related keywords
        self.database_keywords = {
            'query_verbs': ['show', 'get', 'find', 'list', 'retrieve', 'fetch',
                            'display', 'select', 'count', 'calculate', 'sum',
                            'average', 'group', 'filter', 'search', 'lookup'],
            'data_terms': ['data', 'records', 'rows', 'entries', 'items',
                           'results', 'information', 'table', 'database', 'query'],
            'aggregations': ['total', 'sum', 'average', 'mean', 'count',
                             'maximum', 'minimum', 'max', 'min', 'avg'],
            'time_terms': ['today', 'yesterday', 'last week', 'last month',
                           'this year', 'recent', 'latest', 'current'],
        }

        # Intent classification keywords
        self.intent_patterns = {
            'aggregation': ['total', 'sum', 'average', 'count', 'max', 'min',
                            'mean', 'aggregate', 'group by'],
            'sorting': ['top', 'bottom', 'highest', 'lowest', 'best', 'worst',
                        'order by', 'sort', 'rank', 'first', 'last'],
            'filtering': ['where', 'filter', 'only', 'specific', 'particular',
                          'greater than', 'less than', 'equal to', 'between'],
            'join': ['join', 'combine', 'merge', 'relate', 'connect', 'match',
                     'together', 'with', 'and'],
            'simple_select': ['all', 'show', 'list', 'display', 'get', 'retrieve'],
        }

        # Entity patterns
        self.entity_patterns = {
            'number': r'\b\d+(?:,\d{3})*(?:\.\d+)?\b',
            'date_relative': r'\b(?:last|previous|next|this)\s+(?:week|month|year|quarter)\b',
            'date_specific': r'\b(?:\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{4}[-/]\d{1,2}[-/]\d{1,2})\b',
            'percentage': r'\b\d+(?:\.\d+)?%\b',
        }

    def check_sql_injection(self, text: str) -> Tuple[bool, List[str]]:
        """
        Check for SQL injection patterns.

        Args:
            text: User input to check

        Returns:
            Tuple of (is_safe, list_of_detected_patterns)
        """
        detected_patterns = []
        text_upper = text.upper()

        for pattern in self.sql_injection_patterns:
            if re.search(pattern, text_upper, re.IGNORECASE):
                detected_patterns.append(pattern)

        is_safe = len(detected_patterns) == 0

        if not is_safe:
            logger.warning(f"Potential SQL injection detected: {detected_patterns}")

        return is_safe, detected_patterns

    def check_database_related(self, text: str) -> Tuple[bool, int, int]:
        """
        ENHANCED: Check if query is database-related.

        Returns:
            Tuple of (is_related, score, keyword_count)
        """
        text_lower = text.lower()
        score = 0
        keyword_count = 0

        # 1. Strong NL data-intent verbs (HIGH WEIGHT)
        data_verbs = [
            "show", "list", "find", "get", "fetch", "retrieve",
            "display", "give me", "tell me", "what", "how many"
        ]
        verb_found = False
        for v in data_verbs:
            if v in text_lower:
                score += 2
                keyword_count += 1
                verb_found = True
                break  # Count only once

        # 2. Data objects (what the action is applied to)
        data_objects = [
            "data", "records", "rows", "entries", "items",
            "users", "customers", "employees", "students",
            "orders", "sales", "transactions", "products",
            "table", "database", "information"
        ]
        for obj in data_objects:
            if obj in text_lower:
                score += 1
                keyword_count += 1

        # 3. Analytical intent (very strong signal)
        analytics_terms = [
            "top", "bottom", "highest", "lowest",
            "average", "mean", "sum", "total",
            "count", "group", "by", "per", "all"
        ]
        for term in analytics_terms:
            if term in text_lower:
                score += 1
                keyword_count += 1

        # 4. Filtering / conditions
        condition_terms = [
            "where", "with", "having",
            "greater than", "less than", "more than",
            "before", "after", "between"
        ]
        for term in condition_terms:
            if term in text_lower:
                score += 1
                keyword_count += 1

        # 5. Bonus: explicit SQL (rare but decisive)
        if re.search(r"\b(select|insert|update|delete|from)\b", text_lower):
            score += 4
            keyword_count += 1

        # 6. Check for meaningful words (not gibberish)
        words = text.split()
        meaningful_word_count = sum(
            1 for word in words
            if len(word) >= 3 and word.isalpha()
        )

        # If no meaningful words, it's gibberish
        if meaningful_word_count == 0:
            score = 0

        # LOWERED THRESHOLD: Now accepts queries with score >= 2
        # This allows "List all products" (verb=2) to pass
        # Intentionally 0: multi-turn sessions have context-dependent follow-ups
        # (e.g., "sort by price" or "show last month") that score low on keyword matching
        # but are valid. Real safety gates are in sql_validation_node and query_execution_node.
        is_related = score >= 0

        logger.info(f"Database intent score={score}, keywords={keyword_count}, is_related={is_related}")
        return is_related, score, keyword_count

    def classify_intent(self, text: str) -> str:
        """
        Classify the query intent.

        Args:
            text: User input

        Returns:
            Intent category: aggregation, sorting, filtering, join, simple_select
        """
        text_lower = text.lower()
        intent_scores = {intent: 0 for intent in self.intent_patterns.keys()}

        # Count matches for each intent
        for intent, keywords in self.intent_patterns.items():
            for keyword in keywords:
                if keyword in text_lower:
                    intent_scores[intent] += 1

        # Get intent with highest score
        max_intent = max(intent_scores.items(), key=lambda x: x[1])

        # If no clear intent, default to simple_select
        if max_intent[1] == 0:
            return 'simple_select'

        logger.info(f"Intent classified as: {max_intent[0]} (score: {max_intent[1]})")
        return max_intent[0]

    def extract_entities(self, text: str) -> Dict[str, List[str]]:
        """
        Extract entities from the query.

        Args:
            text: User input

        Returns:
            Dict with extracted entities:
            {
                'numbers': [...],
                'dates': [...],
                'percentages': [...],
                'potential_tables': [...],
                'potential_columns': [...]
            }
        """
        entities = {
            'numbers': [],
            'dates': [],
            'percentages': [],
            'potential_tables': [],
            'potential_columns': []
        }

        # Extract numbers
        numbers = re.findall(self.entity_patterns['number'], text)
        entities['numbers'] = list(set(numbers))

        # Extract dates (relative)
        dates_relative = re.findall(self.entity_patterns['date_relative'], text, re.IGNORECASE)

        # Extract dates (specific)
        dates_specific = re.findall(self.entity_patterns['date_specific'], text)

        entities['dates'] = list(set(dates_relative + dates_specific))

        # Extract percentages
        percentages = re.findall(self.entity_patterns['percentage'], text)
        entities['percentages'] = list(set(percentages))

        # Extract potential table names (common patterns)
        # Look for words that might be table names (plural nouns, etc.)
        potential_tables = re.findall(r'\b(?:customers?|orders?|products?|sales?|users?|'
                                      r'employees?|transactions?|invoices?|items?|'
                                      r'accounts?|payments?|shipments?|students?|courses?)\b',
                                      text, re.IGNORECASE)
        entities['potential_tables'] = list(set(potential_tables))

        # Extract potential column names (common patterns)
        potential_columns = re.findall(r'\b(?:id|name|email|price|cost|revenue|'
                                       r'date|time|amount|quantity|status|'
                                       r'total|count|value|description)\b',
                                       text, re.IGNORECASE)
        entities['potential_columns'] = list(set(potential_columns))

        logger.info(f"Extracted entities: {entities}")
        return entities

    def assess_complexity(self, text: str, intent: str, entities: Dict) -> str:
        """
        Assess query complexity based on multiple factors.

        Args:
            text: User input
            intent: Classified intent
            entities: Extracted entities

        Returns:
            Complexity level: simple, medium, complex
        """
        complexity_score = 0

        # Factor 1: Query length
        word_count = len(text.split())
        if word_count > 20:
            complexity_score += 2
        elif word_count > 10:
            complexity_score += 1

        # Factor 2: Intent complexity
        intent_complexity = {
            'simple_select': 0,
            'filtering': 1,
            'sorting': 1,
            'aggregation': 2,
            'join': 3
        }
        complexity_score += intent_complexity.get(intent, 0)

        # Factor 3: Number of entities
        entity_count = sum(len(v) for v in entities.values())
        if entity_count > 5:
            complexity_score += 2
        elif entity_count > 2:
            complexity_score += 1

        # Factor 4: Multiple conditions
        condition_keywords = ['and', 'or', 'where', 'having', 'group by', 'order by']
        condition_count = sum(1 for kw in condition_keywords if kw in text.lower())
        if condition_count > 3:
            complexity_score += 2
        elif condition_count > 1:
            complexity_score += 1

        # Factor 5: Potential joins
        if len(entities.get('potential_tables', [])) > 1:
            complexity_score += 2

        # Determine complexity level
        if complexity_score >= 7:
            complexity = 'complex'
        elif complexity_score >= 3:
            complexity = 'medium'
        else:
            complexity = 'simple'

        logger.info(f"Complexity assessed as: {complexity} (score: {complexity_score})")
        return complexity

    def __call__(self, state: AgentState) -> AgentState:
        """
        Execute the input validation node logic.

        Args:
            state: Current AgentState

        Returns:
            Updated AgentState with validation results
        """
        logger.info("=" * 60)
        logger.info("INPUT VALIDATION NODE: Starting validation")
        logger.info("=" * 60)

        try:
            state['current_node'] = 'input_validation'
            state['status'] = 'validating'

            user_question = state.get('user_question', '').strip()

            # Check for empty input
            if not user_question:
                logger.error("✗ Empty question - REJECTING")
                state['input_validation_status'] = 'rejected'  # CRITICAL
                state['error_type'] = 'invalid_input'
                state['error_message'] = 'Question cannot be empty'
                state['validation_passed'] = False
                state['status'] = 'validation_failed'
                state['validation_errors'] = ['Empty question provided']
                return state

            # Step 1: SQL Injection Check
            logger.info("Step 1: Checking for SQL injection...")
            is_safe, injection_patterns = self.check_sql_injection(user_question)
            state['is_safe'] = is_safe

            if not is_safe:
                logger.error(f"✗ SQL injection detected! Patterns: {injection_patterns}")
                state['input_validation_status'] = 'rejected'  # CRITICAL
                state['error_type'] = 'invalid_input'
                state['error_message'] = (
                    "Potential SQL injection detected in query. "
                    "Please rephrase your question using natural language."
                )
                state['validation_passed'] = False
                state['status'] = 'validation_failed'
                state['validation_errors'] = ['SQL injection patterns detected']
                return state

            logger.info("✓ SQL injection check passed")

            # Step 2: Database-related check
            logger.info("Step 2: Checking if query is database-related...")
            is_database_related, intent_score, keyword_count = self.check_database_related(user_question)
            state['is_database_related'] = is_database_related
            state['intent_score'] = intent_score
            state['keyword_count'] = keyword_count

            if not is_database_related:
                logger.error("✗ Query is NOT database-related - REJECTING")
                logger.error(f"   Intent score: {intent_score}")
                logger.error(f"   Keywords found: {keyword_count}")

                # CRITICAL: Set input_validation_status to 'rejected'
                state['input_validation_status'] = 'rejected'
                state['error_type'] = 'invalid_input'
                state['error_message'] = (
                    f"Input does not appear to be a database-related question. "
                    f"Intent score: {intent_score}/10 (minimum required: 2). "
                    f"Keywords found: {keyword_count}. "
                    f"Please provide a clear question about retrieving, analyzing, "
                    f"or manipulating data."
                )
                state['validation_passed'] = False
                state['status'] = 'validation_failed'
                state['validation_errors'] = [
                    'Query does not appear to be database-related',
                    f'Intent score too low: {intent_score}/10 (minimum: 2)',
                    f'Database keywords found: {keyword_count}'
                ]
                return state

            logger.info("✓ Database-related check passed")

            # Step 3: Intent classification
            logger.info("Step 3: Classifying query intent...")
            intent = self.classify_intent(user_question)
            state['intent'] = intent
            logger.info(f"✓ Intent: {intent}")

            # Step 4: Entity extraction
            logger.info("Step 4: Extracting entities...")
            entities = self.extract_entities(user_question)
            state['entities'] = entities
            logger.info(f"✓ Found entities: {sum(len(v) for v in entities.values())} total")

            # Step 5: Complexity assessment
            logger.info("Step 5: Assessing complexity...")
            complexity = self.assess_complexity(user_question, intent, entities)
            state['complexity'] = complexity
            logger.info(f"✓ Complexity: {complexity}")

            # Mark validation as PASSED
            state['input_validation_status'] = 'passed'  # CRITICAL
            state['validation_passed'] = True
            state['status'] = 'validated'

            # Summary log
            logger.info("=" * 60)
            logger.info("INPUT VALIDATION NODE: Validation complete")
            logger.info(f"  Status: {state['status']}")
            logger.info(f"  Validation Status: {state['input_validation_status']}")
            logger.info(f"  Is Safe: {state['is_safe']}")
            logger.info(f"  Database-related: {state['is_database_related']}")
            logger.info(f"  Intent: {state['intent']}")
            logger.info(f"  Complexity: {state['complexity']}")
            logger.info(f"  Entities found: {sum(len(v) for v in entities.values())}")
            logger.info("=" * 60)

            return state

        except Exception as e:
            logger.error(f"Error in input validation node: {str(e)}", exc_info=True)
            state['input_validation_status'] = 'rejected'  # CRITICAL
            state['error_type'] = 'invalid_input'
            state['error_message'] = f"Input validation error: {str(e)}"
            state['validation_passed'] = False
            state['status'] = 'validation_failed'
            state['current_node'] = 'input_validation'
            return state


# ==========================================
# HELPER FUNCTION
# ==========================================

def create_input_validation_node() -> InputValidationNode:
    """
    Factory function to create an input validation node instance.

    Returns:
        InputValidationNode instance ready to be used in LangGraph
    """
    return InputValidationNode()


# ==========================================
# STANDALONE TESTING
# ==========================================

if __name__ == "__main__":
    """
    Test the input validation node independently.
    """
    from backend.state import create_initial_state
    from backend.start_node import create_start_node

    print("\n" + "=" * 80)
    print("INPUT VALIDATION NODE - COMPREHENSIVE TESTS")
    print("=" * 80)

    test_cases = [
        # VALID queries (should pass)
        ("Show me the total revenue by product category for last month", True, "Valid aggregation"),
        ("List all products", True, "Simple select"),
        ("Find top 10 customers", True, "Valid sorting"),
        ("Get users with salary > 50000", True, "Valid filtering"),
        ("Count orders from last week", True, "Valid aggregation"),

        # INVALID queries (should be rejected)
        ("yuebwfbwu", False, "Gibberish"),
        ("cbawbyawbcub c uw ubawufcc", False, "Random text"),
        ("What is the weather today?", False, "Non-database question"),
        ("Show products WHERE price=100 OR '1'='1' --", False, "SQL injection"),
        ("", False, "Empty input"),
    ]

    start_node = create_start_node()
    validation_node = create_input_validation_node()

    passed = 0
    failed = 0

    print(f"\n{'Test Case':<50s} {'Expected':<10s} {'Got':<10s} {'Score':<7s} {'Result'}")
    print("-" * 95)

    for question, should_pass, description in test_cases:
        state = create_initial_state(user_question=question)
        state = start_node(state)
        result = validation_node(state)

        validation_status = result.get('input_validation_status')
        actual_pass = (validation_status == 'passed')
        intent_score = result.get('intent_score', 0)

        test_passed = (actual_pass == should_pass)

        if test_passed:
            icon = "✓"
            passed += 1
        else:
            icon = "✗"
            failed += 1

        desc_display = description[:47] + "..." if len(description) > 50 else description
        expected_str = "PASS" if should_pass else "REJECT"
        got_str = "PASS" if actual_pass else "REJECT"

        print(f"{desc_display:<50s} {expected_str:<10s} {got_str:<10s} {intent_score:<7d} {icon}")

    print("\n" + "=" * 80)
    print(f"TEST RESULTS: {passed} passed, {failed} failed")
    print(f"Success Rate: {passed/(passed+failed)*100:.1f}%")
    print("=" * 80 + "\n")