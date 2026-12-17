def first_case(client, **params):
    items = client.get("/api/cases", params={"limit": 200, **params}).json()["items"]
    assert items
    return items[0]


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok", "reasoner": "playbook"}


def test_overview_shape(client):
    data = client.get("/api/overview").json()
    assert data["kpis"]["orders"] == 250
    assert data["cases"]["open_cases"] > 0
    assert {b["bucket"] for b in data["kpis"]["aging"]} == {
        "Current",
        "1-30",
        "31-60",
        "61-90",
        "90+",
    }


def test_detection_is_idempotent(client):
    before = client.get("/api/cases").json()["total"]
    result = client.post("/api/detect").json()
    assert result["created"] == 0
    assert result["open_total"] == before


def test_filters_and_search(client):
    sev = client.get("/api/cases", params={"severity": "high"}).json()
    assert all(c["severity"] == "high" for c in sev["items"])
    case = first_case(client)
    hits = client.get("/api/cases", params={"q": case["order_id"]}).json()["items"]
    assert any(h["id"] == case["id"] for h in hits)


def test_triage_then_approve_writes_audit_trail(client):
    case = first_case(client)
    triaged = client.post(f"/api/cases/{case['id']}/triage").json()
    assert triaged["status"] == "triaged"
    assert triaged["triage"]["analysis"]["root_cause"]
    resolved = client.post(
        f"/api/cases/{case['id']}/resolve",
        json={"decision": "approve", "actor": "analyst@example.com", "note": "Credit issued"},
    ).json()
    assert resolved["status"] == "resolved"
    assert [a["action"] for a in resolved["audit"]] == ["detected", "triaged", "approved"]


def test_cannot_approve_without_triage(client):
    case = first_case(client)
    r = client.post(
        f"/api/cases/{case['id']}/resolve", json={"decision": "approve", "actor": "analyst"}
    )
    assert r.status_code == 409


def test_dismiss_and_no_double_resolution(client):
    case = first_case(client)
    url = f"/api/cases/{case['id']}/resolve"
    assert client.post(url, json={"decision": "dismiss", "actor": "analyst"}).status_code == 200
    assert client.post(url, json={"decision": "dismiss", "actor": "analyst"}).status_code == 409


def test_resolved_cases_are_not_reopened_by_detection(client):
    case = first_case(client)
    client.post(f"/api/cases/{case['id']}/resolve", json={"decision": "dismiss", "actor": "a1"})
    client.post("/api/detect")
    assert client.get(f"/api/cases/{case['id']}").json()["status"] == "dismissed"


def test_validation_errors(client):
    case = first_case(client)
    r = client.post(f"/api/cases/{case['id']}/resolve", json={"decision": "maybe", "actor": "a"})
    assert r.status_code == 422
    assert client.get("/api/cases/999999").status_code == 404


def test_order_document_flow(client):
    case = first_case(client)
    flow = client.get(f"/api/orders/{case['order_id']}").json()
    assert flow["documents"][0]["type"] == "Sales order"
    assert any(c["id"] == case["id"] for c in flow["cases"])


def test_brd_lists_every_rule_as_a_requirement(client):
    rules = client.get("/api/rules").json()
    brd = client.get("/api/docs/brd").json()
    assert "flowchart LR" in brd["mermaid"]
    for i in range(1, len(rules) + 1):
        assert f"FR-{i:02d}" in brd["markdown"]
