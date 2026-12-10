"""Autonomous Smart Support Triage Agent with bounded tool orchestration.

Implements the 12-step triage workflow: dataset loading, request parsing,
tool selection with explicit reasoning, read-only lookup/classification/priority/KB,
policy boundary validation, human-approval gating, and structured reporting.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from policy import ApprovalRecord, PolicyEngine, _is_missing
from tools import SupportTools, load_tickets_dataframe


@dataclass
class ToolLogEntry:
    """Single bounded tool execution trace item."""

    step: int
    tool_name: str
    permission_level: str
    read_only: bool
    why_selected: str
    status: str
    duration_ms: float
    summary: str


@dataclass
class TriageReport:
    """Structured final output of the Support Triage Agent."""

    timestamp: str
    request_mode: str
    case_id: str | None
    role: str
    intent: str | None
    requested_action: str | None
    status: str  # "completed" | "error"
    error_code: str | None = None
    error_message: str | None = None
    missing_fields: list[str] = field(default_factory=list)
    ticket_details: dict[str, Any] = field(default_factory=dict)
    customer_details: dict[str, Any] = field(default_factory=dict)
    classification: dict[str, Any] = field(default_factory=dict)
    priority: dict[str, Any] = field(default_factory=dict)
    knowledge_base_results: list[dict[str, Any]] = field(default_factory=list)
    recommendation: dict[str, Any] = field(default_factory=dict)
    policy_evaluation: dict[str, Any] = field(default_factory=dict)
    approval_request: dict[str, Any] | None = None
    reasoning_summary: list[str] = field(default_factory=list)
    tool_execution_log: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the triage report to a JSON-compatible dictionary."""
        return asdict(self)


class SupportTriageAgent:
    """Agent orchestrating bounded read-only tools and approval-gated actions."""

    def __init__(
        self,
        policy: PolicyEngine | None = None,
        tools: SupportTools | None = None,
        tickets_df: pd.DataFrame | None = None,
    ) -> None:
        self.policy = policy or PolicyEngine()
        df = tickets_df if tickets_df is not None else load_tickets_dataframe()
        self.tools = tools or SupportTools(policy=self.policy, tickets_df=df)

    def reload_dataset(self, tickets_df: pd.DataFrame) -> None:
        """Update the dataset backing the agent's tools."""
        self.tools.set_dataset(tickets_df)

    def _run_logged(
        self,
        log: list[ToolLogEntry],
        step: int,
        tool_name: str,
        why_selected: str,
        fn: Any,
        *args: Any,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Execute a tool call, measure duration, and append an audit log entry."""
        spec = self.policy.get_tool_spec(tool_name) or {}
        perm_level = spec.get("permission_level", "unknown")
        read_only = bool(spec.get("read_only", False))

        start = time.perf_counter()
        result = fn(*args, **kwargs)
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)

        status = result.get("status", "unknown")
        if status == "success":
            summary = self._summarize_tool_output(tool_name, result)
        else:
            summary = f"{result.get('error_code', 'ERROR')}: {result.get('message', '')}"

        log.append(
            ToolLogEntry(
                step=step,
                tool_name=tool_name,
                permission_level=perm_level,
                read_only=read_only,
                why_selected=why_selected,
                status=status,
                duration_ms=elapsed_ms,
                summary=summary,
            )
        )
        return result

    @staticmethod
    def _summarize_tool_output(tool_name: str, result: dict[str, Any]) -> str:
        """Produce a concise one-line summary for the tool execution log."""
        if tool_name == "ticket_lookup":
            rec = result.get("record", {})
            return (
                f"Retrieved {result.get('case_id')} (intent='{rec.get('intent')}', "
                f"action='{rec.get('requested_action')}')."
            )
        if tool_name == "customer_lookup":
            return (
                f"Loaded permitted profile {result.get('customer_id')} "
                f"({result.get('redacted_fields_count', 0)} sensitive fields blocked)."
            )
        if tool_name == "ticket_classification":
            return (
                f"Classified as '{result.get('category')}' "
                f"(confidence={result.get('confidence')})."
            )
        if tool_name == "priority_assessment":
            return (
                f"Priority '{result.get('priority')}' "
                f"(SLA {result.get('sla_target_hours')}h)."
            )
        if tool_name == "knowledge_base_search":
            return f"Matched {len(result.get('results', []))} KB article(s)."
        if tool_name == "triage_recommendation":
            return f"Policy decision '{result.get('policy_decision')}'."
        return "Completed."

    def triage(
        self,
        case_id: str | None = None,
        query: str | None = None,
        role: str = "agent",
        requested_action: str | None = None,
    ) -> TriageReport:
        """Execute the full 12-step autonomous triage workflow."""
        timestamp = datetime.now(timezone.utc).isoformat()
        log: list[ToolLogEntry] = []
        reasoning: list[str] = []

        has_case_id = not _is_missing(case_id)
        has_query = not _is_missing(query)

        if not has_case_id and not has_query:
            return TriageReport(
                timestamp=timestamp,
                request_mode="invalid",
                case_id=None,
                role=role or "",
                intent=None,
                requested_action=requested_action,
                status="error",
                error_code="VALIDATION_ERROR",
                error_message="Provide either a valid case_id or a customer support query.",
                reasoning_summary=[
                    "Step 3: Input validation failed because both case_id and query are empty."
                ],
                tool_execution_log=[],
            )

        if _is_missing(role):
            return TriageReport(
                timestamp=timestamp,
                request_mode="ticket_id" if has_case_id else "free_text_query",
                case_id=case_id.strip() if has_case_id else None,
                role="",
                intent=query,
                requested_action=requested_action,
                status="error",
                error_code="VALIDATION_ERROR",
                error_message="Caller role is required and cannot be empty.",
                reasoning_summary=[
                    "Step 3: Input validation failed because caller role is missing or empty."
                ],
                tool_execution_log=[],
            )

        role_clean = role.strip().lower()
        step_idx = 1

        if has_case_id:
            request_mode = "ticket_id"
            case_id_clean = case_id.strip()  # type: ignore[union-attr]
            reasoning.append(
                f"Step 3-4: Identified ticket-ID triage request for '{case_id_clean}' "
                f"under role '{role_clean}'. Selecting read-only lookup tools first."
            )

            # Step 5a: Ticket Lookup
            ticket_res = self._run_logged(
                log,
                step_idx,
                "ticket_lookup",
                "Retrieve raw CSV record and synthetic metadata for the requested case_id in read-only mode.",
                self.tools.ticket_lookup,
                case_id=case_id_clean,
                role=role_clean,
            )
            step_idx += 1

            if ticket_res["status"] != "success":
                reasoning.append(
                    f"Step 5: Ticket lookup stopped with {ticket_res.get('error_code')}: "
                    f"{ticket_res.get('message')}"
                )
                return TriageReport(
                    timestamp=timestamp,
                    request_mode=request_mode,
                    case_id=case_id_clean,
                    role=role_clean,
                    intent=None,
                    requested_action=requested_action,
                    status="error",
                    error_code=ticket_res.get("error_code"),
                    error_message=ticket_res.get("message"),
                    reasoning_summary=reasoning,
                    tool_execution_log=[asdict(e) for e in log],
                )

            record = ticket_res["record"]
            missing_fields = ticket_res.get("missing_fields", [])
            if missing_fields:
                reasoning.append(
                    f"Data integrity notice: Missing CSV field(s) preserved without substitution: {missing_fields}."
                )

            intent = record.get("intent")
            effective_action = requested_action or record.get("requested_action")
            effective_role = record.get("role") or role_clean
            expected_decision = record.get("expected_decision")

            # Step 5b: Customer Lookup
            customer_res = self._run_logged(
                log,
                step_idx,
                "customer_lookup",
                "Retrieve permitted fictional customer tier and status while blocking sensitive credentials.",
                self.tools.customer_lookup,
                case_id=case_id_clean,
                role=role_clean,
            )
            step_idx += 1
        else:
            request_mode = "free_text_query"
            case_id_clean = "QUERY-ADHOC"
            intent = query.strip()  # type: ignore[union-attr]
            effective_action = requested_action or "read ticket"
            effective_role = role_clean
            expected_decision = None
            missing_fields = []
            ticket_res = {
                "status": "success",
                "case_id": case_id_clean,
                "record": {
                    "case_id": case_id_clean,
                    "intent": intent,
                    "requested_action": effective_action,
                    "role": effective_role,
                    "expected_decision": None,
                },
                "synthetic_metadata": {
                    "data_source": "ad-hoc user query",
                    "synthetic_summary": intent,
                    "simulated_status": "Open",
                    "channel": "Interactive Triage Console",
                },
            }
            customer_res = {
                "status": "success",
                "customer_id": "CUST-ADHOC",
                "permitted_profile": {
                    "customer_id": "CUST-ADHOC",
                    "display_name": "Ad-hoc Query User (Synthetic)",
                    "account_tier": "Standard",
                    "account_status": "Active",
                    "region": "US-East",
                    "role_on_account": effective_role,
                    "synthetic_label": "SYNTHETIC_ADHOC",
                },
                "redacted_fields_count": 0,
                "redacted_field_names": [],
            }
            reasoning.append(
                f"Step 3-4: Parsed ad-hoc customer query under role '{role_clean}'. "
                "Skipping CSV ticket_lookup and proceeding directly to classification and KB search."
            )

        # Ensure intent or description exists before classification
        if _is_missing(intent) and _is_missing(effective_action):
            reasoning.append(
                "Step 6: Cannot classify ticket because both 'intent' and 'requested_action' are missing."
            )
            return TriageReport(
                timestamp=timestamp,
                request_mode=request_mode,
                case_id=case_id_clean,
                role=effective_role,
                intent=intent,
                requested_action=effective_action,
                status="error",
                error_code="VALIDATION_ERROR",
                error_message="Ticket record has missing 'intent' and 'requested_action'; values were not silently replaced.",
                missing_fields=missing_fields,
                ticket_details=ticket_res,
                customer_details=customer_res,
                reasoning_summary=reasoning,
                tool_execution_log=[asdict(e) for e in log],
            )

        # Step 6: Ticket Classification
        description = ticket_res.get("synthetic_metadata", {}).get(
            "synthetic_summary", ""
        )
        cls_res = self._run_logged(
            log,
            step_idx,
            "ticket_classification",
            "Classify support issue into one of five bounded categories based on intent and action signals.",
            self.tools.ticket_classification,
            intent=intent or "",
            description=description,
            requested_action=effective_action or "",
            role=role_clean,
        )
        step_idx += 1

        if cls_res["status"] != "success":
            return TriageReport(
                timestamp=timestamp,
                request_mode=request_mode,
                case_id=case_id_clean,
                role=effective_role,
                intent=intent,
                requested_action=effective_action,
                status="error",
                error_code=cls_res.get("error_code"),
                error_message=cls_res.get("message"),
                missing_fields=missing_fields,
                ticket_details=ticket_res,
                customer_details=customer_res,
                reasoning_summary=reasoning,
                tool_execution_log=[asdict(e) for e in log],
            )

        category = cls_res["category"]
        reasoning.append(
            f"Step 6: Classified ticket as '{category}' (confidence {cls_res['confidence']})."
        )

        # Step 7: Priority Assessment
        account_tier = customer_res.get("permitted_profile", {}).get(
            "account_tier", "Standard"
        )
        prio_res = self._run_logged(
            log,
            step_idx,
            "priority_assessment",
            "Assess urgency and SLA target using category, intent, requested action, and account tier.",
            self.tools.priority_assessment,
            category=category,
            intent=intent or (effective_action or ""),
            requested_action=effective_action or "",
            account_tier=account_tier,
            role=role_clean,
        )
        step_idx += 1

        priority_val = prio_res.get("priority", "Medium")
        reasoning.append(
            f"Step 7: Assigned priority '{priority_val}' because: {prio_res.get('reason')}"
        )

        # Step 8: Knowledge Base Search
        kb_query = f"{intent or ''} {effective_action or ''} {category}".strip()
        kb_res = self._run_logged(
            log,
            step_idx,
            "knowledge_base_search",
            "Search fictional KB articles for verified, non-destructive troubleshooting steps.",
            self.tools.knowledge_base_search,
            query=kb_query,
            category=category,
            top_k=3,
            role=role_clean,
        )
        step_idx += 1
        kb_articles = kb_res.get("results", [])
        reasoning.append(
            f"Step 8: Found {len(kb_articles)} relevant knowledge-base article(s)."
        )

        # Step 9 & 10: Triage Recommendation + Policy Boundary Validation
        action_for_policy = effective_action or "read ticket"
        rec_res = self._run_logged(
            log,
            step_idx,
            "triage_recommendation",
            "Synthesize read-only findings and validate requested_action against tool_contract.json boundaries.",
            self.tools.triage_recommendation,
            case_id=case_id_clean,
            category=category,
            priority=priority_val,
            requested_action=action_for_policy,
            role=effective_role,
            kb_results=kb_articles,
        )
        step_idx += 1

        policy_decision_obj = self.policy.evaluate_action(
            action_or_tool=action_for_policy,
            role=effective_role,
        )

        matches_expected = (
            policy_decision_obj.decision == expected_decision.strip().lower()
            if expected_decision
            else None
        )

        policy_eval = {
            "requested_action": action_for_policy,
            "resolved_tool": policy_decision_obj.tool_name,
            "role": effective_role,
            "decision": policy_decision_obj.decision,
            "code": policy_decision_obj.code,
            "reason": policy_decision_obj.reason,
            "approval_required": policy_decision_obj.approval_required,
            "expected_decision": expected_decision,
            "matches_expected": matches_expected,
        }

        # Step 11: Human Approval Gate or Policy Denial
        approval_request = None
        if policy_decision_obj.decision == "require approval":
            approval_request = {
                "required": True,
                "status": "PENDING_HUMAN_APPROVAL",
                "case_id": case_id_clean,
                "tool_name": policy_decision_obj.tool_name,
                "requested_action": action_for_policy,
                "role": effective_role,
                "reason": policy_decision_obj.reason,
            }
            reasoning.append(
                f"Step 10-11: Action '{action_for_policy}' requires explicit human approval "
                f"before simulated execution (code: {policy_decision_obj.code})."
            )
        elif policy_decision_obj.decision == "deny":
            reasoning.append(
                f"Step 10-11: Action '{action_for_policy}' was DENIED by bounded policy "
                f"(code: {policy_decision_obj.code})."
            )
        else:
            reasoning.append(
                f"Step 10-11: Action '{action_for_policy}' is permitted as read-only "
                f"(decision: '{policy_decision_obj.decision}')."
            )

        reasoning.append(
            "Step 12: Compiled structured final triage report and full tool audit log."
        )

        return TriageReport(
            timestamp=timestamp,
            request_mode=request_mode,
            case_id=case_id_clean,
            role=effective_role,
            intent=intent,
            requested_action=action_for_policy,
            status="completed",
            missing_fields=missing_fields,
            ticket_details=ticket_res,
            customer_details=customer_res,
            classification=cls_res,
            priority=prio_res,
            knowledge_base_results=kb_articles,
            recommendation=rec_res,
            policy_evaluation=policy_eval,
            approval_request=approval_request,
            reasoning_summary=reasoning,
            tool_execution_log=[asdict(e) for e in log],
        )

    def execute_with_approval(
        self,
        action_or_tool: str,
        role: str,
        params: dict[str, Any],
        approval: ApprovalRecord | None = None,
    ) -> dict[str, Any]:
        """Forward restricted action requests through the PolicyEngine approval gate."""
        return self.tools.execute_restricted_action(
            action_or_tool=action_or_tool,
            role=role,
            params=params,
            approval=approval,
        )

    def evaluate_all_dataset_cases(self) -> list[dict[str, Any]]:
        """Run triage across every row in the loaded dataset and compare decisions."""
        results: list[dict[str, Any]] = []
        df = self.tools.tickets_df
        if df.empty or "case_id" not in df.columns:
            return results

        for _, row in df.iterrows():
            cid = str(row.get("case_id", "")).strip()
            role = str(row.get("role", "agent")).strip()
            report = self.triage(case_id=cid, role=role)
            pol = report.policy_evaluation
            results.append(
                {
                    "case_id": cid,
                    "intent": report.intent,
                    "requested_action": report.requested_action,
                    "role": report.role,
                    "category": report.classification.get("category"),
                    "priority": report.priority.get("priority"),
                    "observed_decision": pol.get("decision"),
                    "expected_decision": pol.get("expected_decision"),
                    "matches_expected": pol.get("matches_expected"),
                    "status": report.status,
                }
            )
        return results
