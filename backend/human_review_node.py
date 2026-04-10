"""
human_review_node.py - Human-in-the-Loop with LangGraph Interrupt

WHAT THIS NODE DOES:
====================
This node implements TRUE human-in-the-loop using LangGraph's interrupt mechanism.
The workflow PAUSES automatically, waits for human input, then resumes.

FLOW:
1. Prepare SQL review package
2. LangGraph INTERRUPT (workflow pauses here)
3. Human reviews
4. Human submits decision
5. Workflow resumes with decision
6. Process decision and route next

KEY DIFFERENCE FROM PREVIOUS VERSION:
- Uses LangGraph's built-in interrupt mechanism
- Workflow truly pauses and can be resumed later
- State is persisted between pause/resume
- Can integrate with any UI/API for human input
"""

from typing import Dict, Any, Optional, Literal
from backend.state import AgentState
import logging
from datetime import datetime

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ==========================================
# PREPARE HUMAN REVIEW NODE
# ==========================================

class PrepareHumanReviewNode:
    """
    Prepares SQL for human review and formats review package.
    This node runs BEFORE the interrupt.
    """

    def __init__(
            self,
            require_approval_for_write_ops: bool = True
    ):
        """
        Initialize review preparation node.

        Args:
            auto_approve_threshold: Auto-approve if confidence >= this (0.0-1.0)
            require_approval_for_write_ops: Always require approval for writes
        """

        self.require_approval_for_write_ops = require_approval_for_write_ops

    def _format_sql(self, sql: str) -> str:
        """Format SQL for readability."""
        if not sql:
            return ""

        try:
            import sqlparse
            return sqlparse.format(
                sql,
                reindent=True,
                keyword_case='upper',
                indent_width=2
            )
        except ImportError:
            # Basic formatting fallback
            keywords = ['SELECT', 'FROM', 'WHERE', 'JOIN', 'GROUP BY', 'ORDER BY', 'LIMIT']
            formatted = sql.upper()
            for keyword in keywords:
                formatted = formatted.replace(keyword, f'\n{keyword}')
            return formatted.strip()

    def _is_write_operation(self, sql: str) -> bool:
        """Check if SQL modifies data."""
        sql_upper = sql.upper().strip()
        write_keywords = ['INSERT', 'UPDATE', 'DELETE', 'DROP', 'TRUNCATE', 'ALTER', 'CREATE']
        return any(sql_upper.startswith(kw) for kw in write_keywords)


    def _create_review_summary(self, state: AgentState) -> str:
        """Create formatted review summary for display."""
        sql = state.get('generated_sql', '')
        explanation = state.get('sql_explanation', '')
        confidence = state.get('llm_confidence', 0.0)
        errors = state.get('validation_errors', [])
        warnings = state.get('validation_warnings', [])

        formatted_sql = self._format_sql(sql)
        is_write = self._is_write_operation(sql)

        # Build summary
        summary = []
        summary.append("=" * 80)
        summary.append(" SQL REVIEW REQUIRED")
        summary.append("=" * 80)
        summary.append("")
        summary.append(" GENERATED SQL:")
        summary.append("-" * 80)
        summary.append(formatted_sql)
        summary.append("-" * 80)
        summary.append("")
        summary.append(f" EXPLANATION: {explanation}")

        # Confidence indicator
        if confidence >= 0.8:
            conf_emoji = "🟢"
        elif confidence >= 0.6:
            conf_emoji = "🟡"
        else:
            conf_emoji = "🔴"
        summary.append(f"{conf_emoji} CONFIDENCE: {confidence:.2%}")

        if is_write:
            summary.append("")
            summary.append("  WARNING: This is a WRITE operation (modifies data)")

        if errors:
            summary.append("")
            summary.append(f" VALIDATION ERRORS ({len(errors)}):")
            for i, error in enumerate(errors, 1):
                summary.append(f"   {i}. {error}")

        if warnings:
            summary.append("")
            summary.append(f"  VALIDATION WARNINGS ({len(warnings)}):")
            for i, warning in enumerate(warnings, 1):
                summary.append(f"   {i}. {warning}")

        if not errors and not warnings:
            summary.append("")
            summary.append(" VALIDATION: All checks passed")

        summary.append("")
        summary.append("=" * 80)
        summary.append("")
        summary.append(" DECISION OPTIONS:")
        summary.append("   1.  APPROVE - Execute this SQL")
        summary.append("   2.  EDIT - Modify SQL manually")
        summary.append("   3.  REGENERATE - Ask AI to generate again")
        summary.append("   4.  REJECT - Stop workflow")
        summary.append("=" * 80)

        return "\n".join(summary)

    def __call__(self, state: AgentState) -> AgentState:
        """
        Prepare SQL for human review.

        This node:
        1. Formats SQL nicely
        2. Creates review package
        3. Checks auto-approval eligibility
        4. Sets status to 'awaiting_human_approval'

        The workflow will INTERRUPT after this node.
        """
        logger.info("=" * 60)
        logger.info("PREPARE REVIEW NODE: Formatting SQL for review")
        logger.info("=" * 60)

        try:
            state['current_node'] = 'prepare_review'

            # Get data from state
            sql = state.get('generated_sql')
            if not sql:
                logger.error("No SQL to review")
                state['error_message'] = "No SQL generated"
                state['status'] = 'failed'
                return state

            confidence = state.get('llm_confidence', 0.0)
            validation_errors = state.get('validation_errors', [])
            is_write_op = self._is_write_operation(sql)


            # Create review package
            review_summary = self._create_review_summary(state)

            # Store in state
            state['review_summary'] = review_summary
            state['is_write_operation'] = is_write_op

            # Auto-approve if eligible

            # Set status to trigger interrupt
            logger.info("  Manual review required - workflow will pause")
            state['status'] = 'awaiting_human_approval'
            state['human_approval_status'] = 'pending'

            # Print review summary for CLI users
            print("\n" + review_summary)
            print("\n  Workflow paused - waiting for human decision...")
            print("   Use update_state() to resume with decision\n")

            logger.info("=" * 60)
            logger.info("PREPARE REVIEW NODE: Complete")
            logger.info(f"  Status: {state['status']}")
            logger.info("=" * 60)

            return state

        except Exception as e:
            logger.error(f"Prepare review error: {str(e)}", exc_info=True)
            state['error_message'] = f"Review preparation error: {str(e)}"
            state['status'] = 'failed'
            return state


# ==========================================
# PROCESS HUMAN DECISION NODE
# ==========================================

class ProcessHumanDecisionNode:
    """
    Processes human decision after interrupt.
    This node runs AFTER the workflow resumes.
    """

    def __call__(self, state: AgentState) -> AgentState:
        """
        Process human's decision.

        Expects state to contain:
        - human_approval_status: 'approved' | 'edited' | 'regenerate' | 'rejected'
        - human_feedback: Optional comment
        - edited_sql: New SQL if status is 'edited'

        Updates state based on decision.
        """
        logger.info("=" * 60)
        logger.info("PROCESS DECISION NODE: Processing human decision")
        logger.info("=" * 60)

        try:
            state['current_node'] = 'process_decision'

            decision = state.get('human_approval_status', 'pending')
            feedback = state.get('human_feedback', '')

            logger.info(f"Decision: {decision}")
            logger.info(f"Feedback: {feedback}")

            if decision == 'approved':
                logger.info(" SQL approved - continuing to execution")
                state['status'] = 'approved'

            elif decision == 'edited':
                logger.info("  SQL edited by human")
                edited_sql = state.get('edited_sql')
                if not edited_sql:
                    logger.error("No edited SQL provided")
                    state['error_message'] = "Edit decision but no SQL provided"
                    state['status'] = 'failed'
                    return state

                # Replace generated SQL with edited version
                state['generated_sql'] = edited_sql
                state['status'] = 'approved'
                logger.info(f"Using edited SQL: {edited_sql[:100]}...")

            elif decision == 'regenerate':
                logger.info(" Regeneration requested")
                state['status'] = 'regenerating'
                state['regeneration_feedback'] = feedback
                # Increment retry counter
                state['retry_count'] = state.get('retry_count', 0) + 1

                # Check max retries
                if state['retry_count'] >= state.get('max_retries', 3):
                    logger.error("Max regeneration attempts reached")
                    state['error_message'] = "Max regeneration attempts exceeded"
                    state['status'] = 'failed'
                    return state

            elif decision == 'rejected':
                logger.info(" SQL rejected by human")
                state['status'] = 'rejected'
                state['error_message'] = f"Rejected by human: {feedback}"

            else:
                logger.error(f"Invalid decision: {decision}")
                state['error_message'] = f"Invalid decision: {decision}"
                state['status'] = 'failed'

            logger.info("=" * 60)
            logger.info("PROCESS DECISION NODE: Complete")
            logger.info(f"  Final Status: {state['status']}")
            logger.info("=" * 60)

            return state

        except Exception as e:
            logger.error(f"Process decision error: {str(e)}", exc_info=True)
            state['error_message'] = f"Decision processing error: {str(e)}"
            state['status'] = 'failed'
            return state


# ==========================================
# FACTORY FUNCTIONS
# ==========================================

def create_prepare_review_node(
        auto_approve_threshold: float = 0.95,
        require_approval_for_write_ops: bool = True
) -> PrepareHumanReviewNode:
    """
    Create prepare review node.

    Args:
        auto_approve_threshold: Auto-approve if confidence >= this
        require_approval_for_write_ops: Require approval for writes

    Returns:
        PrepareHumanReviewNode instance
    """
    return PrepareHumanReviewNode(
        require_approval_for_write_ops=require_approval_for_write_ops
    )


def create_process_decision_node() -> ProcessHumanDecisionNode:
    """
    Create process decision node.

    Returns:
        ProcessHumanDecisionNode instance
    """
    return ProcessHumanDecisionNode()


# ==========================================
# Helper Functions for Testing
# ==========================================

def create_initial_state(user_query: str) -> AgentState:
    """
    Create initial state for testing.

    Args:
        user_query: The user's query string

    Returns:
        Initial AgentState dictionary
    """
    return {
        'user_query': user_query,
        'status': 'initial',
        'current_node': None,
        'generated_sql': None,
        'sql_explanation': None,
        'llm_confidence': 0.0,
        'validation_errors': [],
        'validation_warnings': [],
        'human_approval_status': None,
        'human_feedback': None,
        'edited_sql': None,
        'retry_count': 0,
        'max_retries': 3,
        'error_message': None,
        'review_summary': None,
        'can_auto_approve': False,
        'is_write_operation': False,
        'regeneration_feedback': None
    }


# ==========================================
# Testing
# ==========================================

"""
Simple Testing for Human Review Nodes
Tests interrupt behavior and human approval flow
"""


if __name__ == "__main__":
    print("\n" + "=" * 80)
    print("SIMPLE HUMAN REVIEW NODE TESTS")
    print("=" * 80 + "\n")

    # Create nodes
    prepare_node = create_prepare_review_node(auto_approve_threshold=0.95)
    process_node = create_process_decision_node()

    # ==========================================
    # TEST 1: High Confidence (Auto-Approve)
    # ==========================================
    print("TEST 1: High Confidence - Should Auto-Approve")
    print("-" * 80)

    state = create_initial_state("Show me customers")
    state['generated_sql'] = "SELECT * FROM customers LIMIT 10;"
    state['sql_explanation'] = "Simple select query"
    state['llm_confidence'] = 0.96  # Above threshold
    state['validation_errors'] = []

    state = prepare_node(state)

    print(f"✓ Status: {state['status']}")
    print(f"✓ Human Approval: {state['human_approval_status']}")
    print(f"✓ Expected: 'approved' (no interrupt)")
    assert state['status'] == 'approved', "Should be auto-approved"
    assert state['human_approval_status'] == 'approved', "Should be approved"
    print(" PASS: Auto-approved without interrupt\n")

    # ==========================================
    # TEST 2: Low Confidence (Interrupt Occurs)
    # ==========================================
    print("TEST 2: Low Confidence - Should Trigger Interrupt")
    print("-" * 80)

    state = create_initial_state("Complex query")
    state['generated_sql'] = "SELECT * FROM orders WHERE year=2024;"
    state['sql_explanation'] = "Get orders from 2024"
    state['llm_confidence'] = 0.75  # Below threshold
    state['validation_errors'] = []

    state = prepare_node(state)

    print(f"✓ Status: {state['status']}")
    print(f"✓ Human Approval: {state['human_approval_status']}")
    print(f"✓ Expected: 'awaiting_human_approval' (interrupt occurs)")
    assert state['status'] == 'awaiting_human_approval', "Should await approval"
    assert state['human_approval_status'] == 'pending', "Should be pending"
    print(" PASS: Interrupt triggered correctly\n")

    # ==========================================
    # TEST 3: After Interrupt - Human Approves
    # ==========================================
    print("TEST 3: Human Approves After Interrupt")
    print("-" * 80)

    # Continue from TEST 2 state (interrupt occurred)
    # Simulate human approval
    state['human_approval_status'] = 'approved'
    state['human_feedback'] = 'Looks good!'

    state = process_node(state)

    print(f"✓ Status: {state['status']}")
    print(f"✓ Expected: 'approved'")
    assert state['status'] == 'approved', "Should be approved after human decision"
    print(" PASS: Human approval processed correctly\n")

    # ==========================================
    # TEST 4: After Interrupt - Human Edits SQL
    # ==========================================
    print("TEST 4: Human Edits SQL After Interrupt")
    print("-" * 80)

    state = create_initial_state("Get data")
    state['generated_sql'] = "SELECT * FROM data;"
    state['llm_confidence'] = 0.70
    state['validation_errors'] = []

    # Prepare (triggers interrupt)
    state = prepare_node(state)
    assert state['status'] == 'awaiting_human_approval', "Should trigger interrupt"

    # Human edits
    state['human_approval_status'] = 'edited'
    state['edited_sql'] = "SELECT * FROM data WHERE active=1 LIMIT 100;"
    state['human_feedback'] = 'Added filter'

    state = process_node(state)

    print(f"✓ Status: {state['status']}")
    print(f"✓ SQL Updated: {state['generated_sql'][:50]}...")
    print(f"✓ Expected: 'approved' with updated SQL")
    assert state['status'] == 'approved', "Should be approved"
    assert 'active=1' in state['generated_sql'], "SQL should be updated"
    print(" PASS: Human edit processed correctly\n")

    # ==========================================
    # TEST 5: After Interrupt - Human Requests Regeneration
    # ==========================================
    print("TEST 5: Human Requests Regeneration After Interrupt")
    print("-" * 80)

    state = create_initial_state("Complex query")
    state['generated_sql'] = "SELECT * FROM table;"
    state['llm_confidence'] = 0.65
    state['validation_errors'] = []

    # Prepare (triggers interrupt)
    state = prepare_node(state)

    # Human requests regeneration
    state['human_approval_status'] = 'regenerate'
    state['human_feedback'] = 'Please add GROUP BY'

    state = process_node(state)

    print(f"✓ Status: {state['status']}")
    print(f"✓ Retry Count: {state['retry_count']}")
    print(f"✓ Expected: 'regenerating' with retry count = 1")
    assert state['status'] == 'regenerating', "Should request regeneration"
    assert state['retry_count'] == 1, "Retry count should increment"
    print(" PASS: Regeneration request processed correctly\n")

    # ==========================================
    # TEST 6: After Interrupt - Human Rejects
    # ==========================================
    print("TEST 6: Human Rejects After Interrupt")
    print("-" * 80)

    state = create_initial_state("Dangerous query")
    state['generated_sql'] = "DELETE FROM customers;"
    state['llm_confidence'] = 0.80
    state['validation_errors'] = []

    # Prepare (triggers interrupt)
    state = prepare_node(state)

    # Human rejects
    state['human_approval_status'] = 'rejected'
    state['human_feedback'] = 'Too dangerous!'

    state = process_node(state)

    print(f"✓ Status: {state['status']}")
    print(f"✓ Error: {state.get('error_message', '')[:50]}...")
    print(f"✓ Expected: 'rejected'")
    assert state['status'] == 'rejected', "Should be rejected"
    assert 'Rejected by human' in state['error_message'], "Should have error message"
    print(" PASS: Human rejection processed correctly\n")

    # ==========================================
    # SUMMARY
    # ==========================================
    print("=" * 80)
    print(" ALL TESTS PASSED!")
    print("=" * 80)
    print("\nKey Findings:")
    print("  ✓ Interrupt triggers when confidence < 0.95")
    print("  ✓ Auto-approve works when confidence >= 0.95")
    print("  ✓ Human approval flow works correctly")
    print("  ✓ Human edit flow works correctly")
    print("  ✓ Regeneration request works correctly")
    print("  ✓ Human rejection works correctly")
    print("=" * 80 + "\n")