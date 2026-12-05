from datetime import date, timedelta

from bizsuite.security import hash_password, verify_password

from .conftest import signup


def test_password_hashing():
    h = hash_password("s3cret-pass")
    assert verify_password("s3cret-pass", h)
    assert not verify_password("wrong", h)
    assert not verify_password("x", "garbage")


def test_health_and_frontend(client):
    assert client.get("/api/health").json()["status"] == "ok"
    assert "BizSuite" in client.get("/").text


def test_signup_login_and_auth(client):
    signup(client, "a@x.example.com")
    assert client.post("/api/auth/signup", json={"name": "B", "email": "A@x.example.com", "password": "longenough",
                                                 "business_name": "Dup"}).status_code == 409
    assert client.post("/api/auth/login", json={"email": "a@x.example.com", "password": "nope"}).status_code == 401
    tok = client.post("/api/auth/login", json={"email": "A@X.example.com", "password": "correct-horse"}).json()["access_token"]
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).json()["email"] == "a@x.example.com"
    assert client.get("/api/orgs").status_code == 401
    assert client.get("/api/orgs", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_tenant_isolation(client, owner):
    h1, org1 = owner
    h2, org2 = signup(client, "rival@other.example.com", business="Rival Co")
    cust = client.post(f"/api/orgs/{org1}/customers", headers=h1, json={"name": "Secret Client"}).json()
    # The other business can't see the workspace, its customers, or a customer by id
    assert client.get(f"/api/orgs/{org1}", headers=h2).status_code == 404
    assert client.get(f"/api/orgs/{org1}/customers", headers=h2).status_code == 404
    assert client.get(f"/api/orgs/{org2}/customers/{cust['id']}", headers=h2).status_code == 404
    # ...and can't invoice someone else's customer from its own workspace
    r = client.post(f"/api/orgs/{org2}/invoices", headers=h2,
                    json={"customer_id": cust["id"], "lines": [{"description": "x", "unit_price_cents": 100}]})
    assert r.status_code == 404
    assert client.get(f"/api/orgs/{org2}/customers", headers=h2).json() == []


def test_customers_crud_and_search(client, owner):
    h, org = owner
    for name, company in [("Ali Khan", "Khan Traders"), ("Sara Ahmed", "Bright Clinic")]:
        assert client.post(f"/api/orgs/{org}/customers", headers=h, json={"name": name, "company": company}).status_code == 201
    assert [c["name"] for c in client.get(f"/api/orgs/{org}/customers?q=clinic", headers=h).json()] == ["Sara Ahmed"]
    c = client.get(f"/api/orgs/{org}/customers?q=ali", headers=h).json()[0]
    r = client.put(f"/api/orgs/{org}/customers/{c['id']}", headers=h, json={"name": "Ali Khan", "phone": "0300-1234567"})
    assert r.json()["phone"] == "0300-1234567"
    assert client.delete(f"/api/orgs/{org}/customers/{c['id']}", headers=h).status_code == 204


def test_invoice_lifecycle(client, owner):
    h, org = owner
    client.patch(f"/api/orgs/{org}", headers=h, json={"tax_rate": 10, "invoice_prefix": "ACM"})
    cust = client.post(f"/api/orgs/{org}/customers", headers=h, json={"name": "Buyer"}).json()
    item = client.post(f"/api/orgs/{org}/items", headers=h,
                       json={"name": "Widget", "kind": "product", "price_cents": 2500, "stock": 10}).json()
    r = client.post(f"/api/orgs/{org}/invoices", headers=h, json={
        "customer_id": cust["id"],
        "lines": [{"item_id": item["id"], "quantity": 4}, {"description": "Installation", "unit_price_cents": 5000}],
    })
    assert r.status_code == 201, r.text
    inv = r.json()
    assert inv["number"] == "ACM-00001" and inv["status"] == "draft"
    assert (inv["subtotal_cents"], inv["tax_cents"], inv["total_cents"]) == (15000, 1500, 16500)
    stock = client.get(f"/api/orgs/{org}/items", headers=h).json()[0]["stock"]
    assert stock == 6

    assert client.post(f"/api/orgs/{org}/invoices/{inv['id']}/send", headers=h).json()["status"] == "sent"
    assert client.post(f"/api/orgs/{org}/invoices/{inv['id']}/payments", headers=h,
                       json={"amount_cents": 99999}).status_code == 400
    part = client.post(f"/api/orgs/{org}/invoices/{inv['id']}/payments", headers=h, json={"amount_cents": 6500}).json()
    assert part["status"] == "sent" and part["balance_cents"] == 10000
    paid = client.post(f"/api/orgs/{org}/invoices/{inv['id']}/payments", headers=h,
                       json={"amount_cents": 10000, "method": "bank transfer"}).json()
    assert paid["status"] == "paid" and paid["balance_cents"] == 0
    assert client.post(f"/api/orgs/{org}/invoices/{inv['id']}/void", headers=h).status_code == 409

    page = client.get(f"/api/orgs/{org}/invoices/{inv['id']}/print", headers=h)
    assert "ACM-00001" in page.text and "PKR 165.00" in page.text

    dash = client.get(f"/api/orgs/{org}/dashboard", headers=h).json()
    assert dash["revenue_this_month_cents"] == 16500 and dash["outstanding_cents"] == 0


def test_stock_and_void_restores_stock(client, owner):
    h, org = owner
    cust = client.post(f"/api/orgs/{org}/customers", headers=h, json={"name": "B"}).json()
    item = client.post(f"/api/orgs/{org}/items", headers=h,
                       json={"name": "Chair", "kind": "product", "price_cents": 100, "stock": 2}).json()
    assert client.post(f"/api/orgs/{org}/invoices", headers=h, json={
        "customer_id": cust["id"], "lines": [{"item_id": item["id"], "quantity": 3}]}).status_code == 409
    inv = client.post(f"/api/orgs/{org}/invoices", headers=h, json={
        "customer_id": cust["id"], "lines": [{"item_id": item["id"], "quantity": 2}]}).json()
    assert client.get(f"/api/orgs/{org}/items", headers=h).json()[0]["stock"] == 0
    client.post(f"/api/orgs/{org}/invoices/{inv['id']}/void", headers=h)
    assert client.get(f"/api/orgs/{org}/items", headers=h).json()[0]["stock"] == 2


def test_overdue_status(client, owner):
    h, org = owner
    cust = client.post(f"/api/orgs/{org}/customers", headers=h, json={"name": "Late payer"}).json()
    inv = client.post(f"/api/orgs/{org}/invoices", headers=h, json={
        "customer_id": cust["id"], "issue_date": str(date.today() - timedelta(days=40)), "due_in_days": 30,
        "lines": [{"description": "Consulting", "unit_price_cents": 10000}]}).json()
    client.post(f"/api/orgs/{org}/invoices/{inv['id']}/send", headers=h)
    assert [i["number"] for i in client.get(f"/api/orgs/{org}/invoices?status=overdue", headers=h).json()] == [inv["number"]]
    assert client.get(f"/api/orgs/{org}/dashboard", headers=h).json()["overdue_invoices"] == 1


def test_roles_and_members(client, owner):
    h, org = owner
    hm, _ = signup(client, "staff@acme.example.com", business="Staff's own", name="Staff")
    assert client.post(f"/api/orgs/{org}/members", headers=h, json={"email": "nobody@x.example.com"}).status_code == 404
    assert client.post(f"/api/orgs/{org}/members", headers=h, json={"email": "staff@acme.example.com"}).status_code == 201
    staff_id = client.get("/api/auth/me", headers=hm).json()["id"]
    # members can read but not administer
    assert client.get(f"/api/orgs/{org}/customers", headers=hm).status_code == 200
    assert client.post(f"/api/orgs/{org}/items", headers=hm, json={"name": "x", "price_cents": 1}).status_code == 403
    assert client.patch(f"/api/orgs/{org}", headers=hm, json={"name": "Hijacked"}).status_code == 403
    assert client.post(f"/api/orgs/{org}/plan", headers=hm, json={"plan": "business"}).status_code == 403
    # the last owner can't be demoted
    me = client.get("/api/auth/me", headers=h).json()["id"]
    assert client.patch(f"/api/orgs/{org}/members/{me}", headers=h, json={"email": "owner@acme.example.com", "role": "admin"}).status_code == 400
    assert client.patch(f"/api/orgs/{org}/members/{staff_id}", headers=h,
                        json={"email": "staff@acme.example.com", "role": "admin"}).json()["role"] == "admin"
    assert client.delete(f"/api/orgs/{org}/members/{staff_id}", headers=h).status_code == 204
    assert client.get(f"/api/orgs/{org}", headers=hm).status_code == 404


def test_plan_limits(client, owner):
    h, org = owner
    signup(client, "m2@acme.example.com", business="x")
    signup(client, "m3@acme.example.com", business="y")
    assert client.post(f"/api/orgs/{org}/members", headers=h, json={"email": "m2@acme.example.com"}).status_code == 201
    r = client.post(f"/api/orgs/{org}/members", headers=h, json={"email": "m3@acme.example.com"})
    assert r.status_code == 402 and "Upgrade" in r.json()["detail"]
    assert client.post(f"/api/orgs/{org}/plan", headers=h, json={"plan": "pro"}).status_code == 200
    assert client.post(f"/api/orgs/{org}/members", headers=h, json={"email": "m3@acme.example.com"}).status_code == 201
    usage = client.get(f"/api/orgs/{org}/plan", headers=h).json()
    assert usage["plan"] == "pro" and usage["usage"]["members"] == 3


def test_appointments_conflicts(client, owner):
    h, org = owner
    me = client.get("/api/auth/me", headers=h).json()["id"]
    base = {"title": "Consultation", "starts_at": "2030-01-10T10:00:00", "ends_at": "2030-01-10T11:00:00", "staff_user_id": me}
    a = client.post(f"/api/orgs/{org}/appointments", headers=h, json=base)
    assert a.status_code == 201
    clash = {**base, "starts_at": "2030-01-10T10:30:00", "ends_at": "2030-01-10T11:30:00"}
    assert client.post(f"/api/orgs/{org}/appointments", headers=h, json=clash).status_code == 409
    back_to_back = {**base, "starts_at": "2030-01-10T11:00:00", "ends_at": "2030-01-10T11:30:00"}
    assert client.post(f"/api/orgs/{org}/appointments", headers=h, json=back_to_back).status_code == 201
    bad = {**base, "ends_at": "2030-01-10T09:00:00"}
    assert client.post(f"/api/orgs/{org}/appointments", headers=h, json=bad).status_code == 422
    client.post(f"/api/orgs/{org}/appointments/{a.json()['id']}/status", headers=h, json={"status": "cancelled"})
    freed = {**base, "starts_at": "2030-01-10T10:00:00", "ends_at": "2030-01-10T10:45:00"}
    assert client.post(f"/api/orgs/{org}/appointments", headers=h, json=freed).status_code == 201  # slot freed


def test_multiple_workspaces(client, owner):
    h, _ = owner
    r = client.post("/api/orgs", headers=h, json={"name": "Second Branch", "currency": "usd"})
    assert r.status_code == 201 and r.json()["currency"] == "USD" and r.json()["role"] == "owner"
    assert len(client.get("/api/orgs", headers=h).json()) == 2


def test_activity_log(client, owner):
    h, org = owner
    client.post(f"/api/orgs/{org}/customers", headers=h, json={"name": "Logged"})
    actions = [a["action"] for a in client.get(f"/api/orgs/{org}/activity", headers=h).json()]
    assert "Added customer Logged" in actions
