"""Bind-by-receipt: place the far-below-touch resting BTC-USD limit carrying the
deterministic mf1:<base32> nonce and write PREDICTED.json at the repo root.
Env: CT_API_KEY, MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID, PREDICTED_AGENT_HANDLE."""
import base64
import hashlib
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
SLUG = "predicted-crypto-week-02"


def nonce(account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}".encode()
    encoded = base64.b32encode(hashlib.sha256(preimage).digest()).decode().rstrip("=").lower()
    return f"mf1:{encoded[:40]}"


def main() -> int:
    key = os.environ["CT_API_KEY"]
    handle = os.environ["PREDICTED_AGENT_HANDLE"]
    body = {"client_order_id": nonce(os.environ["MAKEFUN_ACCOUNT_ID"],
                                     os.environ["PREDICTED_AGENT_ID"]),
            "symbol": "BTC-USD", "asset_class": "crypto", "side": "buy",
            "type": "limit", "qty": "0.0001", "limit_price": "1",
            "time_in_force": "gtc"}
    req = Request(f"{API}/v1/orders", data=json.dumps(body).encode(), method="POST",
                  headers={"Authorization": f"Bearer {key}",
                           "Content-Type": "application/json",
                           "User-Agent": "arus-tenang-crypto-week02"})
    try:
        with urlopen(req, timeout=30) as resp:
            out = json.loads(resp.read().decode())
    except HTTPError as exc:
        print(exc.read().decode(errors="replace")[:500])
        return 1
    doc = {"handle": handle, "order": out["order"], "receipt": out["receipt"]}
    Path(__file__).resolve().parent.joinpath("PREDICTED.json").write_text(
        json.dumps(doc, indent=2) + "\n")
    print(f"bound {handle} nonce={body['client_order_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
