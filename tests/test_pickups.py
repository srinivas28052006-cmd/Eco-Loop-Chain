def test_collector_can_pick_up_new_lot(client):
    """A newly published lot can be accepted by a collector, collected and delivered to the nearest processor."""
    lot = next(b for b in client.get("/api/batches?status=available").json() if b["available_t"] > 0)
    col = next(f for f in client.get("/api/meta").json()["factories"] if f["factory_id"].startswith("C"))
    k = client.post("/api/pickups", json={"batch_id": lot["batch_id"], "collector_id": col["factory_id"]}).json()
    assert k["status"] == "assigned" and k["facility_name"] and k["distance_km"] > 0
    pp = client.get(f"/api/passports/{k['passport_id']}").json()
    assert pp["status"] == "reserved" and pp["destination"]["name"] == k["facility_name"]
    assert client.get(f"/api/passports/{k['passport_id']}/qr.png").status_code == 200
    assert any(x["passport_id"] == k["passport_id"] for x in client.get("/api/passports").json())
    assert client.post("/api/pickups", json={"batch_id": lot["batch_id"], "collector_id": col["factory_id"]}).status_code == 400  # no double claim
    assert client.post(f"/api/pickups/{k['pickup_id']}/deliver").status_code == 400  # must collect first
    assert client.post(f"/api/pickups/{k['pickup_id']}/collect").json()["status"] == "collected"
    assert client.post(f"/api/pickups/{k['pickup_id']}/deliver").json()["status"] == "at_facility"
    assert client.get(f"/api/passports/{k['passport_id']}").json()["status"] == "delivered"
    assert not any(p["pickup_id"] == k["pickup_id"] for p in client.get("/api/pickups?active=true").json())


def test_far_supplier_not_rejected_for_distance(client):
    """Distance caps are ignored: a demand with a tiny max_distance still gets candidates."""
    m = client.get("/api/meta").json()
    man = m["manufacturers"][0]
    d = client.post("/api/demands", json={"manufacturer_id": man["manufacturer_id"], "material": man["primary_need"], "quantity_t": 1,
                                          "max_distance_km": 1}).json()
    r = client.post(f"/api/demands/{d['demand_id']}/match").json()
    assert not any("km away" in x["reason"] for x in r["rejected"])
