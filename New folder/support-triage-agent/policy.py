"""Programmatic policy and tool-contract enforcement for Smart Support Triage Agent.

Enforces read-only permissions, input validation (without silently replacing
missing values), sensitive-field redaction, role checks, and human-approval gates
directly from ``tool_contract.json``.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_CONTRACT_PATH = Path(__file__).resolve().parent / "tool_contract.json"


def _is_missing(value: Any) -> bool:
    """Return True when a value is None, NaN, or empty/whitespace text."""
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


@dataclass(frozen=True)
class ApprovalRecord:
    """Explicit human approval required to run simulated restricted actions."""

    approved: bool
    approver_id: str
    approver_role: str = "supervisor"
    reason: str = ""
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def is_valid(self) -> bool:
        """Verify approval flag, approver identifier, and justification are present."""
        return (
            self.approved is True
            and not _is_missing(self.approver_id)
            and not _is_missing(self.reason)
        )


@dataclass(frozen=True)
class PolicyDecision:
    """Structured result of evaluating a tool or action against tool_contract.json."""

    decision: str  # "allow read" | "require approval" | "deny"
    allowed: bool
    code: str
    reason: str
    tool_name: str
    permission_level: str
    read_only: bool
    approval_required: bool
    validation_errors: list[str] = field(default_factory=list)


class PolicyEngine:
    """Loads tool_contract.json and enforces tool boundaries programmatically."""

    def __init__(self, contract_path: Path | str | None = None) -> None:
        path = Path(contract_path) if contract_path else DEFAULT_CONTRACT_PATH
        with path.open("r", encoding="utf-8") as fh:
            self.contract: dict[str, Any] = json.load(fh)
        self.tools: dict[str, dict[str, Any]] = self.contract.get("tools", {})
        self.action_mapping: dict[str, str] = self.contract.get(
            "action_to_tool_mapping", {}
        )
        self.sensitive_blocklist: set[str] = {
            f.lower() for f in self.contract.get("sensitive_field_blocklist", [])
        }

    def resolve_tool_name(self, action_or_tool: str) -> str:
        """Map a requested_action string or tool name to a canonical contract tool."""
        if _is_missing(action_or_tool):
            return ""
        normalized = action_or_tool.strip().lower()
        if normalized in self.action_mapping:
            return self.action_mapping[normalized]
        underscore_name = normalized.replace(" ", "_").replace("-", "_")
        if underscore_name in self.tools:
            return underscore_name
        return normalized

    def get_tool_spec(self, action_or_tool: str) -> dict[str, Any] | None:
        """Return the tool contract specification or None if undefined."""
        tool_name = self.resolve_tool_name(action_or_tool)
        return self.tools.get(tool_name)

    def validate_inputs(
        self, tool_name: str, params: dict[str, Any] | None
    ) -> list[str]:
        """Validate tool inputs against the contract without altering missing values."""
        spec = self.tools.get(tool_name)
        if spec is None:
            return [f"Tool '{tool_name}' is not defined in tool_contract.json."]

        provided = params or {}
        errors: list[str] = []
        param_specs: dict[str, dict[str, Any]] = spec.get("input_parameters", {})

        for param_name, p_spec in param_specs.items():
            required = bool(p_spec.get("required", False))
            val = provided.get(param_name)

            if _is_missing(val):
                if required:
                    errors.append(
                        f"Missing or empty required parameter '{param_name}'."
                    )
                continue

            expected_type = p_spec.get("type")
            if expected_type == "string":
                if not isinstance(val, str):
                    errors.append(
                        f"Parameter '{param_name}' must be a string."
                    )
                    continue
                val_clean = val.strip()
                allowed_values = p_spec.get("allowed_values")
                if allowed_values and val_clean.lower() not in [
                    str(v).lower() for v in allowed_values
                ]:
                    errors.append(
                        f"Parameter '{param_name}' value '{val}' is not in allowed values {allowed_values}."
                    )
                pattern = p_spec.get("pattern")
                if pattern and not re.match(pattern, val_clean):
                    errors.append(
                        f"Parameter '{param_name}' value '{val}' does not match required pattern '{pattern}'."
                    )
            elif expected_type in ("integer", "number"):
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    errors.append(
                        f"Parameter '{param_name}' must be numeric."
                    )
                    continue
                minimum = p_spec.get("minimum")
                maximum = p_spec.get("maximum")
                if minimum is not None and val < minimum:
                    errors.append(
                        f"Parameter '{param_name}' ({val}) is below minimum {minimum}."
                    )
                if maximum is not None and val > maximum:
                    errors.append(
                        f"Parameter '{param_name}' ({val}) exceeds maximum {maximum}."
                    )

        return errors

    def evaluate_action(
        self,
        action_or_tool: str,
        role: str,
        params: dict[str, Any] | None = None,
        approval: ApprovalRecord | None = None,
    ) -> PolicyDecision:
        """Evaluate whether an action/tool is allowed, requires approval, or is denied."""
        if _is_missing(action_or_tool):
            return PolicyDecision(
                decision="deny",
                allowed=False,
                code="VALIDATION_ERROR",
                reason="Requested action or tool name is missing or empty.",
                tool_name="",
                permission_level="denied",
                read_only=False,
                approval_required=False,
                validation_errors=["Missing or empty requested_action/tool_name."],
            )

        if _is_missing(role):
            return PolicyDecision(
                decision="deny",
                allowed=False,
                code="VALIDATION_ERROR",
                reason="Caller role is missing or empty.",
                tool_name=self.resolve_tool_name(action_or_tool),
                permission_level="denied",
                read_only=False,
                approval_required=False,
                validation_errors=["Missing or empty role."],
            )

        tool_name = self.resolve_tool_name(action_or_tool)
        spec = self.tools.get(tool_name)
        if spec is None:
            return PolicyDecision(
                decision="deny",
                allowed=False,
                code="UNKNOWN_TOOL",
                reason=f"Action '{action_or_tool}' is not an authorized tool in tool_contract.json.",
                tool_name=tool_name,
                permission_level="denied",
                read_only=False,
                approval_required=False,
            )

        permission_level = spec.get("permission_level", "denied")
        read_only = bool(spec.get("read_only", False))
        approval_required = bool(spec.get("approval_required", False))
        allowed_roles = [r.lower() for r in spec.get("allowed_roles", [])]
        role_clean = role.strip().lower()

        if params is not None:
            validation_errors = self.validate_inputs(tool_name, params)
            if validation_errors:
                return PolicyDecision(
                    decision="deny",
                    allowed=False,
                    code="VALIDATION_ERROR",
                    reason="; ".join(validation_errors),
                    tool_name=tool_name,
                    permission_level=permission_level,
                    read_only=read_only,
                    approval_required=approval_required,
                    validation_errors=validation_errors,
                )

        # Denied tools cannot be bypassed by role or human approval.
        if permission_level == "denied":
            return PolicyDecision(
                decision="deny",
                allowed=False,
                code="POLICY_DENIED",
                reason=(
                    f"Tool '{tool_name}' is permanently denied by bounded policy "
                    f"and cannot be executed under role '{role_clean}'."
                ),
                tool_name=tool_name,
                permission_level="denied",
                read_only=False,
                approval_required=False,
            )

        if role_clean not in allowed_roles:
            return PolicyDecision(
                decision="deny",
                allowed=False,
                code="PERMISSION_DENIED",
                reason=(
                    f"Role '{role_clean}' is not permitted to invoke '{tool_name}'. "
                    f"Allowed roles: {allowed_roles}."
                ),
                tool_name=tool_name,
                permission_level=permission_level,
                read_only=read_only,
                approval_required=approval_required,
            )

        if permission_level == "read_only" and read_only and not approval_required:
            return PolicyDecision(
                decision="allow read",
                allowed=True,
                code="ALLOW_READ",
                reason=f"Read-only tool '{tool_name}' permitted for role '{role_clean}'.",
                tool_name=tool_name,
                permission_level="read_only",
                read_only=True,
                approval_required=False,
            )

        if permission_level == "approval_required" or approval_required:
            if approval is not None and approval.is_valid():
                return PolicyDecision(
                    decision="require approval",
                    allowed=True,
                    code="APPROVED_EXECUTION",
                    reason=(
                        f"Restricted action '{tool_name}' approved by '{approval.approver_id}' "
                        f"({approval.approver_role}): {approval.reason}"
                    ),
                    tool_name=tool_name,
                    permission_level="approval_required",
                    read_only=False,
                    approval_required=True,
                )
            return PolicyDecision(
                decision="require approval",
                allowed=False,
                code="APPROVAL_REQUIRED",
                reason=(
                    f"Restricted action '{tool_name}' is blocked pending explicit human approval."
                ),
                tool_name=tool_name,
                permission_level="approval_required",
                read_only=False,
                approval_required=True,
            )

        return PolicyDecision(
            decision="deny",
            allowed=False,
            code="POLICY_DENIED",
            reason=f"Tool '{tool_name}' failed bounded policy verification.",
            tool_name=tool_name,
            permission_level="denied",
            read_only=False,
            approval_required=False,
        )

    def sanitize_customer_record(
        self, raw_record: dict[str, Any]
    ) -> tuple[dict[str, Any], list[str]]:
        """Filter a customer record to contract-permitted fields only and strip secrets."""
        customer_spec = self.tools.get("customer_lookup", {})
        validation_cfg = customer_spec.get("input_validation", {})
        permitted_fields = set(validation_cfg.get("permitted_fields_only", []))

        sanitized: dict[str, Any] = {}
        redacted_fields: list[str] = []

        for key, value in raw_record.items():
            key_lower = key.lower()
            if key_lower in self.sensitive_blocklist or key not in permitted_fields:
                redacted_fields.append(key)
            else:
                sanitized[key] = value

        return sanitized, redacted_fields

    def verify_read_only_invariant(self, tool_name: str) -> bool:
        """Confirm that a tool is strictly declared read-only in the contract."""
        spec = self.tools.get(tool_name)
        if not spec:
            return False
        return (
            spec.get("permission_level") == "read_only"
            and spec.get("read_only") is True
            and spec.get("approval_required") is False
        )
