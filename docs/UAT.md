# User Acceptance Test Script

Run against the live app at https://cashloop-o2c.vercel.app. Each case traces to a requirement in the
[BRD](BRD.md) and to the automated test that guards it, so the business check and the code check agree.

**Tester:** ______________ &nbsp; **Date:** ______________ &nbsp; **Build:** commit on `main`

| ID | Req | Scenario and steps | Expected result | Automated test | Pass / Fail |
|---|---|---|---|---|---|
| UAT-01 | FR-01 | Exceptions, filter rule "Billed quantity exceeds delivered quantity", open a case | Evidence shows billed qty greater than delivered qty for the same order and SKU | `test_billing_more_than_delivered_is_flagged` | |
| UAT-02 | FR-02 | Filter "Invoice price differs from order price", open a case | Invoice and order price differ by more than 0.5%; differences within 0.5% never appear | `test_price_outside_tolerance_is_flagged`, `test_price_within_tolerance_is_ignored` | |
| UAT-03 | FR-03 | Filter "Duplicate invoice", open a case, then Document flow for its order | Two invoices with identical lines; only the second is flagged, graded high or above | `test_duplicate_invoice_is_flagged_once_and_graded_high` | |
| UAT-04 | FR-04 | Filter "Invoice issued before goods were shipped" | Invoice date is earlier than the first goods issue; same-day billing after shipment is not flagged | `test_invoice_before_shipment_is_flagged`, `test_same_day_billing_after_shipment_is_fine` | |
| UAT-05 | FR-05 | Filter "Shipped but not billed" | Shipment is more than 5 days old with no invoice | `test_unbilled_shipment_respects_grace_period` | |
| UAT-06 | FR-06 | Filter "Customer short-paid an invoice" | Received is less than invoiced by more than $1.00 | `test_every_rule_fires_on_the_demo_ledger` | |
| UAT-07 | FR-07 | Filter "Receivable overdue" | Invoice is unpaid and more than 30 days past due | `test_overdue_only_after_alert_window` | |
| UAT-08 | FR-08 | Filter "Customer exposure above credit limit" | Open receivables exceed the approved limit; utilisation shown | `test_credit_limit_breach` | |
| UAT-09 | FR-09 | Filter "Return without credit memo" | Return is older than 7 days and has no credit memo | `test_return_without_credit_memo` | |
| UAT-10 | FR-10 | Sort the exception list | Most severe first; a case of $250,000 or more is critical | `test_results_are_sorted_most_severe_first`, `test_severity_respects_floor` | |
| UAT-11 | FR-11 | Note the open case count, refresh detection, compare | Count unchanged, no duplicates | `test_detection_is_idempotent`, `test_detection_rerun_reports_no_changes` | |
| UAT-12 | FR-12 | Open any case, click Run AI triage | Root cause, one action from the allowed list, confidence and signals appear | `test_every_rule_has_allowed_actions_and_playbook_stays_inside_them` | |
| UAT-13 | FR-13 | Triage a case over $25,000 | "Human approval required" with the reason listed | `test_high_value_needs_approval_whatever_the_action` | |
| UAT-14 | FR-13 | Triage a short payment whose order also has a billing error | Proposes a credit memo, not chasing the customer, and asks for approval | `test_short_payment_from_billing_error_is_not_chased`, `test_money_moving_action_always_needs_approval` | |
| UAT-15 | FR-14 | Try Approve before triage; try Dismiss with an empty note | Both are blocked with a clear message | `test_cannot_approve_without_triage`, `test_resolve_needs_a_real_person_and_a_reason_to_dismiss` | |
| UAT-16 | FR-15 | Triage then approve a case with your name | Audit trail shows detected, triaged and approved, with names and times | `test_triage_then_approve_writes_audit_trail` | |
| UAT-17 | FR-16 | Triage while the AI service is unavailable | Triage still returns, labelled as the playbook fallback | `test_reasoner_failure_falls_back_to_playbook` | |
| UAT-18 | FR-17 | Overview page | DSO, AR aging, on-time delivery, perfect order rate and invoice accuracy shown; aging buckets sum to open AR | `test_aging_buckets_always_sum_to_open_receivables` | |
| UAT-19 | FR-18 | Process mining page | Variants, conformance rate and the slowest step by region shown | `test_mining_the_demo_ledger`, `test_happy_paths_conform` | |
| UAT-20 | NFR-01 | Compare a case's impact with the sum of its evidence | Matches to the cent | `test_total_matches_exact_decimal_sum` | |

## Sign-off

| Role | Name | Decision | Date |
|---|---|---|---|
| Business owner (Finance) | | Accept / Reject | |
| Business systems analyst | | Accept / Reject | |
