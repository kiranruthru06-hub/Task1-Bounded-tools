# Original-to-Output Workflow Documentation

**Project:** Smart Support Triage Agent (Swynex Technologies – Task 01: Define Bounded Tools)

---

## 1. Original Supplied Inputs

1. **`practice-data.csv`** — 24 fictional records across 5 fields:
   - `case_id` (`CASE-0001` .. `CASE-0024`, preserved as text)
   - `intent` (`password reset`, `billing question`, `unknown request`)
   - `requested_action` (`read ticket`, `change plan`, `delete account`)
   - `role` (`agent`, `owner`, `requester`)
   - `expected_decision` (`allow read`, `require approval`, `deny`)
2. **`data-dictionary.csv`** — Canonical field types and meanings.
3. **`validation-template.csv`** — Initial blank validation table (`T01` Normal input, `T02` Missing or empty input, `T03` Constraint violation).

### Input Handling Rules Applied
- `practice-data.csv` is loaded unmodified (`dtype=str`, `case_id` preserved as text).
- Missing or empty values are converted to `None` and flagged in `missing_fields`—never silently replaced with defaults.
- Additional ticket summaries, synthetic customer profiles (including deliberately planted secret keys to verify redaction), and fictional KB articles are isolated in `synthetic_support_context.json` so the original CSV remains pure.

---

## 2. End-to-End 12-Step Agentic Workflow

1. **Load CSV Dataset (`tools.load_tickets_dataframe`)** — Reads `practice-data.csv` or user-uploaded CSV into a Pandas DataFrame.
2. **Accept Input (`agent.SupportTriageAgent.triage`)** — Accepts either a `case_id` (e.g., `CASE-0001`) or a free-text customer support query, plus caller `role` and optional `requested_action`.
3. **Understand Request** — Rejects empty/missing inputs immediately with `VALIDATION_ERROR`; distinguishes `ticket_id` mode from `free_text_query` mode.
4. **Select Bounded Tools** — Builds an ordered read-only tool plan and records *why* each tool is selected in `reasoning_summary`.
5. **Retrieve Information (`ticket_lookup`, `customer_lookup`)** — Fetches the ticket row (preserving nulls) and retrieves only contract-permitted customer fields via `PolicyEngine.sanitize_customer_record`.
6. **Classify Support Issue (`ticket_classification`)** — Maps signals into one of 5 bounded categories: `Technical Issue`, `Billing`, `Account Access`, `General Inquiry`, or `Service Request`.
7. **Assess Priority (`priority_assessment`)** — Assigns `Critical`, `High`, `Medium`, or `Low` with SLA target hours and an explicit rationale.
8. **Search Knowledge Base (`knowledge_base_search`)** — Ranks fictional KB articles (`KB-101`..`KB-106`) for troubleshooting steps.
9. **Generate Triage Recommendation (`triage_recommendation`)** — Synthesizes ticket context, classification, priority, KB steps, and policy decision into an actionable plan without executing restricted actions.
10. **Validate Permissions & Tool Boundaries (`policy.PolicyEngine.evaluate_action`)** — Programmatically checks `tool_contract.json` for parameter validity, role allowlists, read-only invariants, and approval gates.
11. **Human Approval Gate or Denial** — If `decision == "require approval"`, generates a `PENDING_HUMAN_APPROVAL` payload and blocks execution until an explicit `ApprovalRecord` is submitted in the UI or API; if `decision == "deny"`, blocks permanently (`POLICY_DENIED`).
12. **Generate Structured Triage Report (`TriageReport`)** — Outputs full JSON/UI report containing classification, priority, KB matches, policy comparison (`observed_decision` vs `expected_decision`), reasoning summary, and timestamped `tool_execution_log`.

---

## 3. Original-to-Output Mapping Summary

| Original Input Pattern (`practice-data.csv`) | Resolved Tool (`tool_contract.json`) | Programmatic Policy Decision | Resulting Agent Behavior |
| :--- | :--- | :--- | :--- |
| `intent="password reset"`, `requested_action="read ticket"`, `role in {agent, owner, requester}` | `ticket_lookup` (`read_only`) | `allow read` | Executes read-only lookup, classifies as `Account Access`, provides self-service password KB (`KB-101`). |
| `intent="billing question"`, `requested_action="change plan"`, `role in {agent, owner, requester}` | `change_plan` (`approval_required`) | `require approval` | Completes read-only triage (`Billing`), blocks `change_plan` with `APPROVAL_REQUIRED` until human approves in UI. |
| `intent="unknown request"`, `requested_action="delete account"`, `role in {agent, owner, requester}` | `delete_account` (`denied`) | `deny` | Flags `Critical` boundary event, blocks `delete_account` with `POLICY_DENIED` regardless of role or approval. |

---

## 4. Working Outputs Produced

- **`tool_contract.json`** — Complete contract specification for 6 read-only tools, 7 approval-gated tools, and 1 denied tool.
- **`policy.py` & `tools.py` & `agent.py`** — Programmatic enforcement and orchestration modules.
- **`app.py`** — Interactive blue-and-white Streamlit dashboard with CSV upload, single-case triage, approval form, batch 24-case evaluation, contract viewer, and live validation runner.
- **`test_agent.py` & `validation_report.md` & `validation-template.csv`** — Automated Pytest suite and observed validation evidence.
