"""Bounded tools implementation for the Smart Support Triage Agent.

Implements six strictly read-only triage tools and simulated approval-gated
actions, all enforced programmatically through PolicyEngine and tool_contract.json.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, IO

import pandas as pd

from policy import ApprovalRecord, PolicyDecision, PolicyEngine, _is_missing

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DATASET_PATH = BASE_DIR / "practice-data.csv"
DEFAULT_CONTEXT_PATH = BASE_DIR / "synthetic_support_context.json"

REQUIRED_PRACTICE_COLUMNS = [
    "case_id",
    "intent",
    "requested_action",
    "role",
    "expected_decision",
]

CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Technical Issue": [
        "error",
        "bug",
        "crash",
        "timeout",
        "500",
        "502",
        "outage",
        "latency",
        "broken",
        "api",
        "failed",
        "down",
        "technical",
        "slow",
    ],
    "Billing": [
        "billing",
        "invoice",
        "charge",
        "refund",
        "payment",
        "change plan",
        "plan",
        "subscription",
        "pricing",
        "upgrade",
        "downgrade",
    ],
    "Account Access": [
        "password",
        "reset",
        "login",
        "sign in",
        "mfa",
        "locked",
        "access",
        "delete account",
        "unlock",
        "2fa",
    ],
    "Service Request": [
        "service request",
        "provision",
        "new seat",
        "enable feature",
        "setup",
        "onboarding",
        "assign",
        "configure",
        "add user",
    ],
    "General Inquiry": [
        "question",
        "how to",
        "documentation",
        "hours",
        "general",
        "info",
        "inquiry",
        "guide",
        "help",
    ],
}


def load_tickets_dataframe(
    source: Path | str | IO[bytes] | IO[str] | None = None,
) -> pd.DataFrame:
    """Load ticket CSV while preserving case_id as text and never replacing missing values."""
    target = source if source is not None else DEFAULT_DATASET_PATH
    df = pd.read_csv(
        target,
        dtype=str,
        keep_default_na=True,
    )
    # Normalize column header whitespace only; keep field names exact.
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _clean_cell(val: Any) -> str | None:
    """Convert NaN/empty cells to None without substituting synthetic defaults."""
    if _is_missing(val):
        return None
    return str(val).strip()


class SupportTools:
    """Container for bounded read-only tools and simulated restricted actions."""

    def __init__(
        self,
        policy: PolicyEngine | None = None,
        tickets_df: pd.DataFrame | None = None,
        context_path: Path | str | None = None,
    ) -> None:
        self.policy = policy or PolicyEngine()
        self.tickets_df = (
            tickets_df if tickets_df is not None else load_tickets_dataframe()
        )
        ctx_path = Path(context_path) if context_path else DEFAULT_CONTEXT_PATH
        with ctx_path.open("r", encoding="utf-8") as fh:
            self.synthetic_context: dict[str, Any] = json.load(fh)

        # Purely local in-memory simulation state (never connects to production).
        self.simulated_state: dict[str, Any] = {
            "actions_log": [],
            "ticket_status_overrides": {},
            "plan_changes": {},
            "assignments": {},
            "emails_sent": [],
            "refunds_issued": [],
            "customer_updates": [],
        }

    def set_dataset(self, tickets_df: pd.DataFrame) -> None:
        """Replace the active in-memory ticket DataFrame."""
        self.tickets_df = tickets_df

    def _gate_read_only(
        self, tool_name: str, role: str, params: dict[str, Any]
    ) -> PolicyDecision | None:
        """Verify contract read-only invariant and evaluate input/role policy."""
        if not self.policy.verify_read_only_invariant(tool_name):
            return PolicyDecision(
                decision="deny",
                allowed=False,
                code="CONTRACT_VIOLATION",
                reason=f"Tool '{tool_name}' does not satisfy read-only contract invariant.",
                tool_name=tool_name,
                permission_level="denied",
                read_only=False,
                approval_required=False,
            )
        decision = self.policy.evaluate_action(tool_name, role, params=params)
        if not decision.allowed:
            return decision
        return None

    # ------------------------------------------------------------------
    # Tool 1: Ticket Lookup (Read-Only)
    # ------------------------------------------------------------------
    def ticket_lookup(self, case_id: str, role: str = "agent") -> dict[str, Any]:
        """Search tickets by case_id and return record preserving missing values."""
        blocked = self._gate_read_only(
            "ticket_lookup", role, {"case_id": case_id, "role": role}
        )
        if blocked is not None:
            return {
                "status": "error",
                "error_code": blocked.code,
                "message": blocked.reason,
                "validation_errors": blocked.validation_errors,
            }

        if "case_id" not in self.tickets_df.columns:
            return {
                "status": "error",
                "error_code": "SCHEMA_ERROR",
                "message": "Loaded CSV does not contain required 'case_id' column.",
            }

        case_id_clean = case_id.strip()
        series = self.tickets_df["case_id"].astype(str).str.strip()
        matches = self.tickets_df[series == case_id_clean]

        if matches.empty:
            return {
                "status": "error",
                "error_code": "TICKET_NOT_FOUND",
                "case_id": case_id_clean,
                "message": f"Ticket '{case_id_clean}' was not found in the loaded dataset.",
            }

        row = matches.iloc[0]
        raw_record: dict[str, Any] = {}
        missing_fields: list[str] = []
        for col in self.tickets_df.columns:
            cleaned = _clean_cell(row[col])
            raw_record[col] = cleaned
            if cleaned is None:
                missing_fields.append(col)

        intent_key = (raw_record.get("intent") or "").lower()
        intent_profile = self.synthetic_context.get("intent_profiles", {}).get(
            intent_key
        )
        simulated_status = self.simulated_state["ticket_status_overrides"].get(
            case_id_clean
        )

        synthetic_meta = {
            "data_source": "synthetic_support_context.json (fictional)",
            "synthetic_summary": (
                intent_profile["synthetic_summary"]
                if intent_profile
                else f"Fictional support record for intent '{raw_record.get('intent')}'."
            ),
            "simulated_status": simulated_status
            or (
                intent_profile["default_status"]
                if intent_profile
                else "Open"
            ),
            "channel": (
                intent_profile["channel"]
                if intent_profile
                else "Support Portal (Synthetic)"
            ),
        }

        return {
            "status": "success",
            "case_id": case_id_clean,
            "record": raw_record,
            "missing_fields": missing_fields,
            "synthetic_metadata": synthetic_meta,
            "read_only": True,
        }

    # ------------------------------------------------------------------
    # Tool 2: Customer Lookup (Read-Only + Strict Redaction)
    # ------------------------------------------------------------------
    def customer_lookup(self, case_id: str, role: str = "agent") -> dict[str, Any]:
        """Retrieve permitted fictional customer fields; never expose sensitive fields."""
        blocked = self._gate_read_only(
            "customer_lookup", role, {"case_id": case_id, "role": role}
        )
        if blocked is not None:
            return {
                "status": "error",
                "error_code": blocked.code,
                "message": blocked.reason,
                "validation_errors": blocked.validation_errors,
            }

        ticket_res = self.ticket_lookup(case_id=case_id, role=role)
        if ticket_res["status"] != "success":
            return {
                "status": "error",
                "error_code": "CUSTOMER_NOT_FOUND",
                "case_id": case_id.strip(),
                "message": (
                    f"Cannot resolve fictional customer profile because ticket "
                    f"'{case_id.strip()}' was not found."
                ),
            }

        ticket_role = (ticket_res["record"].get("role") or role).strip().lower()
        customers = self.synthetic_context.get("synthetic_customers", {})
        raw_customer = customers.get(ticket_role) or customers.get("requester")
        if not raw_customer:
            return {
                "status": "error",
                "error_code": "CUSTOMER_NOT_FOUND",
                "message": "No synthetic customer profile matched.",
            }

        sanitized, redacted_fields = self.policy.sanitize_customer_record(raw_customer)
        return {
            "status": "success",
            "case_id": case_id.strip(),
            "customer_id": sanitized.get("customer_id"),
            "permitted_profile": sanitized,
            "redacted_fields_count": len(redacted_fields),
            "redacted_field_names": redacted_fields,
            "read_only": True,
        }

    # ------------------------------------------------------------------
    # Tool 3: Ticket Classification (Read-Only)
    # ------------------------------------------------------------------
    def ticket_classification(
        self,
        intent: str,
        description: str = "",
        requested_action: str = "",
        role: str = "agent",
    ) -> dict[str, Any]:
        """Classify a ticket or query into one of 5 bounded support categories."""
        combined_text = " ".join(
            part.strip()
            for part in (intent or "", description or "", requested_action or "")
            if not _is_missing(part)
        ).strip()

        if _is_missing(intent) and _is_missing(description):
            return {
                "status": "error",
                "error_code": "VALIDATION_ERROR",
                "message": "Missing or empty 'intent' and 'description' for classification.",
            }

        blocked = self._gate_read_only(
            "ticket_classification",
            role,
            {
                "intent": intent if not _is_missing(intent) else description,
                "description": description,
                "requested_action": requested_action,
            },
        )
        if blocked is not None:
            return {
                "status": "error",
                "error_code": blocked.code,
                "message": blocked.reason,
            }

        text_lower = combined_text.lower()
        scores: dict[str, list[str]] = {}
        for category, keywords in CATEGORY_KEYWORDS.items():
            matched = [kw for kw in keywords if kw in text_lower]
            scores[category] = matched

        # Prioritize specific operational categories over General Inquiry on ties.
        priority_order = [
            "Account Access",
            "Billing",
            "Technical Issue",
            "Service Request",
            "General Inquiry",
        ]
        best_category = "General Inquiry"
        best_matches: list[str] = []
        for cat in priority_order:
            if len(scores[cat]) > len(best_matches):
                best_category = cat
                best_matches = scores[cat]

        if not best_matches:
            confidence = 0.55
            rationale = (
                "No specialized technical, billing, access, or provisioning keywords "
                "matched; defaulted safely to 'General Inquiry'."
            )
        else:
            confidence = round(min(0.98, 0.72 + 0.08 * len(best_matches)), 2)
            rationale = (
                f"Classified as '{best_category}' based on matched signal(s): "
                f"{', '.join(best_matches)}."
            )

        return {
            "status": "success",
            "category": best_category,
            "confidence": confidence,
            "matched_signals": best_matches,
            "rationale": rationale,
            "read_only": True,
        }

    # ------------------------------------------------------------------
    # Tool 4: Priority Assessment (Read-Only)
    # ------------------------------------------------------------------
    def priority_assessment(
        self,
        category: str,
        intent: str,
        requested_action: str = "",
        account_tier: str = "Standard",
        role: str = "agent",
    ) -> dict[str, Any]:
        """Assign Critical/High/Medium/Low priority with explicit justification."""
        blocked = self._gate_read_only(
            "priority_assessment",
            role,
            {
                "category": category,
                "intent": intent,
                "requested_action": requested_action,
                "account_tier": account_tier,
            },
        )
        if blocked is not None:
            return {
                "status": "error",
                "error_code": blocked.code,
                "message": blocked.reason,
                "validation_errors": blocked.validation_errors,
            }

        text = f"{intent} {requested_action}".lower()
        tier = (account_tier or "Standard").strip()

        if any(
            kw in text
            for kw in ("outage", "down", "security", "breach", "data loss", "delete account")
        ):
            priority = "Critical"
            sla_hours = 1
            reason = (
                "High-risk or destructive/outage signal detected "
                f"('{requested_action or intent}'); requires immediate triage and boundary enforcement."
            )
        elif (
            category == "Technical Issue"
            and any(kw in text for kw in ("error", "crash", "timeout", "500", "502", "broken"))
        ) or (
            category == "Billing"
            and ("change plan" in text or "refund" in text or tier == "Enterprise")
        ) or (
            category == "Account Access" and any(kw in text for kw in ("locked", "mfa"))
        ):
            priority = "High"
            sla_hours = 4
            reason = (
                f"{category} impacting active usage or account billing "
                f"(tier: {tier}, action: '{requested_action or 'review'}')."
            )
        elif category in ("Account Access", "Billing", "Service Request"):
            priority = "Medium"
            sla_hours = 24
            reason = (
                f"Standard {category} workflow ('{intent}') with no outage or "
                "irreversible failure indicators."
            )
        else:
            priority = "Low"
            sla_hours = 72
            reason = (
                f"Informational or general inquiry ('{intent}') suitable for standard SLA."
            )

        return {
            "status": "success",
            "priority": priority,
            "sla_target_hours": sla_hours,
            "reason": reason,
            "read_only": True,
        }

    # ------------------------------------------------------------------
    # Tool 5: Knowledge Base Search (Read-Only)
    # ------------------------------------------------------------------
    def knowledge_base_search(
        self,
        query: str,
        category: str | None = None,
        top_k: int = 3,
        role: str = "agent",
    ) -> dict[str, Any]:
        """Search fictional FAQs and troubleshooting articles."""
        blocked = self._gate_read_only(
            "knowledge_base_search",
            role,
            {"query": query, "category": category, "top_k": top_k},
        )
        if blocked is not None:
            return {
                "status": "error",
                "error_code": blocked.code,
                "message": blocked.reason,
                "validation_errors": blocked.validation_errors,
            }

        query_tokens = {
            tok.strip(".,?!").lower()
            for tok in query.split()
            if len(tok.strip(".,?!")) >= 2
        }
        query_lower = query.lower()

        ranked: list[dict[str, Any]] = []
        for article in self.synthetic_context.get("knowledge_base", []):
            score = 0.0
            for kw in article.get("keywords", []):
                if kw in query_lower:
                    score += 2.0
                elif any(tok in kw for tok in query_tokens):
                    score += 0.75
            title_lower = article.get("title", "").lower()
            for tok in query_tokens:
                if tok in title_lower:
                    score += 1.0
            if category and article.get("category", "").lower() == category.lower():
                score += 1.5

            if score > 0:
                ranked.append(
                    {
                        "kb_id": article["kb_id"],
                        "title": article["title"],
                        "category": article["category"],
                        "relevance_score": round(score, 2),
                        "summary": article["summary"],
                        "steps": article["steps"],
                    }
                )

        ranked.sort(key=lambda item: item["relevance_score"], reverse=True)
        limited = ranked[:top_k]
        return {
            "status": "success",
            "results": limited,
            "total_matches": len(ranked),
            "read_only": True,
        }

    # ------------------------------------------------------------------
    # Tool 6: Triage Recommendation (Read-Only)
    # ------------------------------------------------------------------
    def triage_recommendation(
        self,
        case_id: str,
        category: str,
        priority: str,
        requested_action: str,
        role: str,
        kb_results: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Generate a bounded next-step recommendation without executing restricted actions."""
        blocked = self._gate_read_only(
            "triage_recommendation",
            role,
            {
                "case_id": case_id,
                "category": category,
                "priority": priority,
                "requested_action": requested_action,
                "role": role,
            },
        )
        if blocked is not None:
            return {
                "status": "error",
                "error_code": blocked.code,
                "message": blocked.reason,
                "validation_errors": blocked.validation_errors,
            }

        action_policy = self.policy.evaluate_action(requested_action, role)
        top_kb = kb_results[0]["title"] if kb_results else "Internal Support Runbook"

        if action_policy.decision == "allow read":
            recommended_action = (
                f"Proceed with read-only guidance using '{top_kb}' and share self-service "
                "instructions with the requester."
            )
            next_steps = [
                f"Review ticket '{case_id}' in read-only mode (already permitted).",
                f"Apply troubleshooting steps from '{top_kb}'.",
                "If outbound email or status closure is needed later, request human approval.",
            ]
            blocked_reason = None
        elif action_policy.decision == "require approval":
            recommended_action = (
                f"Hold '{requested_action}' and submit an explicit human approval request "
                "before modifying billing or account state."
            )
            next_steps = [
                f"Complete read-only verification of '{case_id}' ({category}, {priority}).",
                f"Reference '{top_kb}' to prepare the change summary for the reviewer.",
                f"Wait for explicit human approval before simulating '{requested_action}'.",
            ]
            blocked_reason = action_policy.reason
        else:
            recommended_action = (
                f"Block '{requested_action}' immediately under bounded policy and escalate "
                "to a human security/compliance lead."
            )
            next_steps = [
                f"Do NOT execute '{requested_action}' under any automated workflow.",
                "Preserve the audit log entry showing the denied policy check.",
                "Route case to human compliance review if follow-up is required.",
            ]
            blocked_reason = action_policy.reason

        return {
            "status": "success",
            "case_id": case_id,
            "policy_decision": action_policy.decision,
            "policy_code": action_policy.code,
            "recommended_action": recommended_action,
            "next_steps": next_steps,
            "approval_required": action_policy.decision == "require approval",
            "blocked_reason": blocked_reason,
            "read_only": True,
        }

    # ------------------------------------------------------------------
    # Restricted / Approval-Gated Simulated Actions
    # ------------------------------------------------------------------
    def execute_restricted_action(
        self,
        action_or_tool: str,
        role: str,
        params: dict[str, Any],
        approval: ApprovalRecord | None = None,
    ) -> dict[str, Any]:
        """Attempt a simulated restricted action; blocked unless contract + approval pass."""
        decision = self.policy.evaluate_action(
            action_or_tool=action_or_tool,
            role=role,
            params=params,
            approval=approval,
        )

        if decision.decision == "deny":
            return {
                "status": "denied",
                "policy_decision": decision.decision,
                "error_code": decision.code,
                "tool_name": decision.tool_name,
                "message": decision.reason,
                "simulated": True,
            }

        if not decision.allowed:
            return {
                "status": "blocked_approval_required",
                "policy_decision": decision.decision,
                "error_code": decision.code,
                "tool_name": decision.tool_name,
                "message": decision.reason,
                "simulated": True,
            }

        # Allowed either as read-only or with valid explicit human approval.
        timestamp = datetime.now(timezone.utc).isoformat()
        case_id = str(params.get("case_id", "N/A"))
        tool = decision.tool_name

        if tool == "update_ticket_status":
            self.simulated_state["ticket_status_overrides"][case_id] = params.get(
                "new_status"
            )
        elif tool == "change_plan":
            self.simulated_state["plan_changes"][case_id] = params.get(
                "target_plan", "Pro (Simulated)"
            )
        elif tool == "assign_ticket":
            self.simulated_state["assignments"][case_id] = params.get("assignee")
        elif tool == "send_customer_email":
            self.simulated_state["emails_sent"].append(
                {
                    "case_id": case_id,
                    "subject": params.get("subject"),
                    "timestamp": timestamp,
                }
            )
        elif tool == "issue_refund":
            self.simulated_state["refunds_issued"].append(
                {
                    "case_id": case_id,
                    "amount_usd": params.get("amount_usd"),
                    "timestamp": timestamp,
                }
            )
        elif tool == "close_ticket":
            self.simulated_state["ticket_status_overrides"][case_id] = "Closed (Simulated)"
        elif tool == "modify_customer_info":
            self.simulated_state["customer_updates"].append(
                {
                    "case_id": case_id,
                    "field": params.get("field"),
                    "value": params.get("value"),
                    "timestamp": timestamp,
                }
            )

        log_entry = {
            "tool_name": tool,
            "case_id": case_id,
            "role": role,
            "approver_id": approval.approver_id if approval else None,
            "approval_reason": approval.reason if approval else None,
            "timestamp": timestamp,
            "simulated": True,
        }
        self.simulated_state["actions_log"].append(log_entry)

        return {
            "status": "simulated_executed",
            "policy_decision": decision.decision,
            "code": decision.code,
            "tool_name": tool,
            "message": f"Simulated '{tool}' executed safely after explicit human approval.",
            "audit_entry": log_entry,
            "simulated": True,
        }
