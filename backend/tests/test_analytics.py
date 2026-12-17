from app.analytics import (
    CREDITED,
    DELIVERED,
    INVOICED,
    ORDER_CREATED,
    PAID,
    RETURNED,
    SHIPPED,
    is_conformant,
    mine,
    order_events,
)
from app.seed import generate_dataset


def test_events_follow_document_timestamps(builder):
    b = builder().ship().invoice().pay()
    assert [e.activity for e in order_events(b.order)] == [
        ORDER_CREATED,
        SHIPPED,
        INVOICED,
        DELIVERED,
        PAID,
    ]


def test_happy_paths_conform():
    assert is_conformant((ORDER_CREATED, SHIPPED, DELIVERED, INVOICED, PAID))
    assert is_conformant((ORDER_CREATED, SHIPPED, INVOICED, DELIVERED, PAID))


def test_billing_before_shipping_does_not_conform():
    assert not is_conformant((ORDER_CREATED, INVOICED, SHIPPED, DELIVERED, PAID))


def test_credited_return_conforms_but_uncredited_does_not():
    base = (ORDER_CREATED, SHIPPED, DELIVERED, INVOICED, PAID)
    assert is_conformant((*base, RETURNED, CREDITED))
    assert not is_conformant((*base, RETURNED))


def test_mining_the_demo_ledger(demo_ledger):
    result = mine(demo_ledger)
    assert result["cases"] == len(demo_ledger.orders)
    assert 0 < result["conformance_rate"] <= 100
    assert sum(v["cases"] for v in result["variants"]) <= result["cases"]
    assert result["bottleneck"]["target"] != PAID
    # The generator routes EMEA through a congested hub; mining must find it.
    assert result["regional_hotspot"]["region"] == "EMEA"
    assert result["regional_hotspot"]["stage"] == "Order to ship"


def test_generator_is_deterministic():
    from datetime import date

    a = generate_dataset(7, 50, date(2026, 6, 1))
    b = generate_dataset(7, 50, date(2026, 6, 1))
    assert [o.id for o in a.orders] == [o.id for o in b.orders]
    assert [o.net_value for o in a.orders] == [o.net_value for o in b.orders]
