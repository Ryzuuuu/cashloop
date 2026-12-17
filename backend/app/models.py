"""ERP-style document model for the Order-to-Cash cycle.

Mirrors the document flow of a sales module in an ERP system:
sales order -> outbound delivery -> billing document -> incoming payment,
with returns and credit memos on the reverse path. Exception cases and an
append-only audit trail sit on top for the analyst workflow.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    select,
)
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship, selectinload

from app.core import Base

Money = Numeric(14, 2)


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    region: Mapped[str] = mapped_column(String(32))
    credit_limit: Mapped[Decimal] = mapped_column(Money)
    payment_terms_days: Mapped[int] = mapped_column(Integer)

    orders: Mapped[list[SalesOrder]] = relationship(back_populates="customer")


class Product(Base):
    __tablename__ = "products"

    sku: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(48))
    list_price: Mapped[Decimal] = mapped_column(Money)


class SalesOrder(Base):
    __tablename__ = "sales_orders"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    requested_date: Mapped[date] = mapped_column(Date)
    channel: Mapped[str] = mapped_column(String(24))

    customer: Mapped[Customer] = relationship(back_populates="orders")
    lines: Mapped[list[OrderLine]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="OrderLine.line_no"
    )
    deliveries: Mapped[list[Delivery]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )
    invoices: Mapped[list[Invoice]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="Invoice.issued_at"
    )
    returns: Mapped[list[ReturnOrder]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )

    @property
    def net_value(self) -> Decimal:
        return sum((line.net_value for line in self.lines), Decimal("0.00"))


class OrderLine(Base):
    __tablename__ = "order_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("sales_orders.id"), index=True)
    line_no: Mapped[int] = mapped_column(Integer)
    sku: Mapped[str] = mapped_column(ForeignKey("products.sku"))
    qty: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Money)

    order: Mapped[SalesOrder] = relationship(back_populates="lines")

    @property
    def net_value(self) -> Decimal:
        return self.unit_price * self.qty


class Delivery(Base):
    __tablename__ = "deliveries"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("sales_orders.id"), index=True)
    shipped_at: Mapped[datetime] = mapped_column(DateTime)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    carrier: Mapped[str] = mapped_column(String(32))

    order: Mapped[SalesOrder] = relationship(back_populates="deliveries")
    lines: Mapped[list[DeliveryLine]] = relationship(
        back_populates="delivery", cascade="all, delete-orphan"
    )


class DeliveryLine(Base):
    __tablename__ = "delivery_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    delivery_id: Mapped[str] = mapped_column(ForeignKey("deliveries.id"), index=True)
    sku: Mapped[str] = mapped_column(ForeignKey("products.sku"))
    qty: Mapped[int] = mapped_column(Integer)

    delivery: Mapped[Delivery] = relationship(back_populates="lines")


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("sales_orders.id"), index=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime)
    due_date: Mapped[date] = mapped_column(Date)

    order: Mapped[SalesOrder] = relationship(back_populates="invoices")
    lines: Mapped[list[InvoiceLine]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan"
    )
    payments: Mapped[list[Payment]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="Payment.received_at"
    )

    @property
    def amount(self) -> Decimal:
        return sum((line.unit_price * line.qty for line in self.lines), Decimal("0.00"))

    @property
    def paid(self) -> Decimal:
        return sum((p.amount for p in self.payments), Decimal("0.00"))

    @property
    def open_amount(self) -> Decimal:
        return max(self.amount - self.paid, Decimal("0.00"))


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    sku: Mapped[str] = mapped_column(ForeignKey("products.sku"))
    qty: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Money)

    invoice: Mapped[Invoice] = relationship(back_populates="lines")


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime)
    amount: Mapped[Decimal] = mapped_column(Money)
    method: Mapped[str] = mapped_column(String(16))

    invoice: Mapped[Invoice] = relationship(back_populates="payments")


class ReturnOrder(Base):
    __tablename__ = "returns"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("sales_orders.id"), index=True)
    sku: Mapped[str] = mapped_column(ForeignKey("products.sku"))
    qty: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    credit_memo_amount: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    credit_memo_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    order: Mapped[SalesOrder] = relationship(back_populates="returns")


class ExceptionCase(Base):
    """A detected break in the Order-to-Cash flow, worked by an analyst."""

    __tablename__ = "exception_cases"
    __table_args__ = (UniqueConstraint("rule_code", "document_id", name="uq_case_rule_doc"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_code: Mapped[str] = mapped_column(String(48), index=True)
    stage: Mapped[str] = mapped_column(String(24), index=True)
    severity: Mapped[str] = mapped_column(String(12), index=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("sales_orders.id"), index=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    document_id: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(160))
    detail: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    financial_impact: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    triage: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    audit: Mapped[list[AuditEvent]] = relationship(
        back_populates="case", cascade="all, delete-orphan", order_by="AuditEvent.at"
    )


class AuditEvent(Base):
    """Append-only record of every action taken on a case, by a person or the system."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("exception_cases.id"), index=True)
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(32))
    at: Mapped[datetime] = mapped_column(DateTime)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    case: Mapped[ExceptionCase] = relationship(back_populates="audit")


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
