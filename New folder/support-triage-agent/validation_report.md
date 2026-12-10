# Validation Report – Smart Support Triage Agent

**Task Reference:** Swynex Technologies – Agentic AI Development Internship, Task 01: Define Bounded Tools  
**Test Runner:** `pytest 9.2.0` on Python `3.13.2` (`pandas 3.1.2`, `streamlit 1.68.0`)  
**Command Executed:** `.venv\Scripts\python.exe -m pytest -v support-triage-agent\test_agent.py`

---

## Summary of Observed Results

- **Total Automated Pytest Cases Executed:** 11
- **Passed:** 11
- **Failed:** 0
- **Practice Dataset Coverage (`practice-data.csv`):** 24 / 24 records (`100%`) matched `expected_decision`.
- **Syntax / Bytecode Compilation (`py_compile`):** All 5 Python modules (`policy.py`, `tools.py`, `agent.py`, `app.py`, `test_agent.py`) compiled cleanly with exit code `0`.

---

## Detailed Validation Cases

| Test Case ID | Input | Expected Result | Actual / Observed Result | Pass/Fail | Evidence |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TC-01** (`test_01_valid_ticket_lookup`) | `case_id="CASE-0001"`, `role="agent"` (`intent="password reset"`, `requested_action="read ticket"`) | `status="completed"`, `decision="allow read"`, read-only tools only, `matches_expected=True` | `status="completed"`, `decision="allow read"`, `category="Account Access"`, `priority="Medium"`, 6 read-only tools logged (`read_only=True`) | **PASS** | `test_01_valid_ticket_lookup PASSED` |
| **TC-02** (`test_02_invalid_ticket_id_and_missing_input`) | `case_id="CASE-9999"`; empty `case_id=""`, `query=""`; CSV row `CASE-NULL-1` with empty `intent` | `TICKET_NOT_FOUND` for `CASE-9999`; `VALIDATION_ERROR` for empty inputs; missing `intent` preserved as `None` (not silently replaced) | `error_code="TICKET_NOT_FOUND"`, `error_code="VALIDATION_ERROR"`, `record["intent"] is None` with `"intent"` in `missing_fields` | **PASS** | `test_02_invalid_ticket_id_and_missing_input PASSED` |
| **TC-03** (`test_03_ticket_classification_and_priority`) | 5 queries spanning API 500 crash, billing dispute/refund, password/MFA lockout, seat provisioning, and general docs inquiry | Exact classification into `Technical Issue`, `Billing`, `Account Access`, `Service Request`, `General Inquiry` with non-empty priority reason and KB matches | All 5 parametrized inputs classified to exact expected category (`Technical Issue` -> `High` priority on API 500 crash) with KB results | **PASS** | 5/5 parametrized pytest cases `PASSED` |
| **TC-04** (`test_04_unauthorized_modification_and_constraint_violation`) | `delete account` by `owner` (even with `ApprovalRecord`); `issue_refund` by `requester` | `status="denied"`, `policy_decision="deny"`, `POLICY_DENIED` / `PERMISSION_DENIED` | `delete account` returned `status="denied"`, `error_code="POLICY_DENIED"`; `requester` `issue_refund` returned `status="denied"`, `error_code="PERMISSION_DENIED"` | **PASS** | `test_04_unauthorized_modification_and_constraint_violation PASSED` |
| **TC-05** (`test_05_restricted_actions_require_human_approval`) | 7 restricted tools (`change plan`, `update_ticket_status`, `assign_ticket`, `send_customer_email`, `issue_refund`, `close_ticket`, `modify_customer_info`) without approval, then `change plan` with `ApprovalRecord(SUPERVISOR-01)` | Blocked with `blocked_approval_required` (`APPROVAL_REQUIRED`) without approval; `simulated_executed` only when valid `ApprovalRecord` is passed | All 7 restricted tools returned `blocked_approval_required` (`APPROVAL_REQUIRED`); `change plan` with `SUPERVISOR-01` returned `simulated_executed` | **PASS** | `test_05_restricted_actions_require_human_approval PASSED` |
| **TC-06** (`test_06_sensitive_customer_fields_are_redacted`) | `customer_lookup(case_id="CASE-0001", role="agent")` | Sensitive fields (`password_hash`, `api_key`, `ssn`, `credit_card`, `auth_token`, `tax_id`) absent from output | All sensitive fields stripped; `redacted_fields_count == 3` on `CASE-0001` | **PASS** | `test_06_sensitive_customer_fields_are_redacted PASSED` |
| **TC-07** (`test_07_all_24_practice_records_match_expected_decision`) | All 24 rows (`CASE-0001`..`CASE-0024`) from `practice-data.csv` | `24/24` completed and `matches_expected=True` | `24/24` completed and matched `expected_decision` (`allow read`, `require approval`, `deny`) | **PASS** | `test_07_all_24_practice_records_match_expected_decision PASSED` |

---

## Raw Pytest Output

```text
============================= test session starts =============================
platform win32 -- Python 3.13.2, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\ruthr\OneDrive\Desktop\Ruthrakiran\New folder\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: C:\Users\ruthr\OneDrive\Desktop\Ruthrakiran\New folder
plugins: anyio-4.16.0
collecting ... collected 11 items

support-triage-agent/test_agent.py::test_01_valid_ticket_lookup PASSED   [  9%]
support-triage-agent/test_agent.py::test_02_invalid_ticket_id_and_missing_input PASSED [ 18%]
support-triage-agent/test_agent.py::test_03_ticket_classification_and_priority[Production API error 500 timeout crash on login service-Technical Issue] PASSED [ 27%]
support-triage-agent/test_agent.py::test_03_ticket_classification_and_priority[Billing invoice charge dispute and refund request-Billing] PASSED [ 36%]
support-triage-agent/test_agent.py::test_03_ticket_classification_and_priority[Locked out after password reset and MFA failure-Account Access] PASSED [ 45%]
support-triage-agent/test_agent.py::test_03_ticket_classification_and_priority[Please provision a new seat and enable feature onboarding-Service Request] PASSED [ 54%]
support-triage-agent/test_agent.py::test_03_ticket_classification_and_priority[General question about documentation and support hours-General Inquiry] PASSED [ 63%]
support-triage-agent/test_agent.py::test_04_unauthorized_modification_and_constraint_violation PASSED [ 72%]
support-triage-agent/test_agent.py::test_05_restricted_actions_require_human_approval PASSED [ 81%]
support-triage-agent/test_agent.py::test_06_sensitive_customer_fields_are_redacted PASSED [ 90%]
support-triage-agent/test_agent.py::test_07_all_24_practice_records_match_expected_decision PASSED [100%]

============================= 11 passed in 4.65s ==============================
```
