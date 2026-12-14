"""The read endpoints the frontend uses, on the analysed demo company."""

from app.models import Case, Dataset


def get(client, headers, url):
    resp = client.get(url, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_everything_needs_a_login(client, analysed):
    for url in (
        "/api/datasets",
        f"/api/cases?dataset_id={analysed.id}",
        "/api/rules",
        f"/api/eval/{analysed.id}",
        f"/api/datasets/{analysed.id}/overview",
    ):
        assert client.get(url).status_code == 401, url


def test_datasets_list_and_overview(client, auth_header, analysed):
    headers = auth_header("viewer")
    page = get(client, headers, "/api/datasets?limit=10")
    assert page["total"] >= 1 and page["items"][0]["id"] == analysed.id
    view = get(client, headers, f"/api/datasets/{analysed.id}/overview")
    kpis = view["kpis"]
    assert kpis["cases"] > 50 and kpis["at_risk"] > 0 and kpis["spend"] > kpis["at_risk"]
    assert len(view["monthly"]) == 12
    assert sum(m["flagged"] for m in view["monthly"]) > 0
    assert {"R5", "R1"} <= {d["name"] for d in view["at_risk_by_detector"]}
    assert sum(d["cases"] for d in view["at_risk_by_department"]) == kpis["cases"]


def test_cases_are_paged_sorted_and_filtered(client, auth_header, analysed, db):
    headers = auth_header("viewer")
    base = f"/api/cases?dataset_id={analysed.id}"
    first = get(client, headers, f"{base}&limit=5")
    assert len(first["items"]) == 5 and first["total"] > 5
    scores = [c["risk_score"] for c in first["items"]]
    assert scores == sorted(scores, reverse=True)
    second = get(client, headers, f"{base}&limit=5&offset=5")
    assert not {c["id"] for c in first["items"]} & {c["id"] for c in second["items"]}

    high = get(client, headers, f"{base}&severity=high&limit=200")
    assert high["items"] and all(c["severity"] == "high" for c in high["items"])
    hotels = get(client, headers, f"{base}&detector=R4")
    assert hotels["total"] >= 1
    assert all("R4" in c["detectors"] or c["pattern"] == "R4" for c in hotels["items"])
    big = get(client, headers, f"{base}&min_exposure=5000&sort=-exposure")
    assert all(float(c["exposure"]) >= 5000 for c in big["items"])
    department = first["items"][0]["department"]
    same = get(client, headers, f"{base}&department={department}&limit=200")
    assert all(c["department"] == department for c in same["items"])
    case = db.get(Case, first["items"][0]["id"])
    case.department = None
    db.commit()
    unknown = get(client, headers, f"{base}&department=unknown")
    assert case.id in [c["id"] for c in unknown["items"]]
    assert client.get(f"{base}&sort=random", headers=headers).status_code == 422


def test_case_detail_has_transactions_and_matches(client, auth_header, analysed):
    headers = auth_header("viewer")
    duplicates = get(client, headers, f"/api/cases?dataset_id={analysed.id}&detector=R1")
    detail = get(client, headers, f"/api/cases/{duplicates['items'][0]['id']}")
    finding = detail["findings"][0]
    assert finding["transaction"]["txn_id"] == finding["txn_id"]
    assert finding["hits"][0]["detector_name"] == "R1"
    assert finding["matched"] and finding["matched"][0]["txn_id"] != finding["txn_id"]
    assert detail["explanation"] is None  # no API key in tests
    assert client.get("/api/cases/999999", headers=headers).status_code == 404


def test_rules_list_and_admin_only_toggle(client, auth_header, analysed):
    rules = get(client, auth_header("viewer"), "/api/rules")
    r4 = next(r for r in rules if r["name"] == "R4")
    assert r4["title"] == "Two hotels, same night" and r4["enabled"]
    url = f"/api/rules/{r4['id']}"
    assert (
        client.patch(url, headers=auth_header("reviewer"), json={"enabled": False}).status_code
        == 403
    )
    resp = client.patch(url, headers=auth_header("admin"), json={"enabled": False})
    assert resp.status_code == 200 and resp.json()["enabled"] is False


def test_eval_returns_the_latest_metrics(client, auth_header, analysed, db):
    headers = auth_header("viewer")
    result = get(client, headers, f"/api/eval/{analysed.id}")
    assert result["metrics"]["combined"]["weighted"]["precision@50"] > 0
    empty = Dataset(name="no labels", status="ready")
    db.add(empty)
    db.commit()
    assert client.get(f"/api/eval/{empty.id}", headers=headers).status_code == 404


def test_values_postgres_cannot_store_are_refused_not_a_crash(client, auth_header, analysed):
    headers = auth_header()
    base = f"/api/cases?dataset_id={analysed.id}"
    for url in (f"{base}&entity=a%00b", f"{base}&offset={2**70}"):
        assert client.get(url, headers=headers).status_code == 422, url
    login = client.post("/api/auth/login", json={"email": "a\x00@b.c", "password": "x"})
    assert login.status_code == 422


def test_listing_rules_twice_keeps_an_admins_switch(client, auth_header, db):
    headers = auth_header()
    first = client.get("/api/rules", headers=headers).json()
    off = client.patch(f"/api/rules/{first[0]['id']}", headers=headers, json={"enabled": False})
    assert off.status_code == 200
    again = client.get("/api/rules", headers=headers).json()
    assert (
        len(again) == len(first)
        and not next(r for r in again if r["id"] == first[0]["id"])["enabled"]
    )
