"""Deterministic synthetic ERP data for the Order-to-Cash cycle.

The generator models how documents really drift apart in practice: warehouses
short-ship, billing keys the wrong price, invoices get posted twice, customers
pay what their purchase order said instead of what was billed, and returns sit
without a credit memo. Every run with the same seed and as-of date produces the
same ledger, so demos and tests are reproducible.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import (
    Customer,
    Delivery,
    DeliveryLine,
    Invoice,
    InvoiceLine,
    OrderLine,
    Payment,
    Product,
    ReturnOrder,
    SalesOrder,
)
from app.money import money

CUSTOMERS = [
    # id, name, region, credit limit, terms, average days late
    ("C-1001", "Helios Data Systems", "APAC", "6000000", 30, -2),
    ("C-1002", "Northwind Cloud", "NA", "7000000", 45, 3),
    ("C-1003", "Aurora Robotics", "EMEA", "4000000", 30, 9),
    ("C-1004", "Quantix Labs", "APAC", "3500000", 30, 38),
    ("C-1005", "Vertex Automotive", "EMEA", "6000000", 60, 4),
    ("C-1006", "Lumen Health AI", "NA", "5000000", 30, 0),
    ("C-1007", "Kestrel Media", "NA", "6500000", 45, 22),
    ("C-1008", "Orbital Analytics", "APAC", "4500000", 30, 1),
    ("C-1009", "Tessera Finance", "EMEA", "7500000", 45, -4),
    ("C-1010", "Monsoon Telecom", "APAC", "6000000", 30, 48),
    ("C-1011", "Polaris Research", "NA", "5000000", 60, 6),
    ("C-1012", "Cobalt Gaming", "EMEA", "5000000", 30, 11),
]

PRODUCTS = [
    ("ACC-H100X", "Accelerator Card H-Series", "Compute", "28500.00"),
    ("ACC-L40X", "Accelerator Card L-Series", "Compute", "8900.00"),
    ("SRV-8GPU", "8-Way Accelerated Server", "Compute", "212000.00"),
    ("NET-SW400", "400G Ethernet Switch", "Networking", "41000.00"),
    ("NET-NIC200", "200G SmartNIC", "Networking", "2350.00"),
    ("NET-CBL5M", "Active Optical Cable 5m", "Networking", "310.00"),
    ("EDG-ORIN", "Edge AI Module", "Edge", "1599.00"),
    ("EDG-DEVKIT", "Edge Developer Kit", "Edge", "499.00"),
    ("SW-ENTAI-1Y", "Enterprise AI Software, 1 year", "Software", "4500.00"),
    ("SW-VWS-1Y", "Virtual Workstation License, 1 year", "Software", "450.00"),
    ("SVC-DEPLOY", "Deployment Services", "Services", "15000.00"),
    ("SVC-SUPPORT", "Premium Support, 1 year", "Services", "6200.00"),
]

CARRIERS = ["BlueDart", "DHL", "FedEx", "Maersk Air"]
CHANNELS = ["Direct", "Partner", "Online"]
RETURN_REASONS = ["Damaged in transit", "Wrong item shipped", "Customer cancelled", "DOA"]

# Probability that a given order carries each planted break
P_SHORT_SHIP = 0.035
P_PRICE_ERROR = 0.035
P_DUPLICATE_INVOICE = 0.015
P_EARLY_INVOICE = 0.02
P_UNBILLED = 0.02
P_SHORT_PAY = 0.03
P_RETURN = 0.05
P_RETURN_NO_CREDIT = 0.4


@dataclass
class Dataset:
    customers: list[Customer] = field(default_factory=list)
    products: list[Product] = field(default_factory=list)
    orders: list[SalesOrder] = field(default_factory=list)


def _at(day: date, rng: random.Random) -> datetime:
    return datetime.combine(day, time(hour=rng.randint(8, 18), minute=rng.randint(0, 59)))


def _qty_for(price: Decimal, rng: random.Random) -> int:
    if price > 100_000:
        return rng.randint(1, 3)
    if price > 10_000:
        return rng.randint(1, 8)
    if price > 1_000:
        return rng.randint(2, 40)
    return rng.randint(5, 120)


def generate_dataset(seed: int, order_count: int, as_of: date) -> Dataset:
    rng = random.Random(seed)
    ds = Dataset()

    late_by = {}
    for cid, name, region, limit, terms, late in CUSTOMERS:
        ds.customers.append(
            Customer(
                id=cid,
                name=name,
                region=region,
                credit_limit=money(limit),
                payment_terms_days=terms,
            )
        )
        late_by[cid] = late

    for sku, name, category, price in PRODUCTS:
        ds.products.append(Product(sku=sku, name=name, category=category, list_price=money(price)))

    inv_no, pay_no, ret_no = 900001, 700001, 500001
    window = 180

    for i in range(order_count):
        customer = rng.choice(ds.customers)
        created_day = as_of - timedelta(days=rng.randint(1, window))
        created = _at(created_day, rng)
        order = SalesOrder(
            id=f"SO-{100001 + i}",
            customer_id=customer.id,
            created_at=created,
            requested_date=created_day + timedelta(days=rng.randint(5, 14)),
            channel=rng.choice(CHANNELS),
        )
        order.customer = customer
        picked = rng.sample(ds.products, k=rng.randint(1, 4))
        for n, product in enumerate(picked, start=1):
            discount = Decimal(rng.choice([0, 0, 0, 2, 5, 8])) / 100
            order.lines.append(
                OrderLine(
                    line_no=n * 10,
                    sku=product.sku,
                    qty=_qty_for(product.list_price, rng),
                    unit_price=money(product.list_price * (1 - discount)),
                )
            )
        ds.orders.append(order)

        # Fulfilment: EMEA runs through a congested hub, which process mining should surface.
        ship_lag = rng.randint(1, 4)
        if customer.region == "EMEA" and rng.random() < 0.45:
            ship_lag += rng.randint(5, 11)
        ship_day = created_day + timedelta(days=ship_lag)
        if ship_day >= as_of:
            continue

        short_ship = rng.random() < P_SHORT_SHIP
        delivery = Delivery(
            id=f"DL-{800001 + i}",
            shipped_at=_at(ship_day, rng),
            carrier=rng.choice(CARRIERS),
        )
        deliver_day = ship_day + timedelta(days=rng.randint(1, 4))
        delivery.delivered_at = _at(deliver_day, rng) if deliver_day < as_of else None
        shorted_sku = None
        for line in order.lines:
            qty = line.qty
            if short_ship and shorted_sku is None and line.qty > 1:
                qty = line.qty - max(1, line.qty // 4)
                shorted_sku = line.sku
            delivery.lines.append(DeliveryLine(sku=line.sku, qty=qty))
        order.deliveries.append(delivery)

        # Billing
        if rng.random() < P_UNBILLED and (as_of - ship_day).days > 7:
            continue
        early = rng.random() < P_EARLY_INVOICE
        bill_day = created_day if early else ship_day + timedelta(days=rng.randint(0, 2))
        if bill_day >= as_of:
            continue
        issued_at = _at(bill_day, rng)
        if not early:
            # Billing runs after goods issue on the same day, never before it.
            issued_at = max(issued_at, delivery.shipped_at + timedelta(hours=1))
        invoice = Invoice(
            id=f"INV-{inv_no}",
            issued_at=issued_at,
            due_date=bill_day + timedelta(days=customer.payment_terms_days),
        )
        inv_no += 1
        price_error = rng.random() < P_PRICE_ERROR
        mispriced_sku = None
        for line in order.lines:
            price = line.unit_price
            if price_error and mispriced_sku is None:
                price = money(price * (1 + Decimal(rng.choice([6, 9, 12, 15])) / 100))
                mispriced_sku = line.sku
            # Billing is driven off the order, so a short shipment is still billed in full.
            invoice.lines.append(InvoiceLine(sku=line.sku, qty=line.qty, unit_price=price))
        order.invoices.append(invoice)

        if rng.random() < P_DUPLICATE_INVOICE:
            dup_day = bill_day + timedelta(days=rng.randint(1, 3))
            if dup_day < as_of:
                dup = Invoice(
                    id=f"INV-{inv_no}",
                    issued_at=_at(dup_day, rng),
                    due_date=dup_day + timedelta(days=customer.payment_terms_days),
                )
                inv_no += 1
                for line in invoice.lines:
                    dup.lines.append(
                        InvoiceLine(sku=line.sku, qty=line.qty, unit_price=line.unit_price)
                    )
                order.invoices.append(dup)

        # Collection: customers pay their PO value when billing is wrong.
        pay_day = invoice.due_date + timedelta(days=round(rng.gauss(late_by[customer.id], 6)))
        pay_day = max(pay_day, bill_day + timedelta(days=1))
        if pay_day < as_of:
            amount = invoice.amount
            if mispriced_sku or shorted_sku:
                amount = sum(
                    (
                        ol.unit_price * dl.qty
                        for ol, dl in zip(order.lines, delivery.lines, strict=True)
                    ),
                    Decimal("0"),
                )
            elif rng.random() < P_SHORT_PAY:
                amount = amount * Decimal(rng.choice([85, 90, 95, 97])) / 100
            invoice.payments.append(
                Payment(
                    id=f"PAY-{pay_no}",
                    received_at=_at(pay_day, rng),
                    amount=money(amount),
                    method=rng.choice(["Wire", "Wire", "ACH", "Card"]),
                )
            )
            pay_no += 1

        # Returns
        if delivery.delivered_at and rng.random() < P_RETURN:
            line = rng.choice(order.lines)
            ret_day = deliver_day + timedelta(days=rng.randint(2, 12))
            if ret_day < as_of:
                qty = max(1, line.qty // 3)
                ret = ReturnOrder(
                    id=f"RT-{ret_no}",
                    sku=line.sku,
                    qty=qty,
                    reason=rng.choice(RETURN_REASONS),
                    created_at=_at(ret_day, rng),
                )
                ret_no += 1
                memo_day = ret_day + timedelta(days=rng.randint(2, 7))
                if rng.random() >= P_RETURN_NO_CREDIT and memo_day < as_of:
                    ret.credit_memo_amount = money(line.unit_price * qty)
                    ret.credit_memo_at = _at(memo_day, rng)
                order.returns.append(ret)

    return ds


def load_dataset(session: Session, ds: Dataset) -> None:
    session.add_all(ds.customers)
    session.add_all(ds.products)
    session.add_all(ds.orders)
    session.flush()
