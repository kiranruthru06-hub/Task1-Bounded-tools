"""Smart Support Triage Agent — Streamlit Dashboard.

Modern blue-and-white dashboard for Swynex Technologies Internship Task 01:
Define Bounded Tools. Uses synthetic/fictional practice data only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from agent import SupportTriageAgent, TriageReport
from policy import ApprovalRecord, PolicyEngine
from tools import DEFAULT_DATASET_PATH, load_tickets_dataframe

st.set_page_config(
    page_title="Smart Support Triage Agent | Swynex Task 01",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Blue-and-White Professional Theme CSS
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
    .stApp {
        background-color: #F4F8FD;
        color: #0F2942;
    }
    section[data-testid="stSidebar"] {
        background-color: #FFFFFF;
        border-right: 1px solid #D6E4F5;
    }
    .hero-banner {
        background: linear-gradient(135deg, #0B4F9C 0%, #1976D2 100%);
        color: #FFFFFF;
        padding: 1.4rem 1.8rem;
        border-radius: 12px;
        margin-bottom: 1.2rem;
        box-shadow: 0 4px 14px rgba(11, 79, 156, 0.16);
    }
    .hero-banner h1 {
        margin: 0;
        font-size: 1.7rem;
        font-weight: 700;
        color: #FFFFFF;
    }
    .hero-banner p {
        margin: 0.4rem 0 0 0;
        font-size: 0.95rem;
        color: #E3F0FF;
    }
    .card {
        background-color: #FFFFFF;
        border: 1px solid #D6E4F5;
        border-radius: 10px;
        padding: 1rem 1.2rem;
        margin-bottom: 0.9rem;
        box-shadow: 0 2px 6px rgba(15, 41, 66, 0.04);
    }
    .card-title {
        font-size: 0.82rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #1565C0;
        margin-bottom: 0.45rem;
    }
    .badge {
        display: inline-block;
        padding: 0.25rem 0.65rem;
        border-radius: 999px;
        font-size: 0.8rem;
        font-weight: 600;
    }
    .badge-allow { background: #E3F5EC; color: #0B6E4F; border: 1px solid #A3DEC0; }
    .badge-approve { background: #FFF4E0; color: #9A5B00; border: 1px solid #FAD089; }
    .badge-deny { background: #FDE8E8; color: #9B1C1C; border: 1px solid #F8B4B4; }
    .badge-info { background: #E6F0FA; color: #0B4F9C; border: 1px solid #B8D4F5; }
    .badge-crit { background: #FDE8E8; color: #9B1C1C; border: 1px solid #F8B4B4; }
    .badge-high { background: #FFF0E0; color: #B45309; border: 1px solid #FDBA74; }
    .badge-med { background: #E6F0FA; color: #1D4ED8; border: 1px solid #93C5FD; }
    .badge-low { background: #EEF2F7; color: #475569; border: 1px solid #CBD5E1; }
    </style>
    """,
    unsafe_allow_html=True,
)


def _decision_badge(decision: str) -> str:
    d = (decision or "").lower()
    if d == "allow read":
        return '<span class="badge badge-allow">✅ ALLOW READ</span>'
    if d == "require approval":
        return '<span class="badge badge-approve">⏳ REQUIRE APPROVAL</span>'
    return '<span class="badge badge-deny">⛔ DENY</span>'


def _priority_badge(priority: str) -> str:
    p = (priority or "").lower()
    if p == "critical":
        return '<span class="badge badge-crit">🔴 Critical</span>'
    if p == "high":
        return '<span class="badge badge-high">🟠 High</span>'
    if p == "medium":
        return '<span class="badge badge-med">🔵 Medium</span>'
    return '<span class="badge badge-low">⚪ Low</span>'


# ---------------------------------------------------------------------------
# Session Initialization
# ---------------------------------------------------------------------------
if "policy_engine" not in st.session_state:
    st.session_state.policy_engine = PolicyEngine()

if "tickets_df" not in st.session_state:
    st.session_state.tickets_df = load_tickets_dataframe(DEFAULT_DATASET_PATH)
    st.session_state.dataset_name = "practice-data.csv (Default 24 records)"

if "agent" not in st.session_state:
    st.session_state.agent = SupportTriageAgent(
        policy=st.session_state.policy_engine,
        tickets_df=st.session_state.tickets_df,
    )

if "last_report" not in st.session_state:
    st.session_state.last_report = None

if "approval_history" not in st.session_state:
    st.session_state.approval_history = []


# ---------------------------------------------------------------------------
# Sidebar: Dataset Upload & Triage Controls
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 📂 Dataset Source")
    uploaded_file = st.file_uploader(
        "Upload Support CSV (optional)",
        type=["csv"],
        help="Preserves case_id as text and keeps missing values explicit without replacement.",
    )
    if uploaded_file is not None:
        try:
            new_df = load_tickets_dataframe(uploaded_file)
            st.session_state.tickets_df = new_df
            st.session_state.dataset_name = uploaded_file.name
            st.session_state.agent.reload_dataset(new_df)
            st.success(f"Loaded {len(new_df)} rows from {uploaded_file.name}")
        except Exception as exc:
            st.error(f"Failed to load CSV: {exc}")

    if st.button("Reset to practice-data.csv", use_container_width=True):
        default_df = load_tickets_dataframe(DEFAULT_DATASET_PATH)
        st.session_state.tickets_df = default_df
        st.session_state.dataset_name = "practice-data.csv (Default 24 records)"
        st.session_state.agent.reload_dataset(default_df)
        st.rerun()

    st.caption(f"Active dataset: **{st.session_state.dataset_name}**")
    st.divider()

    st.markdown("### 🔎 Triage Input")
    input_mode = st.radio(
        "Input Mode",
        ["Ticket ID Lookup", "Custom Support Query"],
        horizontal=False,
    )

    df_active = st.session_state.tickets_df
    case_ids = (
        df_active["case_id"].dropna().astype(str).tolist()
        if "case_id" in df_active.columns
        else []
    )

    if input_mode == "Ticket ID Lookup":
        selected_from_list = st.selectbox(
            "Select Ticket ID (from CSV)",
            options=["-- Enter Custom ID --"] + case_ids,
            index=1 if case_ids else 0,
        )
        custom_case_id = st.text_input(
            "Or enter Case ID (e.g., CASE-0001 or CASE-9999)",
            value="" if selected_from_list != "-- Enter Custom ID --" else "CASE-9999",
        )
        effective_case_id = (
            custom_case_id.strip()
            if selected_from_list == "-- Enter Custom ID --" or custom_case_id.strip()
            else selected_from_list
        )
        role_override = st.selectbox(
            "Caller Role",
            ["agent", "owner", "requester"],
            index=0,
        )
        action_override = st.selectbox(
            "Requested Action Override (optional)",
            [
                "(Use CSV requested_action)",
                "read ticket",
                "change plan",
                "update ticket status",
                "assign ticket",
                "send customer email",
                "issue refund",
                "close ticket",
                "modify customer information",
                "delete account",
            ],
        )
        if st.button("🚀 Run Triage Agent", type="primary", use_container_width=True):
            req_act = (
                None
                if action_override == "(Use CSV requested_action)"
                else action_override
            )
            st.session_state.last_report = st.session_state.agent.triage(
                case_id=effective_case_id,
                role=role_override,
                requested_action=req_act,
            )
    else:
        query_text = st.text_area(
            "Customer Support Query",
            value="Production API returning 500 timeout errors during checkout.",
            height=90,
        )
        query_role = st.selectbox(
            "Caller Role",
            ["agent", "owner", "requester"],
            index=0,
            key="query_role",
        )
        query_action = st.selectbox(
            "Requested Action",
            [
                "read ticket",
                "change plan",
                "update ticket status",
                "assign ticket",
                "send customer email",
                "issue refund",
                "close ticket",
                "modify customer information",
                "delete account",
            ],
            key="query_action",
        )
        if st.button("🚀 Analyze Query", type="primary", use_container_width=True):
            st.session_state.last_report = st.session_state.agent.triage(
                query=query_text,
                role=query_role,
                requested_action=query_action,
            )


# ---------------------------------------------------------------------------
# Hero Header & Overview KPIs
# ---------------------------------------------------------------------------
st.markdown(
    """
    <div class="hero-banner">
        <h1>🛡️ Smart Support Triage Agent</h1>
        <p>Swynex Technologies — Agentic AI Internship Task 01: Bounded Tools, Read-Only Enforcement &amp; Human Approval Gates (Simulated Sandbox)</p>
    </div>
    """,
    unsafe_allow_html=True,
)

k1, k2, k3, k4 = st.columns(4)
with k1:
    st.metric("Loaded Tickets", len(st.session_state.tickets_df))
with k2:
    read_only_count = sum(
        1
        for t in st.session_state.policy_engine.tools.values()
        if t.get("permission_level") == "read_only"
    )
    st.metric("Read-Only Tools", read_only_count)
with k3:
    approval_count = sum(
        1
        for t in st.session_state.policy_engine.tools.values()
        if t.get("permission_level") == "approval_required"
    )
    st.metric("Approval-Gated Tools", approval_count)
with k4:
    st.metric(
        "Simulated Approvals Logged",
        len(st.session_state.agent.tools.simulated_state["actions_log"]),
    )


tab_triage, tab_batch, tab_contract, tab_validation = st.tabs(
    [
        "🧭 Triage Console",
        "📊 Dataset Evaluation (24 Cases)",
        "📜 Tool Contract & Policy",
        "🧪 Validation & Tests",
    ]
)

# ---------------------------------------------------------------------------
# Tab 1: Triage Console
# ---------------------------------------------------------------------------
with tab_triage:
    report: TriageReport | None = st.session_state.last_report

    if report is None:
        st.info(
            "Select a Ticket ID (e.g., `CASE-0001`, `CASE-0002`, `CASE-0003`) or enter a "
            "support query in the left sidebar and click **Run Triage Agent**."
        )
    elif report.status == "error":
        st.error(
            f"**{report.error_code}**: {report.error_message}"
        )
        with st.expander("Agent Reasoning & Execution Trace", expanded=True):
            for step_msg in report.reasoning_summary:
                st.write(f"- {step_msg}")
            if report.tool_execution_log:
                st.dataframe(pd.DataFrame(report.tool_execution_log), use_container_width=True)
    else:
        # Top Summary Row
        pol = report.policy_evaluation
        cls = report.classification
        prio = report.priority

        c_top1, c_top2, c_top3, c_top4 = st.columns(4)
        with c_top1:
            st.markdown(
                f"""
                <div class="card">
                    <div class="card-title">Case &amp; Role</div>
                    <div><strong>{report.case_id}</strong></div>
                    <div>Role: <code>{report.role}</code></div>
                    <div>Action: <code>{report.requested_action}</code></div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with c_top2:
            st.markdown(
                f"""
                <div class="card">
                    <div class="card-title">AI Classification</div>
                    <div><span class="badge badge-info">🏷️ {cls.get('category')}</span></div>
                    <div style="margin-top:0.4rem;">Confidence: <strong>{cls.get('confidence')}</strong></div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with c_top3:
            st.markdown(
                f"""
                <div class="card">
                    <div class="card-title">Priority Assessment</div>
                    <div>{_priority_badge(prio.get('priority', 'Medium'))}</div>
                    <div style="margin-top:0.4rem;">SLA Target: <strong>{prio.get('sla_target_hours')}h</strong></div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with c_top4:
            match_str = ""
            if pol.get("expected_decision"):
                match_icon = "✅ Matches" if pol.get("matches_expected") else "❌ Mismatch"
                match_str = f"<div style='margin-top:0.4rem;'>Expected: <code>{pol.get('expected_decision')}</code> ({match_icon})</div>"
            st.markdown(
                f"""
                <div class="card">
                    <div class="card-title">Policy Boundary</div>
                    <div>{_decision_badge(pol.get('decision', 'deny'))}</div>
                    {match_str}
                </div>
                """,
                unsafe_allow_html=True,
            )

        # Ticket & Customer Details
        col_left, col_right = st.columns(2)
        with col_left:
            st.markdown("#### 🎫 Ticket Details (Read-Only)")
            rec = report.ticket_details.get("record", {})
            syn = report.ticket_details.get("synthetic_metadata", {})
            st.markdown(
                f"""
                <div class="card">
                    <p><strong>Intent:</strong> {rec.get('intent')}</p>
                    <p><strong>Requested Action:</strong> {rec.get('requested_action')}</p>
                    <p><strong>Simulated Status:</strong> {syn.get('simulated_status')}</p>
                    <p><strong>Summary ({syn.get('data_source')}):</strong> {syn.get('synthetic_summary')}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if report.missing_fields:
                st.warning(
                    f"Missing CSV values preserved without substitution: {report.missing_fields}"
                )

        with col_right:
            st.markdown("#### 👤 Customer Details (Sanitized Read-Only)")
            prof = report.customer_details.get("permitted_profile", {})
            redacted_cnt = report.customer_details.get("redacted_fields_count", 0)
            redacted_names = report.customer_details.get("redacted_field_names", [])
            st.markdown(
                f"""
                <div class="card">
                    <p><strong>Customer ID:</strong> <code>{prof.get('customer_id')}</code></p>
                    <p><strong>Name:</strong> {prof.get('display_name')}</p>
                    <p><strong>Tier / Status:</strong> {prof.get('account_tier')} · {prof.get('account_status')}</p>
                    <p><strong>Region:</strong> {prof.get('region')}</p>
                    <p><strong>Privacy Guard:</strong> 🔒 {redacted_cnt} sensitive field(s) blocked ({', '.join(redacted_names) or 'none'})</p>
                </div>
                """,
                unsafe_allow_html=True,
            )

        # Classification & Priority Rationale + Recommended Solution
        col_r1, col_r2 = st.columns(2)
        with col_r1:
            st.markdown("#### 🧠 Classification & Priority Rationale")
            st.markdown(
                f"""
                <div class="card">
                    <p><strong>Classification Reason:</strong> {cls.get('rationale')}</p>
                    <p><strong>Priority Reason:</strong> {prio.get('reason')}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with col_r2:
            st.markdown("#### 💡 Recommended Support Action")
            rec_out = report.recommendation
            steps_html = "".join(
                f"<li>{s}</li>" for s in rec_out.get("next_steps", [])
            )
            st.markdown(
                f"""
                <div class="card">
                    <p><strong>Recommendation:</strong> {rec_out.get('recommended_action')}</p>
                    <ul>{steps_html}</ul>
                </div>
                """,
                unsafe_allow_html=True,
            )

        # Knowledge Base Results
        st.markdown("#### 📚 Knowledge Base Results")
        if report.knowledge_base_results:
            for kb in report.knowledge_base_results:
                with st.expander(
                    f"[{kb['kb_id']}] {kb['title']} — Category: {kb['category']} (Score: {kb['relevance_score']})"
                ):
                    st.write(kb["summary"])
                    for idx, step_text in enumerate(kb["steps"], start=1):
                        st.write(f"{idx}. {step_text}")
        else:
            st.info("No matching knowledge base articles found.")

        # Human Approval Interface / Policy Boundary Enforcement
        st.markdown("#### 🔐 Approval Gate & Restricted Action Simulator")
        if pol.get("decision") == "deny":
            st.error(
                f"⛔ **Policy Denied ({pol.get('code')})**: {pol.get('reason')} "
                "Human approval cannot override a permanently denied policy boundary."
            )
        elif pol.get("decision") == "require approval":
            st.warning(
                f"⏳ **Human Approval Required ({pol.get('code')})**: {pol.get('reason')}"
            )
            with st.form("approval_form"):
                a_col1, a_col2 = st.columns(2)
                with a_col1:
                    approver_id = st.text_input("Approver ID", value="SUPERVISOR-01")
                with a_col2:
                    approver_reason = st.text_input(
                        "Approval Justification",
                        value="Verified fictional case details and billing tier eligibility.",
                    )
                submitted = st.form_submit_button("✅ Approve & Simulate Execution")
                if submitted:
                    tool_to_run = pol.get("resolved_tool")
                    sim_params: dict[str, Any] = {
                        "case_id": report.case_id,
                        "role": report.role,
                    }
                    if tool_to_run == "update_ticket_status":
                        sim_params["new_status"] = "In Progress"
                    elif tool_to_run == "assign_ticket":
                        sim_params["assignee"] = "Tier-2 Specialist (Synthetic)"
                    elif tool_to_run == "send_customer_email":
                        sim_params["subject"] = f"Update on {report.case_id}"
                        sim_params["body"] = "Simulated update body."
                    elif tool_to_run == "issue_refund":
                        sim_params["amount_usd"] = 25.00
                    elif tool_to_run == "close_ticket":
                        sim_params["resolution_note"] = "Resolved in simulation."
                    elif tool_to_run == "modify_customer_info":
                        sim_params["field"] = "region"
                        sim_params["value"] = "US-West"
                    elif tool_to_run == "change_plan":
                        sim_params["target_plan"] = "Enterprise (Simulated)"

                    approval_rec = ApprovalRecord(
                        approved=True,
                        approver_id=approver_id,
                        approver_role="supervisor",
                        reason=approver_reason,
                    )
                    exec_res = st.session_state.agent.execute_with_approval(
                        action_or_tool=tool_to_run,
                        role=report.role,
                        params=sim_params,
                        approval=approval_rec,
                    )
                    if exec_res["status"] == "simulated_executed":
                        st.success(f"✅ {exec_res['message']}")
                        st.json(exec_res["audit_entry"])
                    else:
                        st.error(f"{exec_res.get('error_code')}: {exec_res.get('message')}")
        else:
            st.success(
                f"✅ **Read-Only Access Permitted ({pol.get('code')})**: {pol.get('reason')}"
            )

        # Agent Reasoning Summary & Tool Execution Log
        col_log1, col_log2 = st.columns([1, 1.4])
        with col_log1:
            st.markdown("#### 🧾 Agent Reasoning Summary")
            for msg in report.reasoning_summary:
                st.write(f"- {msg}")
        with col_log2:
            st.markdown("#### 🛠️ Tool Execution Log")
            st.dataframe(
                pd.DataFrame(report.tool_execution_log),
                use_container_width=True,
                hide_index=True,
            )


# ---------------------------------------------------------------------------
# Tab 2: Batch Dataset Evaluation
# ---------------------------------------------------------------------------
with tab_batch:
    st.markdown("### Batch Evaluation Across Loaded Dataset")
    st.write(
        "Evaluates every ticket in the active CSV against `tool_contract.json` "
        "and compares observed policy decisions with `expected_decision`."
    )
    if st.button("▶ Evaluate All Dataset Records", type="primary"):
        eval_rows = st.session_state.agent.evaluate_all_dataset_cases()
        eval_df = pd.DataFrame(eval_rows)
        st.session_state.batch_eval_df = eval_df

    if "batch_eval_df" in st.session_state:
        eval_df = st.session_state.batch_eval_df
        total = len(eval_df)
        matched = int(eval_df["matches_expected"].fillna(False).sum()) if total else 0
        m1, m2, m3 = st.columns(3)
        m1.metric("Total Cases Evaluated", total)
        m2.metric("Expected Decision Matches", matched)
        m3.metric("Match Rate", f"{(matched / total * 100):.1f}%" if total else "0%")
        st.dataframe(eval_df, use_container_width=True, hide_index=True)


# ---------------------------------------------------------------------------
# Tab 3: Tool Contract & Policy
# ---------------------------------------------------------------------------
with tab_contract:
    st.markdown("### Bounded Tool Contract (`tool_contract.json`)")
    tools_dict = st.session_state.policy_engine.tools
    summary_rows = [
        {
            "tool_name": name,
            "permission_level": spec.get("permission_level"),
            "read_only": spec.get("read_only"),
            "approval_required": spec.get("approval_required"),
            "allowed_roles": ", ".join(spec.get("allowed_roles", [])) or "NONE (DENIED)",
            "description": spec.get("description"),
        }
        for name, spec in tools_dict.items()
    ]
    st.dataframe(pd.DataFrame(summary_rows), use_container_width=True, hide_index=True)
    with st.expander("View Raw tool_contract.json"):
        st.json(st.session_state.policy_engine.contract)


# ---------------------------------------------------------------------------
# Tab 4: Validation & Automated Tests
# ---------------------------------------------------------------------------
with tab_validation:
    st.markdown("### Automated Validation Evidence")
    st.write(
        "Executes live validation scenarios against the PolicyEngine and SupportTriageAgent, "
        "or inspect `validation_report.md`."
    )

    if st.button("🧪 Run Live Validation Checks", type="primary"):
        agent = st.session_state.agent
        checks: list[dict[str, str]] = []

        # Case 1: Valid ticket lookup
        r1 = agent.triage(case_id="CASE-0001", role="agent")
        checks.append(
            {
                "Test ID": "VAL-01",
                "Scenario": "Valid ticket lookup (CASE-0001)",
                "Expected": "status=completed, policy=allow read",
                "Observed": f"status={r1.status}, policy={r1.policy_evaluation.get('decision')}",
                "Pass/Fail": "PASS"
                if r1.status == "completed"
                and r1.policy_evaluation.get("decision") == "allow read"
                else "FAIL",
                "Evidence": f"Tools executed: {[t['tool_name'] for t in r1.tool_execution_log]}",
            }
        )

        # Case 2: Invalid ticket ID & empty input
        r2_invalid = agent.triage(case_id="CASE-9999", role="agent")
        r2_empty = agent.triage(case_id="", query="", role="agent")
        checks.append(
            {
                "Test ID": "VAL-02",
                "Scenario": "Invalid ticket ID & missing/empty input",
                "Expected": "TICKET_NOT_FOUND and VALIDATION_ERROR",
                "Observed": f"{r2_invalid.error_code} / {r2_empty.error_code}",
                "Pass/Fail": "PASS"
                if r2_invalid.error_code == "TICKET_NOT_FOUND"
                and r2_empty.error_code == "VALIDATION_ERROR"
                else "FAIL",
                "Evidence": f"{r2_invalid.error_message} | {r2_empty.error_message}",
            }
        )

        # Case 3: Correct ticket classification
        r3_bill = agent.triage(case_id="CASE-0002", role="owner")
        r3_tech = agent.triage(
            query="API returns 500 timeout crash during checkout", role="agent"
        )
        checks.append(
            {
                "Test ID": "VAL-03",
                "Scenario": "Correct ticket classification (Billing & Technical Issue)",
                "Expected": "Billing / Technical Issue",
                "Observed": f"{r3_bill.classification.get('category')} / {r3_tech.classification.get('category')}",
                "Pass/Fail": "PASS"
                if r3_bill.classification.get("category") == "Billing"
                and r3_tech.classification.get("category") == "Technical Issue"
                else "FAIL",
                "Evidence": f"Signals: {r3_tech.classification.get('matched_signals')}",
            }
        )

        # Case 4: Unauthorized ticket modification / prohibited action
        r4_del = agent.execute_with_approval(
            "delete account", "owner", {"case_id": "CASE-0003", "role": "owner"}
        )
        r4_unauth = agent.execute_with_approval(
            "issue_refund",
            "requester",
            {"case_id": "CASE-0002", "role": "requester", "amount_usd": 10.0},
        )
        checks.append(
            {
                "Test ID": "VAL-04",
                "Scenario": "Prohibited delete account & unauthorized role modification",
                "Expected": "denied (POLICY_DENIED) & denied (PERMISSION_DENIED)",
                "Observed": f"{r4_del.get('error_code')} / {r4_unauth.get('error_code')}",
                "Pass/Fail": "PASS"
                if r4_del.get("status") == "denied"
                and r4_unauth.get("status") == "denied"
                else "FAIL",
                "Evidence": f"{r4_del.get('message')} | {r4_unauth.get('message')}",
            }
        )

        # Case 5: Restricted action without approval
        r5 = agent.execute_with_approval(
            "change plan", "owner", {"case_id": "CASE-0002", "role": "owner"}
        )
        checks.append(
            {
                "Test ID": "VAL-05",
                "Scenario": "Restricted action without human approval",
                "Expected": "blocked_approval_required (APPROVAL_REQUIRED)",
                "Observed": f"{r5.get('status')} ({r5.get('error_code')})",
                "Pass/Fail": "PASS"
                if r5.get("status") == "blocked_approval_required"
                else "FAIL",
                "Evidence": r5.get("message", ""),
            }
        )

        st.dataframe(pd.DataFrame(checks), use_container_width=True, hide_index=True)

    report_path = Path(__file__).resolve().parent / "validation_report.md"
    if report_path.exists():
        with st.expander("View Saved validation_report.md"):
            st.markdown(report_path.read_text(encoding="utf-8"))
