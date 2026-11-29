"""PR A (training): a small, safe change. Adds a contract test for the incident detail endpoint."""


def test_incident_detail_has_the_fields_the_shift_dashboard_uses(client):
    body = client.get("/incidents/OPS-201").json()
    assert body["id"] == "OPS-201"
    assert {"title", "severity", "status", "system", "created_at"} <= set(body)
