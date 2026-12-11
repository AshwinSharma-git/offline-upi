# UPI Offline Mesh — Python FastAPI Demo

**Author:** Ashwin Sharma ([sharmaashwin880@gmail.com](mailto:sharmaashwin880@gmail.com))  
**GitHub:** [https://github.com/AshwinSharma-git](https://github.com/AshwinSharma-git)

A **Python + FastAPI** backend that demonstrates **offline UPI payments routed through a Bluetooth-style mesh network**. You're in a basement with zero connectivity. You send your friend ₹500. Your phone encrypts the payment, broadcasts it to nearby phones, and the packet hops device-to-device until *some* phone walks outside, gets 4G, and silently uploads it to this backend. The backend decrypts, deduplicates, and settles.

This repo is the **server side** of that system, plus a software simulator of the mesh so you can demo the whole flow on a single laptop without any real Bluetooth hardware.

---

## Table of Contents

1. [What this demo proves](#what-this-demo-proves)
2. [How to run it](#how-to-run-it)
3. [The demo flow (step by step)](#the-demo-flow-step-by-step)
4. [Architecture](#architecture)
5. [The three hard problems and how they're solved](#the-three-hard-problems-and-how-theyre-solved)
6. [File-by-file walkthrough](#file-by-file-walkthrough)
7. [API reference](#api-reference)
8. [Tests](#tests)
9. [What's NOT real (and what would change for production)](#whats-not-real-and-what-would-change-for-production)
10. [Honest limitations of the concept](#honest-limitations-of-the-concept)
11. [Troubleshooting](#troubleshooting)
12. [License](#license)

---

## What this demo proves

The system shows three things working end to end:

1. **A payment can travel from sender to backend through untrusted intermediaries** without any of them being able to read or tamper with it. (Hybrid RSA-2048 OAEP + AES-256-GCM encryption.)
2. **Even if the same payment reaches the backend simultaneously through multiple bridge nodes, it settles exactly once.** (Idempotency via atomic check-and-set on the ciphertext SHA-256 hash.)
3. **A tampered or replayed packet is rejected** before it touches the ledger.

You'll see all three in the dashboard.

---

## How to run it

### Prerequisites

- **Python 3.11+** (tested with Python 3.12).
- No external database or Redis required — uses SQLAlchemy with an in-memory SQLite database.

### 1. Activate or create the virtual environment

A virtual environment (`.venv`) is ready if you ran setup locally. Otherwise:

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Mac/Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Run the FastAPI server

**Windows (PowerShell):**
```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8080
```
*(Or with `.venv` activated: `uvicorn app.main:app --host 0.0.0.0 --port 8080` or `python -m app.main`)*

**Mac/Linux:**
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8080
```

### 3. Open the dashboard

Open **http://localhost:8080** in your browser.  
Interactive OpenAPI / Swagger docs are also available at **http://localhost:8080/docs**.

### Stop the server

Press `Ctrl+C` in the terminal.

### Run the tests

```powershell
.\.venv\Scripts\pytest.exe -v
```
*(Or `pytest -v` when `.venv` is activated.)*

The headline test is `test_single_packet_delivered_by_three_bridges_settles_exactly_once` — it fires three threads delivering the same packet simultaneously using a `threading.Barrier` and asserts that exactly one settles.

---

## The demo flow (step by step)

The dashboard walks through the full pipeline:

### Step 1 — Compose a payment

Choose sender, receiver, amount, and PIN. Click **"📤 Inject into Mesh"**.

- The backend simulates the sender's phone via `DemoService.create_packet()`.
- It builds a `PaymentInstruction` with a unique `nonce` (UUID) and current `signedAt` timestamp.
- It encrypts that payload with the server's RSA public key using hybrid RSA-OAEP + AES-256-GCM.
- It wraps the ciphertext in a `MeshPacket` with `ttl=5` and injects it into `phone-alice`.

### Step 2 — Run gossip rounds

Click **"🔄 Run Gossip Round"**.

Each round, every device holding a packet shares it with all other virtual devices (decrementing `ttl` per hop). `phone-bridge` now holds the packet.

### Step 3 — Bridge node walks outside

Click **"📡 Bridges Upload to Backend"**.

`phone-bridge` (`hasInternet=True`) uploads its queued packets concurrently to the ingestion pipeline:
1. Hash the base64 ciphertext (`SHA-256`).
2. Atomically claim the hash in `IdempotencyService`.
3. Decrypt with the server's RSA private key + verify the AES-GCM authentication tag.
4. Verify freshness (`signedAt` within 24 hours).
5. Debit sender, credit receiver, and insert a `Transaction` row in a single SQLAlchemy transaction.

Watch **Account Balances** and **Transaction Ledger** update automatically.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         SENDER PHONE (offline)                          │
│  PaymentInstruction { sender, receiver, amount, pinHash, nonce, time }  │
│              │                                                          │
│              ▼ encrypt with server's RSA public key                     │
│   MeshPacket { packetId, ttl, createdAt, ciphertext }                   │
└──────────────────────────────────────┬──────────────────────────────────┘
                                       │ Bluetooth gossip
                                       ▼
        ┌─────────┐  hop   ┌─────────┐  hop   ┌─────────┐
        │stranger1│ ─────▶ │stranger2│ ─────▶ │ bridge  │ ◀── walks outside
        └─────────┘        └─────────┘        └────┬────┘     gets 4G
                                                   │
                                                   ▼ HTTPS POST
┌─────────────────────────────────────────────────────────────────────────┐
│                    FASTAPI BACKEND (this project)                       │
│                                                                         │
│  POST /api/bridge/ingest                                                │
│       │                                                                 │
│       ▼                                                                 │
│  [1] SHA-256(ciphertext)                                                │
│       │                                                                 │
│       ▼                                                                 │
│  [2] IdempotencyService.claim(hash)  ◀── thread-safe lock + dict        │
│       │                                  (≈ Redis SETNX). Duplicates    │
│       │                                  rejected before decryption.    │
│       ▼                                                                 │
│  [3] HybridCryptoService.decrypt(ciphertext)                            │
│       │       (RSA-OAEP unwraps AES key, AES-GCM decrypts payload       │
│       │        AND verifies the auth tag — tampering raises error)      │
│       ▼                                                                 │
│  [4] Freshness check: signedAt within last 24h                          │
│       │                                                                 │
│       ▼                                                                 │
│  [5] SettlementService.settle()                                         │
│       SQLAlchemy transaction: debit sender, credit receiver, ledger row │
│       version_id_col on Account = optimistic locking                    │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## The three hard problems and how they're solved

### Problem 1: Untrusted intermediates
**Solution: Hybrid encryption (RSA-2048 OAEP-SHA256 + AES-256-GCM).**
- Generate a fresh 256-bit AES key per packet.
- Encrypt the JSON `PaymentInstruction` with **AES-256-GCM** (fast + authenticated).
- Encrypt the AES key with the server's **RSA-2048** public key using **OAEP (SHA-256)**.
- Pack: `[256 bytes RSA-encrypted AES key][12 bytes GCM IV][AES ciphertext + 16-byte GCM tag]`.
- Any single-bit modification causes AES-GCM tag verification to fail. See `app/crypto/hybrid_crypto.py`.

### Problem 2: The duplicate-storm
**Solution: Atomic check-and-set on `SHA-256(ciphertext)`.**
- Hashing the ciphertext (not `packetId`, which intermediates could rewrite) lets the backend reject duplicates *before* spending CPU on RSA decryption.
- `IdempotencyService.claim()` uses a mutex-guarded check-and-set (`threading.Lock` + `dict`), and `transactions.packet_hash` enforces uniqueness at the database level as defense in depth.

### Problem 3: Replay attacks
**Solution: Nonce + signedAt freshness window inside the encrypted payload.**
- `signedAt` rejects packets older than 24 hours (`upi.mesh.packet-max-age-seconds` / `UPI_MESH_PACKET_MAX_AGE_SECONDS`).
- `nonce` ensures two legitimate identical payments produce distinct ciphertexts and hashes, while exact replays are caught by the idempotency cache.

---

## File-by-file walkthrough

```
offline-upi/
├── pyproject.toml                       Project metadata & pytest config
├── requirements.txt                     Python dependencies
├── LICENSE                              MIT License (Ashwin Sharma)
├── README.md                            This documentation
├── app/
│   ├── main.py                          FastAPI entry point, lifespan & background eviction
│   ├── config.py                        Environment-backed runtime settings
│   ├── database.py                      SQLAlchemy engine, sessions & SQLite write lock
│   ├── container.py                     Singleton service wiring
│   ├── models/
│   │   ├── entities.py                  SQLAlchemy ORM: Account (@version), Transaction (unique idx)
│   │   └── schemas.py                   Pydantic wire & API schemas
│   ├── crypto/
│   │   ├── server_key_holder.py         Generates RSA-2048 keypair on startup
│   │   └── hybrid_crypto.py             RSA-OAEP + AES-256-GCM encrypt/decrypt + SHA-256 hash
│   ├── services/
│   │   ├── virtual_device.py            Thread-safe simulated phone packet store
│   │   ├── mesh_simulator.py            Gossip protocol across virtual devices
│   │   ├── idempotency.py               Thread-safe in-memory idempotency cache + TTL eviction
│   │   ├── settlement.py                Transactional debit/credit + ledger recording
│   │   ├── bridge_ingestion.py          Pipeline: hash -> claim -> decrypt -> freshness -> settle
│   │   └── demo_service.py              Seeds 4 demo accounts & builds encrypted packets
│   ├── routes/
│   │   ├── api.py                       All /api/* REST endpoints
│   │   └── dashboard.py                 Serves dashboard HTML at /
│   └── templates/
│       └── dashboard.html               Interactive dark-themed demo UI
└── tests/
    ├── test_idempotency_concurrency.py  3-bridge race test, tamper rejection, crypto round-trip
    └── test_api_flow.py                 End-to-end HTTP TestClient flow
```

---

## API reference

| Method | Path | What it does |
|---|---|---|
| GET | `/` | Dashboard HTML |
| GET | `/docs` | FastAPI interactive Swagger UI |
| GET | `/api/server-key` | Server's RSA public key (Base64 DER) |
| GET | `/api/accounts` | All accounts and balances |
| GET | `/api/transactions` | Last 20 transactions |
| GET | `/api/mesh/state` | Current state of every virtual device |
| POST | `/api/demo/send` | Simulate sender phone — encrypt + inject packet |
| POST | `/api/mesh/gossip` | Run one round of gossip across the mesh |
| POST | `/api/mesh/flush` | Bridges with internet upload to backend (parallel via ThreadPoolExecutor) |
| POST | `/api/mesh/reset` | Clear mesh + idempotency cache |
| POST | `/api/bridge/ingest` | **Production endpoint.** Bridges POST `MeshPacket` here |

### Request format for `/api/bridge/ingest`

```http
POST /api/bridge/ingest
Content-Type: application/json
X-Bridge-Node-Id: phone-bridge-42
X-Hop-Count: 3

{
  "packetId": "550e8400-e29b-41d4-a716-446655440000",
  "ttl": 2,
  "createdAt": 1730000000000,
  "ciphertext": "base64-encoded-RSA-and-AES-blob"
}
```

Response:
```json
{
  "outcome": "SETTLED",
  "packetHash": "a3f8c9...",
  "reason": null,
  "transactionId": 42
}
```

---

## Tests

Run all tests:
```powershell
.\.venv\Scripts\pytest.exe -v
```

Included tests:
- `test_encrypt_decrypt_round_trip` — verifies hybrid RSA-OAEP + AES-GCM encryption symmetry.
- `test_tampered_ciphertext_is_rejected` — modifies ciphertext and verifies `INVALID` (`decryption_failed`).
- `test_single_packet_delivered_by_three_bridges_settles_exactly_once` — 3 threads hit `ingest()` simultaneously; asserts 1 `SETTLED`, 2 `DUPLICATE_DROPPED`, and exact single balance movement.
- `test_full_demo_http_flow` — end-to-end FastAPI `TestClient` flow through `/api/demo/send`, `/api/mesh/gossip`, `/api/mesh/flush`, `/api/accounts`, and `/api/transactions`.

---

## What's NOT real (and what would change for production)

| What's in the demo | What it would be in production |
|---|---|
| SQLite in-memory DB | PostgreSQL / MySQL with replicas |
| `threading.Lock` + `dict` idempotency | Redis with `SET NX EX` |
| RSA keypair regenerated on startup | Private key in HSM (AWS KMS / Vault); public key cached on devices |
| Server-side `DemoService.create_packet()` | Client-side encryption in Android/Kotlin mobile app |
| Software-simulated mesh (`MeshSimulatorService`) | Real BLE GATT or Wi-Fi Direct between phones |
| Local account ledger | Integration with NPCI / bank core |
| No auth on `/api/bridge/ingest` | Mutual TLS or signed bridge-node certificates |

---

## Honest limitations of the concept

1. **No offline balance proof:** The receiver sees an encrypted packet, not guaranteed bank funds. If the sender's account is empty when uploaded, settlement is `REJECTED` (unlike UPI Lite's pre-funded hardware wallet).
2. **Offline double-spend risk:** An offline sender with ₹500 could send two packets to two people; whichever reaches the backend first settles and the second is `REJECTED`.
3. **Real-world Bluetooth constraints:** Background BLE advertising/GATT connections are heavily throttled on modern Android and iOS.

---

## Troubleshooting

- **`python` opens Microsoft Store on Windows:** Use the explicit `.venv\Scripts\python.exe` or `.venv\Scripts\uvicorn.exe` inside the project folder.
- **Port 8080 already in use:** Set `$env:UPI_MESH_PORT="8081"` (PowerShell) or pass `--port 8081` to `uvicorn`.

---

## License

MIT License — Copyright (c) 2026 Ashwin Sharma ([sharmaashwin880@gmail.com](mailto:sharmaashwin880@gmail.com))
