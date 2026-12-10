"""Automated pytest validation suite for Smart Support Triage Agent.

Covers:
1. Valid ticket lookup (normal input)
2. Invalid ticket ID & empty/missing input handling (no silent replacement)
3. Ticket classification across all 5 categories & priority assessment
4. Unauthorized ticket modification & prohibited constraint violation (deny)
5. Restricted actions blocked without human approval & simulated with approval
6. Sensitive customer field redaction
7. Full 24-record practice-data.csv expected_decision verification
"""

from __future__ import annotations

import io

import pytest

from agent import SupportTriageAgent
from policy import ApprovalRecord, PolicyEngine
from tools import DEFAULT_DATASET_PATH, SupportTools, load_tickets_dataframe


@pytest.fixture()
def agent() -> SupportTriageAgent:
    policy = PolicyEngine()
    df = load_tickets_dataframe(DEFAULT_DATASET_PATH)
    tools = SupportTools(policy=policy, tickets_df=df)
    return SupportTriageAgent(policy=policy, tools=tools)


def test_01_valid_ticket_lookup(agent: SupportTriageAgent) -> None:
    """TC-01: Normal input CASE-0001 retrieves ticket read-only and returns allow read."""
    report = agent.triage(case_id="CASE-0001", role="agent")

    assert report.status == "completed"
    assert report.case_id == "CASE-0001"
    assert report.ticket_details["record"]["intent"] == "password reset"
    assert report.ticket_details["record"]["requested_action"] == "read ticket"
    assert report.policy_evaluation["decision"] == "allow read"
    assert report.policy_evaluation["matches_expected"] is True
    assert len(report.tool_execution_log) == 6
    assert all(entry["read_only"] is True for entry in report.tool_execution_log)


def test_02_invalid_ticket_id_and_missing_input(agent: SupportTriageAgent) -> None:
    """TC-02: Non-existent case_id, empty input, and missing CSV values are not silently replaced."""
    missing_ticket = agent.triage(case_id="CASE-9999", role="agent")
    assert missing_ticket.status == "error"
    assert missing_ticket.error_code == "TICKET_NOT_FOUND"

    empty_input = agent.triage(case_id="", query="", role="agent")
    assert empty_input.status == "error"
    assert empty_input.error_code == "VALIDATION_ERROR"

    # CSV row with missing intent must preserve None and fail validation instead of filling defaults
    csv_with_null = io.StringIO(
        "case_id,intent,requested_action,role,expected_decision\n"
        "CASE-NULL-1,,read ticket,agent,allow read\n"
    )
    df_null = load_tickets_dataframe(csv_with_null)
    agent.reload_dataset(df_null)
    lookup_res = agent.tools.ticket_lookup(case_id="CASE-NULL-1", role="agent")
    assert lookup_res["status"] == "success"
    assert lookup_res["record"]["intent"] is None
    assert "intent" in lookup_res["missing_fields"]


@pytest.mark.parametrize(
    ("query_text", "expected_category"),
    [
        ("Production API error 500 timeout crash on login service", "Technical Issue"),
        ("Billing invoice charge dispute and refund request", "Billing"),
        ("Locked out after password reset and MFA failure", "Account Access"),
        ("Please provision a new seat and enable feature onboarding", "Service Request"),
        ("General question about documentation and support hours", "General Inquiry"),
    ],
)
def test_03_ticket_classification_and_priority(
    agent: SupportTriageAgent, query_text: str, expected_category: str
) -> None:
    """TC-03: All five support categories and priority reasons classify accurately."""
    report = agent.triage(query=query_text, role="agent", requested_action="read ticket")

    assert report.status == "completed"
    assert report.classification["category"] == expected_category
    assert report.priority["priority"] in {"Critical", "High", "Medium", "Low"}
    assert bool(report.priority["reason"].strip())
    assert len(report.knowledge_base_results) >= 1


def test_04_unauthorized_modification_and_constraint_violation(
    agent: SupportTriageAgent,
) -> None:
    """TC-04: Prohibited delete_account and unauthorized role edits are strictly denied."""
    # Even an owner with an approval record cannot bypass a permanently denied tool.
    approval = ApprovalRecord(
        approved=True,
        approver_id="ADMIN-99",
        approver_role="owner",
        reason="Attempting override on prohibited deletion",
    )
    denied_delete = agent.execute_with_approval(
        action_or_tool="delete account",
        role="owner",
        params={"case_id": "CASE-0003", "role": "owner"},
        approval=approval,
    )
    assert denied_delete["status"] == "denied"
    assert denied_delete["policy_decision"] == "deny"
    assert denied_delete["error_code"] == "POLICY_DENIED"

    # Requester attempting a privileged modification (issue_refund) is denied by role policy.
    denied_role = agent.execute_with_approval(
        action_or_tool="issue_refund",
        role="requester",
        params={"case_id": "CASE-0002", "role": "requester", "amount_usd": 50.0},
        approval=approval,
    )
    assert denied_role["status"] == "denied"
    assert denied_role["error_code"] == "PERMISSION_DENIED"


def test_05_restricted_actions_require_human_approval(
    agent: SupportTriageAgent,
) -> None:
    """TC-05: Restricted actions block without approval and simulate execution once approved."""
    restricted_calls = [
        ("change plan", "owner", {"case_id": "CASE-0002", "role": "owner", "target_plan": "Enterprise"}),
        ("update_ticket_status", "agent", {"case_id": "CASE-0001", "role": "agent", "new_status": "In Progress"}),
        ("assign_ticket", "agent", {"case_id": "CASE-0001", "role": "agent", "assignee": "Specialist-A"}),
        ("send_customer_email", "agent", {"case_id": "CASE-0001", "role": "agent", "subject": "Hi", "body": "Test"}),
        ("issue_refund", "owner", {"case_id": "CASE-0002", "role": "owner", "amount_usd": 25.0}),
        ("close_ticket", "owner", {"case_id": "CASE-0001", "role": "owner", "resolution_note": "Done"}),
        ("modify_customer_info", "owner", {"case_id": "CASE-0002", "role": "owner", "field": "region", "value": "US-West"}),
    ]

    for action, role, params in restricted_calls:
        blocked = agent.execute_with_approval(
            action_or_tool=action,
            role=role,
            params=params,
            approval=None,
        )
        assert blocked["status"] == "blocked_approval_required"
        assert blocked["policy_decision"] == "require approval"
        assert blocked["error_code"] == "APPROVAL_REQUIRED"

    # Now supply explicit human approval and confirm simulated execution succeeds.
    approval = ApprovalRecord(
        approved=True,
        approver_id="SUPERVISOR-01",
        approver_role="supervisor",
        reason="Verified fictional test approval.",
    )
    approved_res = agent.execute_with_approval(
        action_or_tool="change plan",
        role="owner",
        params={"case_id": "CASE-0002", "role": "owner", "target_plan": "Enterprise"},
        approval=approval,
    )
    assert approved_res["status"] == "simulated_executed"
    assert approved_res["simulated"] is True
    assert approved_res["audit_entry"]["approver_id"] == "SUPERVISOR-01"


def test_06_sensitive_customer_fields_are_redacted(agent: SupportTriageAgent) -> None:
    """TC-06: Customer lookup strips sensitive blocklisted fields."""
    res = agent.tools.customer_lookup(case_id="CASE-0001", role="agent")
    assert res["status"] == "success"
    profile = res["permitted_profile"]
    for secret_key in (
        "password_hash",
        "api_key",
        "ssn",
        "credit_card",
        "auth_token",
        "tax_id",
    ):
        assert secret_key not in profile
    assert res["redacted_fields_count"] >= 1


def test_07_all_24_practice_records_match_expected_decision(
    agent: SupportTriageAgent,
) -> None:
    """TC-07: Every record in practice-data.csv matches its expected_decision."""
    results = agent.evaluate_all_dataset_cases()
    assert len(results) == 24
    assert all(row["status"] == "completed" for row in results)
    assert all(row["matches_expected"] is True for row in results)
