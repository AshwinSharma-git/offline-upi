"""End-to-end HTTP API tests covering the dashboard and mesh flow."""

from fastapi.testclient import TestClient

from app.main import app


def test_full_demo_http_flow() -> None:
    with TestClient(app) as client:
        # Dashboard renders
        home_resp = client.get("/")
        assert home_resp.status_code == 200
        assert "UPI Offline Mesh" in home_resp.text

        # Server key available
        key_resp = client.get("/api/server-key")
        assert key_resp.status_code == 200
        assert "publicKey" in key_resp.json()

        # Reset mesh & cache
        assert client.post("/api/mesh/reset").status_code == 200

        # Check initial accounts
        accounts_before = {a["vpa"]: a["balance"] for a in client.get("/api/accounts").json()}
        alice_start = accounts_before["alice@demo"]
        bob_start = accounts_before["bob@demo"]

        # Inject payment at phone-alice
        send_resp = client.post(
            "/api/demo/send",
            json={
                "senderVpa": "alice@demo",
                "receiverVpa": "bob@demo",
                "amount": 250,
                "pin": "1234",
            },
        )
        assert send_resp.status_code == 200
        assert send_resp.json()["injectedAt"] == "phone-alice"

        # Gossip round moves packet to all devices including phone-bridge
        gossip_resp = client.post("/api/mesh/gossip")
        assert gossip_resp.status_code == 200
        assert gossip_resp.json()["transfers"] == 4

        # Flush bridges settles once
        flush_resp = client.post("/api/mesh/flush")
        assert flush_resp.status_code == 200
        flush_data = flush_resp.json()
        assert flush_data["uploadsAttempted"] == 1
        assert flush_data["results"][0]["outcome"] == "SETTLED"

        # Flush again exercises idempotency duplicate drop
        flush_again = client.post("/api/mesh/flush").json()
        assert flush_again["results"][0]["outcome"] == "DUPLICATE_DROPPED"

        # Balances moved exactly once
        accounts_after = {a["vpa"]: a["balance"] for a in client.get("/api/accounts").json()}
        assert accounts_after["alice@demo"] == alice_start - 250.0
        assert accounts_after["bob@demo"] == bob_start + 250.0

        # Ledger recorded transaction
        txs = client.get("/api/transactions").json()
        assert len(txs) >= 1
        assert txs[0]["status"] == "SETTLED"
