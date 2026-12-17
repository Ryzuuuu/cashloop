from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.core import Settings
from app.models import (
    Customer,
    Delivery,
    DeliveryLine,
    Invoice,
    InvoiceLine,
    Ledger,
    OrderLine,
    Payment,
    ReturnOrder,
    SalesOrder,
)
from app.seed import generate_dataset

AS_OF = date(2026, 12, 17)


@pytest.fixture(scope="session")
def demo_ledger() -> Ledger:
    ds = generate_dataset(seed=42, order_count=600, as_of=AS_OF)
    return Ledger(ds.orders, {c.id: c for c in ds.customers}, AS_OF)


def make_customer(limit: str = "1000000", terms: int = 30) -> Customer:
    return Customer(
        id="C-1",
        name="Acme",
        region="APAC",
        credit_limit=Decimal(limit),
        payment_terms_days=terms,
    )


class OrderBuilder:
    """Builds one clean, fully paid order that tests can then break on purpose."""

    def __init__(self, customer: Customer, created: datetime, qty: int = 10, price: str = "100"):
        self.customer = customer
        self.order = SalesOrder(
            id="SO-1",
            customer_id=customer.id,
            created_at=created,
            requested_date=(created + timedelta(days=10)).date(),
            channel="Direct",
        )
        self.order.customer = customer
        self.order.lines.append(
            OrderLine(line_no=10, sku="SKU-A", qty=qty, unit_price=Decimal(price))
        )

    def ship(self, days: int = 2, qty: int | None = None, delivered_after: int | None = 2):
        shipped = self.order.created_at + timedelta(days=days)
        d = Delivery(
            id="DL-1",
            shipped_at=shipped,
            delivered_at=shipped + timedelta(days=delivered_after)
            if delivered_after is not None
            else None,
            carrier="DHL",
        )
        line = self.order.lines[0]
        d.lines.append(DeliveryLine(sku=line.sku, qty=line.qty if qty is None else qty))
        self.order.deliveries.append(d)
        return self

    def invoice(
        self,
        inv_id: str = "INV-1",
        days: int = 3,
        qty: int | None = None,
        price: str | None = None,
    ):
        issued = self.order.created_at + timedelta(days=days)
        inv = Invoice(
            id=inv_id,
            issued_at=issued,
            due_date=issued.date() + timedelta(days=self.customer.payment_terms_days),
        )
        line = self.order.lines[0]
        inv.lines.append(
            InvoiceLine(
                sku=line.sku,
                qty=line.qty if qty is None else qty,
                unit_price=line.unit_price if price is None else Decimal(price),
            )
        )
        self.order.invoices.append(inv)
        return self

    def pay(self, amount: str | None = None, days_after_invoice: int = 20, inv_index: int = 0):
        inv = self.order.invoices[inv_index]
        inv.payments.append(
            Payment(
                id=f"PAY-{inv.id}",
                received_at=inv.issued_at + timedelta(days=days_after_invoice),
                amount=inv.amount if amount is None else Decimal(amount),
                method="Wire",
            )
        )
        return self

    def return_goods(self, qty: int = 1, days_after: int = 10, credited: bool = True):
        created = self.order.created_at + timedelta(days=days_after)
        r = ReturnOrder(
            id="RT-1",
            sku="SKU-A",
            qty=qty,
            reason="DOA",
            created_at=created,
            credit_memo_amount=self.order.lines[0].unit_price * qty if credited else None,
            credit_memo_at=created + timedelta(days=2) if credited else None,
        )
        self.order.returns.append(r)
        return self

    def ledger(self, as_of: date = AS_OF) -> Ledger:
        return Ledger([self.order], {self.customer.id: self.customer}, as_of)


@pytest.fixture
def builder():
    def _make(days_ago: int = 60, **kwargs) -> OrderBuilder:
        created = datetime.combine(AS_OF - timedelta(days=days_ago), datetime.min.time())
        created = created.replace(hour=9)
        return OrderBuilder(make_customer(**kwargs), created)

    return _make


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        as_of=AS_OF,
        order_count=250,
        gemini_api_key=None,
    )
    with TestClient(create_app(settings)) as c:
        yield c
