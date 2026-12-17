# Business Requirements Document: Order-to-Cash Exception Management

| | |
|---|---|
| Project | Cashloop |
| Process | Order-to-Cash (OTC) |
| Version | 1.0 |
| Status | Implemented, see the [UAT script](UAT.md) |

## 1. Business problem

Money leaks out of Order-to-Cash in the gaps between documents. An invoice bills more than was shipped,
a price does not match the order, an invoice is posted twice, a shipment is never billed, or a return
never gets its credit memo. Each one is small, but they add up to delayed cash, customer disputes and
write-offs. Today an analyst finds them by comparing reports by hand, late and incompletely.

## 2. Objectives

| # | Objective | How it is measured |
|---|---|---|
| O1 | Detect document mismatches automatically, every day | All 9 controls run on every refresh; no manual report comparison |
| O2 | Show the money at risk, ranked | Each exception carries a financial impact and a severity |
| O3 | Shorten time to a decision | An analyst sees evidence, root cause and a proposed action on one screen |
| O4 | Keep humans in charge of money | No credit memo, re-bill or credit hold happens without a named approver |
| O5 | Show where the process itself is slow | Process map, conformance rate and the slowest step by region |

## 3. Scope

**In scope:** sales orders, credit exposure, deliveries, invoices, payments, returns and credit memos;
exception detection, triage, approval and audit; OTC KPIs; process mining.

**Out of scope:** posting changes back to the ERP, procurement, inventory planning, tax, user roles and
sign-in, notifications.

## 4. Stakeholders

| Role | Interest |
|---|---|
| Billing analyst | Fix billing errors before the customer sees them |
| Credit and collections | Overdue cash, short payments, customers over their limit |
| Warehouse and logistics | Shipments that are late or never billed |
| Finance controller | Money at risk, approval of anything that moves money, audit trail |
| IT business systems analyst | Requirements, process flows, data quality |

## 5. As-is process (swimlanes)

Each lane is a team. Red boxes are where Cashloop's controls catch a break in the flow.

```mermaid
flowchart LR
  subgraph Sales
    A[Customer places order] --> B[Create sales order]
  end
  subgraph Credit
    B --> C{Within credit limit?}
    C -- no --> X1[CREDIT_LIMIT_BREACH]
  end
  subgraph Warehouse
    C -- yes --> D[Pick, pack, goods issue]
    D --> E[Ship and deliver]
  end
  subgraph Billing
    E --> F[Create invoice]
    F --> X2[BILLED_QTY_EXCEEDS_DELIVERED<br/>PRICE_VARIANCE<br/>DUPLICATE_INVOICE<br/>INVOICE_BEFORE_GOODS_ISSUE]
    E -. not billed in 5 days .-> X3[DELIVERED_NOT_BILLED]
  end
  subgraph Collections
    F --> G[Customer pays]
    G --> X4[SHORT_PAYMENT]
    F -. unpaid 30 days past due .-> X5[OVERDUE_RECEIVABLE]
  end
  subgraph Returns
    E --> R[Return received]
    R -. no credit memo in 7 days .-> X6[RETURN_WITHOUT_CREDIT_MEMO]
  end
  classDef ctl fill:#fde2dd,stroke:#c2410c,color:#7c2d12
  class X1,X2,X3,X4,X5,X6 ctl
```

## 6. To-be exception workflow

```mermaid
flowchart LR
  subgraph System
    S1[Run 9 controls] --> S2[Open case with evidence,<br/>impact and severity]
    S2 --> S3[AI triage proposes root cause<br/>and action from a fixed list]
    S3 --> S4{Policy guard}
  end
  subgraph Analyst
    S4 -- low risk --> H1[Review and decide]
    S4 -- needs approval --> H2[Named person approves<br/>or dismisses with reason]
  end
  subgraph Audit
    H1 --> L[Every step logged]
    H2 --> L
  end
```

## 7. Functional requirements

| ID | Requirement | Priority |
|---|---|---|
| FR-01 | The system shall flag any invoice line whose billed quantity is greater than the quantity delivered for the same order and SKU (three-way match). | Must |
| FR-02 | The system shall flag any invoice line whose unit price differs from the agreed sales order price by more than 0.5%. | Must |
| FR-03 | The system shall flag a second invoice on the same sales order whose lines, quantities and prices are identical to an earlier invoice. | Must |
| FR-04 | The system shall flag any invoice dated before the first goods issue (shipment) for its order. | Must |
| FR-05 | The system shall flag any order shipped more than 5 days ago that has no invoice. | Must |
| FR-06 | The system shall flag any invoice where cash received is less than the invoiced amount by more than $1.00 after the customer has paid. | Must |
| FR-07 | The system shall flag any unpaid invoice more than 30 days past its due date. | Must |
| FR-08 | The system shall flag any customer whose open receivables exceed their approved credit limit. | Must |
| FR-09 | The system shall flag any return older than 7 days that has no credit memo. | Must |
| FR-10 | Each exception shall record evidence, financial impact and a severity: critical from $250,000, high from $50,000, medium from $5,000, otherwise low. | Must |
| FR-11 | Running detection twice shall not create duplicate cases, and a case whose condition disappears shall close itself. | Must |
| FR-12 | Triage shall propose a root cause and one action from a fixed list of 9 actions allowed for that control. | Must |
| FR-13 | A person shall approve when the impact is $25,000 or more, the action moves money or changes a customer's status, the action is outside the playbook, or confidence is below 60%. | Must |
| FR-14 | An action cannot be approved before triage, and a case cannot be dismissed without a written reason. | Must |
| FR-15 | Every detection, triage, approval and dismissal shall be logged with who and when. | Must |
| FR-16 | If the AI service fails, triage shall fall back to the rule-based playbook. | Should |
| FR-17 | The system shall show DSO, AR aging, on-time delivery, perfect order rate and invoice accuracy. | Should |
| FR-18 | The system shall mine the process from document timestamps and show variants, conformance and the slowest step by region. | Could |

## 8. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-01 | Money is stored and calculated as exact decimals, never floating point. |
| NFR-02 | The same data always produces the same results, so findings can be reproduced. |
| NFR-03 | Pages load in under 2 seconds for 600 orders. |
| NFR-04 | The API documents itself (OpenAPI) and has automated tests that run on every change. |

## 9. KPI definitions

| KPI | Definition |
|---|---|
| DSO | Open AR divided by billing in the last 90 days, times 90 |
| AR aging | Open AR in buckets: current, 1 to 30, 31 to 60, 61 to 90, over 90 days past due |
| On-time delivery | Deliveries on or before the requested date, as a share of all deliveries |
| Perfect order rate | Orders delivered on time, with no open exception, and paid |
| Invoice accuracy | Invoices with no open billing-error case (FR-01 to FR-03), as a share of all invoices |

## 10. Assumptions and constraints

- Data is a realistic synthetic extract shaped like an ERP sales module; see the [ERP mapping](ERP_MAPPING.md).
- Cashloop recommends actions; it does not post them back to the ERP.
- Thresholds (5, 7 and 30 days, 0.5%, $1.00, $25,000) are configurable business decisions, not technical ones.

## 11. Acceptance

Each functional requirement has at least one test case in the [UAT script](UAT.md).
