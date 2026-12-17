"""A read-only, fully loaded view of the ledger that rules and analytics work on.

Loading everything once with eager relationships keeps rule code free of
database access, which makes every rule a pure function that is easy to test.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Customer, Delivery, Invoice, SalesOrder


@dataclass(frozen=True)
class Ledger:
    orders: list[SalesOrder]
    customers: dict[str, Customer]
    as_of: date


def load_ledger(session: Session, as_of: date) -> Ledger:
    orders = list(
        session.scalars(
            select(SalesOrder)
            .options(
                selectinload(SalesOrder.lines),
                selectinload(SalesOrder.deliveries).selectinload(Delivery.lines),
                selectinload(SalesOrder.invoices).selectinload(Invoice.lines),
                selectinload(SalesOrder.invoices).selectinload(Invoice.payments),
                selectinload(SalesOrder.returns),
                selectinload(SalesOrder.customer),
            )
            .order_by(SalesOrder.created_at)
        )
    )
    customers = {c.id: c for c in session.scalars(select(Customer))}
    return Ledger(orders=orders, customers=customers, as_of=as_of)


def invoice_signature(inv: Invoice) -> tuple:
    """Lines, quantities and prices of an invoice, used to spot duplicates."""
    return tuple(sorted((line.sku, line.qty, line.unit_price) for line in inv.lines))


def original_invoices(order: SalesOrder) -> list[Invoice]:
    """Invoices on an order, minus later exact copies of an earlier one."""
    seen: set[tuple] = set()
    keep = []
    for inv in order.invoices:
        sig = invoice_signature(inv)
        if sig not in seen:
            seen.add(sig)
            keep.append(inv)
    return keep
