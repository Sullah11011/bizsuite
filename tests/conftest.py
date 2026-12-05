import pytest
from fastapi.testclient import TestClient

from bizsuite.config import Settings
from bizsuite.main import create_app


@pytest.fixture
def client():
    app = create_app(Settings(database_url="sqlite://", secret_key="test-secret-key-that-is-long-enough-for-hs256"))
    with TestClient(app) as c:
        yield c


def signup(client, email, business="Acme Ltd", name="Owner"):
    r = client.post("/api/auth/signup", json={
        "name": name, "email": email, "password": "correct-horse", "business_name": business, "currency": "PKR",
    })
    assert r.status_code == 201, r.text
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    org = client.get("/api/orgs", headers=headers).json()[0]
    return headers, org["id"]


@pytest.fixture
def owner(client):
    return signup(client, "owner@acme.example.com")
