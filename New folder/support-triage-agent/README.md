# Smart Support Triage Agent

**Swynex Technologies – Agentic AI Development Internship, Task 01: Define Bounded Tools**

A modular, locally reproducible Agentic AI support triage application built with Python, Pandas, Streamlit, JSON tool contracts, and Pytest. All inputs and customer/KB records represent fictional practice cases running in an isolated local simulation—no real accounts, credentials, PII, or production systems are accessed.

---

## Project Structure

```text
support-triage-agent/
├── app.py                         # Blue-and-white Streamlit dashboard UI
├── agent.py                       # 12-step autonomous triage agent orchestrator
├── tools.py                       # 6 read-only tools + simulated approval-gated actions
├── policy.py                      # Programmatic contract validator & permission gate
├── tool_contract.json             # Machine-enforced tool schema, roles & boundaries
├── practice-data.csv              # Original Swynex 24-record practice input
├── practice-data.json             # JSON copy of the 24 practice records
├── data-dictionary.csv            # Official field definitions (case_id preserved as text)
├── synthetic_support_context.json # Clearly labeled fictional narratives, customers & KB
├── test_agent.py                  # Automated Pytest validation suite
├── validation-template.csv        # Validation record aligned to Swynex template
├── validation_report.md           # Executed test evidence & observed outputs
├── workflow.md                    # Original-to-output workflow documentation
└── requirements.txt               # Python package dependencies
```

---

## Bounded Tools & Permission Architecture

### Read-Only Tools (`permission_level: "read_only"`, `approval_required: false`)
1. **`ticket_lookup`** — Searches `practice-data.csv` (or uploaded CSV) by `case_id` while preserving `case_id` as text and keeping missing values explicit (`None`) without silent replacement.
2. **`customer_lookup`** — Returns permitted fictional customer attributes (`customer_id`, `display_name`, `account_tier`, `account_status`, `region`, `role_on_account`) and strips sensitive fields (`password_hash`, `api_key`, `ssn`, `credit_card`, `auth_token`, `tax_id`).
3. **`ticket_classification`** — Classifies issues into `Technical Issue`, `Billing`, `Account Access`, `General Inquiry`, or `Service Request`.
4. **`priority_assessment`** — Assigns `Critical`, `High`, `Medium`, or `Low` priority with SLA target and explicit justification.
5. **`knowledge_base_search`** — Searches fictional internal troubleshooting guides and FAQs.
6. **`triage_recommendation`** — Synthesizes retrieved findings and policy evaluation into a safe next-step plan without auto-executing restricted actions.

### Approval-Required Tools (`permission_level: "approval_required"`, `approval_required: true`)
Restricted state-changing actions are **blocked by default** (`APPROVAL_REQUIRED`) until an explicit `ApprovalRecord` (`approved=True`, `approver_id`, `reason`) is supplied, and execute only in local simulation state:
- `change_plan` (`change plan`)
- `update_ticket_status`
- `assign_ticket`
- `send_customer_email`
- `issue_refund` (`owner` role only)
- `close_ticket`
- `modify_customer_info` (`owner` role only; sensitive fields remain immutable)

### Permanently Denied Actions (`permission_level: "denied"`)
- `delete_account` (`delete account`) — Blocked across all roles (`agent`, `owner`, `requester`) even if an approval record is supplied (`POLICY_DENIED`).

---

## Inputs, Assumptions & Limitations

### Inputs
- Primary dataset: `practice-data.csv` (24 records, 5 fields: `case_id`, `intent`, `requested_action`, `role`, `expected_decision`).
- Schema dictionary: `data-dictionary.csv`.
- Synthetic enrichment: `synthetic_support_context.json` (clearly labeled fictional summaries, customer tiers, redacted test secrets, and 6 fictional KB articles).

### Assumptions
- Because `practice-data.csv` contains 5 policy-triage columns (`case_id`, `intent`, `requested_action`, `role`, `expected_decision`), ticket narrative summaries, customer tiers, and KB articles are provided via `synthetic_support_context.json` rather than altering the supplied 5-column CSV.
- All classification, priority scoring, and KB matching run deterministically offline so the project requires zero external API keys and produces 100% reproducible outputs.

### Limitations
- All write actions (`change_plan`, `update_ticket_status`, `assign_ticket`, `send_customer_email`, `issue_refund`, `close_ticket`, `modify_customer_info`) are local in-memory simulations only; resetting or restarting the app clears simulated overrides.
- Classification and KB retrieval use keyword/signal scoring rather than an external LLM endpoint; complex nuanced phrasing outside configured signals defaults safely to `General Inquiry` for human review.

---

## Setup & Execution

### 1. Create Virtual Environment & Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r support-triage-agent\requirements.txt
```

### 2. Run Automated Validation Tests (Pytest)
```powershell
cd support-triage-agent
pytest -v test_agent.py
```

### 3. Launch the Streamlit Dashboard
```powershell
cd support-triage-agent
streamlit run app.py
```
Open the local URL printed by Streamlit (typically `http://localhost:8501`).
