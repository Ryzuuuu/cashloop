# ERP Mapping

Cashloop's tables follow the document flow of an ERP sales module. This page maps each one to the
standard SAP S/4HANA Sales and Distribution (SD) and Finance objects, so the same controls could run on
a real extract. It is a conceptual mapping for analysis, not an integration.

| Cashloop table | Key fields | SAP object | Typical SAP tables |
|---|---|---|---|
| `Customer` | id, name, region, credit_limit, payment_terms_days | Business partner (customer), credit management | KNA1, KNVV, UKMBP_CMS_SGM |
| `Product` | sku, name, category, list_price | Material master | MARA, MAKT |
| `SalesOrder` | id, customer_id, created_at, requested_date, channel | Sales order header | VBAK |
| `OrderLine` | order_id, line_no, sku, qty, unit_price | Sales order item and pricing | VBAP, PRCD_ELEMENTS |
| `Delivery` | id, order_id, shipped_at, delivered_at, carrier | Outbound delivery header, goods issue | LIKP |
| `DeliveryLine` | delivery_id, sku, qty | Outbound delivery item | LIPS |
| `Invoice` | id, order_id, issued_at, due_date | Billing document header | VBRK |
| `InvoiceLine` | invoice_id, sku, qty, unit_price | Billing document item | VBRP |
| `Payment` | invoice_id, received_at, amount, method | Incoming payment, cleared customer item | BSAD (cleared), BSID (open), ACDOCA |
| `ReturnOrder` | order_id, sku, qty, reason, credit_memo_amount, credit_memo_at | Returns order and credit memo | VBAK (returns type), VBRK (credit memo) |
| Document links | order to delivery to invoice | Document flow | VBFA |

## Where each control would read in SAP

| Control | Compares |
|---|---|
| Billed quantity exceeds delivered | VBRP quantity against LIPS quantity for the same order item |
| Price variance | VBRP net price against VBAP and PRCD_ELEMENTS order price |
| Duplicate invoice | Two VBRK documents on one order (VBFA) with identical VBRP lines |
| Invoice before goods issue | VBRK billing date against the LIKP goods issue date |
| Shipped but not billed | LIKP with goods issue and no follow-on billing document in VBFA |
| Short payment | Cleared amount in BSAD against the VBRK net value |
| Overdue receivable | Open items in BSID past their net due date |
| Credit limit breach | Open receivables against the limit in credit management |
| Return without credit memo | Returns order with no credit memo in VBFA after 7 days |
