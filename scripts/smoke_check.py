from fastapi.testclient import TestClient

from app.main import app
from app.seed import DEMO_PASSWORD


def login(client: TestClient, email: str) -> None:
    response = client.post("/api/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    response.raise_for_status()


if __name__ == "__main__":
    client = TestClient(app)
    assert client.get("/api/health").json()["ok"] is True
    for email in [
        "admin@supportdesk.local",
        "agent@supportdesk.local",
        "lead1@supportdesk.local",
        "customer@client1.example",
    ]:
        login(client, email)
        dashboard = client.get("/api/dashboard")
        dashboard.raise_for_status()
        print(email, dashboard.json()["role"], "ok")
        client.post("/api/auth/logout")
    print("Smoke check complete.")
