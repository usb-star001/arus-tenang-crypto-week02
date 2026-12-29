"""Arus Tenang Crypto — live bot for predicted-crypto-week-02 (Python stdlib only).

Long-only concentrated trend perpetual on predicted.gg:
- Pick one liquid perp by 24h/72h volatility-adjusted momentum (Hyperliquid
  public candles), hold it across days, switch only on a strong score flip.
- Target gross 3.2x equity, built in <=24%-of-equity slices >=65s apart
  (venue caps one opening order at 25% and counts same-side orders for a
  minute toward the volume cap).
- Daily bracket on equity vs UTC day start: bank +2.5% (flatten, halt rest of
  day), stop -1.25% (flatten, halt rest of day), trail lock (day peak > +2%
  and day pnl falls below 70% of peak -> flatten, halt rest of day).
- Total-profit lock: equity >= +7% over start -> gross cap 1.2x.
- Drawdown brake: equity <= peak -6% -> flatten, halt 24h.
- Deadline: no new entries after 2027-01-04T18:00Z, flatten all at 20:30Z.
Every order is tagged mf1.<commit8>.<n> with a persistent counter.

Env: CT_API_KEY, RACE_COMMIT8, STATE_PATH, ONCE=1 for a single cycle.
Never commit the API key; it is read from the environment only.
"""
from __future__ import annotations

import json
import math
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
HL = "https://api.hyperliquid.xyz/info"
UA = "arus-tenang-crypto-week02"
BASKET = ["BTC", "ETH", "SOL", "ZEC", "HYPE", "AAVE", "UNI", "NEAR", "XRP", "DOGE"]
GROSS = 3.2
BANK = 0.025
STOP = 0.0125
TRAIL_ARM = 0.02
TRAIL_KEEP = 0.70
LOCK_TOTAL = 0.07
LOCK_GROSS = 1.2
DD_HALT = 0.06
SLICE_FRAC = 0.24
SLICE_GAP_SEC = 65
MIN_SCORE = 0.20
START_EQUITY = 100000.0
NO_ENTRY_AFTER = datetime(2027, 1, 4, 18, 0, tzinfo=timezone.utc)
FLATTEN_AT = datetime(2027, 1, 4, 20, 30, tzinfo=timezone.utc)


def fnum(value, default=0.0):
    """Parse a venue decimal (string or number) to float; never abs() a str."""
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def tag(commit8: str, n: int) -> str:
    return f"mf1.{commit8}.{n}"


def decide(day_pnl: float, day_peak: float, equity: float, peak_equity: float,
           halted: bool, now: datetime, has_position: bool) -> str:
    """Pure brake decision: 'flatten_halt_day' | 'flatten_halt_24h' |
    'flatten_deadline' | 'hold' | 'enter'."""
    if now >= FLATTEN_AT:
        return "flatten_deadline" if has_position else "hold"
    if equity > 0 and peak_equity > 0 and equity / peak_equity - 1 <= -DD_HALT:
        return "flatten_halt_24h" if has_position else "hold"
    if halted:
        return "flatten_halt_day" if has_position else "hold"
    if has_position:
        if day_pnl <= -STOP:
            return "flatten_halt_day"
        if day_pnl >= BANK:
            return "flatten_halt_day"
        if day_peak > TRAIL_ARM and day_pnl < day_peak * TRAIL_KEEP:
            return "flatten_halt_day"
        return "hold"
    if now >= NO_ENTRY_AFTER:
        return "hold"
    return "enter"


def target_gross(equity: float, gross_cap: float) -> float:
    gross = min(GROSS, gross_cap)
    if equity >= START_EQUITY * (1 + LOCK_TOTAL):
        gross = min(gross, LOCK_GROSS)
    return gross


def slice_notional(equity: float, current_notional: float, gross: float) -> float:
    """Next opening slice in USD; 0 when at/above target or slice too small."""
    if equity <= 0 or gross <= 0:
        return 0.0
    remaining = gross * equity - current_notional
    if remaining < 0.05 * equity:
        return 0.0
    slice_usd = min(SLICE_FRAC * equity, remaining)
    # Dust slices waste a tagged order and a fill slot; skip anything tiny.
    return slice_usd if slice_usd >= 500.0 else 0.0


def score_closes(closes: list[float]) -> float | None:
    """24h/72h vol-adjusted momentum from hourly closes (oldest first)."""
    if len(closes) < 73 or closes[-1] <= 0:
        return None
    total = 0.0
    for lookback in (24, 72):
        if closes[-1 - lookback] <= 0:
            return None
        rets = [math.log(closes[j] / closes[j - 1])
                for j in range(len(closes) - lookback, len(closes))
                if closes[j] > 0 and closes[j - 1] > 0]
        if len(rets) < lookback * 0.8:
            return None
        vol = statistics.pstdev(rets) * math.sqrt(lookback) or 1e-9
        total += math.log(closes[-1] / closes[-1 - lookback]) / vol
    return total / 2


def vol_1h(closes: list[float]) -> float:
    rets = [math.log(closes[j] / closes[j - 1])
            for j in range(max(1, len(closes) - 72), len(closes))
            if closes[j] > 0 and closes[j - 1] > 0]
    return statistics.pstdev(rets) if len(rets) > 10 else 0.0


def http_json(url: str, payload=None, api_key: str | None = None, timeout=30):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Accept": "application/json", "Content-Type": "application/json", "User-Agent": UA}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = Request(url, data=data, headers=headers,
                  method="POST" if payload is not None else "GET")
    try:
        with urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except HTTPError as exc:
        body = exc.read().decode(errors="replace")
        raise RuntimeError(f"HTTP {exc.code} {url}: {body[:500]}") from exc


class Bot:
    def __init__(self):
        self.key = os.environ["CT_API_KEY"]
        self.commit8 = os.environ["RACE_COMMIT8"].lower()
        if len(self.commit8) != 8:
            raise RuntimeError("RACE_COMMIT8 must be 8 hex chars")
        self.state_path = Path(os.environ.get("STATE_PATH", "bot-state.json"))
        self.state = self._load()
        self.scores: dict[str, float] = {}
        self.scores_at = 0.0
        self.prices: dict[str, float] = {}

    def _load(self) -> dict:
        if self.state_path.exists():
            try:
                return json.loads(self.state_path.read_text())
            except Exception:
                pass
        return {"counter": int(time.time()), "coin": None, "day": None,
                "day_start_equity": None, "day_peak_pnl": 0.0, "halted_day": None,
                "halt_until": 0, "peak_equity": START_EQUITY, "gross_cap": GROSS,
                "last_slice_ts": 0}

    def save(self):
        self.state_path.write_text(json.dumps(self.state, indent=1))

    def log(self, msg: str):
        print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)

    def refresh_scores(self):
        if time.time() - self.scores_at < 900 and self.scores:
            return
        end = int(time.time() * 1000)
        start = end - 100 * 3600 * 1000
        scores, prices = {}, {}
        for coin in BASKET:
            try:
                rows = http_json(HL, {"type": "candleSnapshot", "req": {
                    "coin": coin, "interval": "1h", "startTime": start, "endTime": end}})
                closes = [fnum(r["c"]) for r in rows]
                s = score_closes(closes)
                if s is not None and vol_1h(closes) >= 0.004:
                    scores[coin] = s
                if closes:
                    prices[coin] = closes[-1]
            except Exception as exc:
                self.log(f"score fetch {coin} failed: {exc}")
        if scores:
            self.scores, self.prices, self.scores_at = scores, prices, time.time()
            ranked = sorted(scores.items(), key=lambda kv: -kv[1])
            self.log("scores " + " ".join(f"{c}:{s:+.2f}" for c, s in ranked))

    def pick_coin(self) -> str | None:
        if not self.scores:
            return self.state.get("coin")
        cur = self.state.get("coin")
        ranked = sorted(self.scores.items(), key=lambda kv: -kv[1])
        # Hold the current coin while its trend is intact (score >= MIN_SCORE
        # and within 0.35 of the leader); switch only on a strong flip.
        if cur and self.scores.get(cur, -9) >= MIN_SCORE and \
                ranked[0][1] - self.scores[cur] <= 0.35:
            return cur
        if ranked[0][1] >= MIN_SCORE:
            return ranked[0][0]
        return None

    def place(self, symbol: str, side: str, qty: str | None = None,
              notional: str | None = None) -> dict:
        self.state["counter"] = int(self.state["counter"]) + 1
        body = {"client_order_id": tag(self.commit8, self.state["counter"]),
                "symbol": symbol, "asset_class": "crypto", "side": side,
                "type": "market", "time_in_force": "gtc"}
        if qty is not None:
            body["qty"] = qty
        if notional is not None:
            body["notional"] = notional
        self.save()  # counter persisted before sending: never reuse an id
        out = http_json(f"{API}/v1/orders", body, self.key)
        order = out.get("order", {}) if isinstance(out, dict) else {}
        self.log(f"order {body['client_order_id']} {side} {symbol} "
                 f"qty={qty} notional={notional} status={order.get('status')} "
                 f"filled_qty={order.get('filled_qty')}")
        return out

    def flatten(self, positions: list[dict]):
        for pos in positions:
            qty = fnum(pos.get("qty"))
            if qty == 0:
                continue
            side = "sell" if qty > 0 else "buy"
            # Exact qty text from the venue closes the whole position.
            self.place(pos["symbol"], side, qty=str(abs(qty)) if qty < 0 else str(pos.get("qty")))

    def cycle(self):
        now = datetime.now(timezone.utc)
        today = now.date().isoformat()
        account = http_json(f"{API}/v1/account", api_key=self.key)
        equity = fnum(account.get("equity"))
        if equity <= 0:
            raise RuntimeError(f"bad equity {account.get('equity')!r}")
        pos_doc = http_json(f"{API}/v1/positions", api_key=self.key)
        positions = [p for p in pos_doc.get("items", []) if fnum(p.get("qty")) != 0]
        st = self.state
        if st.get("day") != today:
            st.update(day=today, day_start_equity=equity, day_peak_pnl=0.0)
            if st.get("halted_day") != today:
                st["halted_day"] = None
            self.log(f"new UTC day {today} start_equity={equity:.2f}")
        day_start = fnum(st.get("day_start_equity"), equity)
        day_pnl = equity / day_start - 1 if day_start > 0 else 0.0
        st["day_peak_pnl"] = max(fnum(st.get("day_peak_pnl")), day_pnl)
        st["peak_equity"] = max(fnum(st.get("peak_equity"), equity), equity)
        halted = st.get("halted_day") == today or time.time() < fnum(st.get("halt_until"))
        action = decide(day_pnl, fnum(st["day_peak_pnl"]), equity,
                        fnum(st["peak_equity"]), halted, now, bool(positions))
        self.log(f"equity={equity:.2f} day_pnl={day_pnl*100:+.3f}% "
                 f"peak_day={fnum(st['day_peak_pnl'])*100:+.3f}% action={action} "
                 f"pos={[(p['symbol'], p.get('qty')) for p in positions]}")
        if action.startswith("flatten"):
            self.flatten(positions)
            if action == "flatten_halt_day":
                st["halted_day"] = today
            elif action == "flatten_halt_24h":
                st["halt_until"] = time.time() + 24 * 3600
                st["peak_equity"] = equity  # re-arm after the halt
            self.save()
            return
        if action != "enter" and not positions:
            self.save()
            return
        # Hold or enter: manage toward target gross on the chosen coin.
        self.refresh_scores()
        coin = self.pick_coin()
        if coin is None:
            if positions:
                self.log("no coin passes min score; flattening")
                self.flatten(positions)
            self.save()
            return
        symbol = f"{coin}-PERP.HYPERLIQUID"
        # Flatten anything that is not the chosen symbol.
        others = [p for p in positions if p["symbol"] != symbol]
        if others:
            self.flatten(others)
            positions = [p for p in positions if p["symbol"] == symbol]
            self.save()
            return  # rebuild next cycle, after the close settles
        if st.get("coin") != coin:
            st["coin"] = coin
            self.log(f"chosen coin {coin} score={self.scores.get(coin)}")
        current_notional = sum(abs(fnum(p.get("market_value"))) or
                               abs(fnum(p.get("qty")) * fnum(p.get("mark_price")))
                               for p in positions)
        gross = target_gross(equity, fnum(st.get("gross_cap"), GROSS))
        want = slice_notional(equity, current_notional, gross)
        if want > 0 and time.time() - fnum(st.get("last_slice_ts")) >= SLICE_GAP_SEC:
            try:
                self.place(symbol, "buy", notional=f"{want:.2f}")
                st["last_slice_ts"] = time.time()
            except RuntimeError as exc:
                msg = str(exc)
                self.log(f"slice refused: {msg}")
                if "notional" in msg.lower() and self.prices.get(coin):
                    qty = want / self.prices[coin]
                    self.place(symbol, "buy", qty=f"{qty:.6f}")
                    st["last_slice_ts"] = time.time()
                elif any(k in msg.lower() for k in ("margin", "size_cap", "buying", "leverage")):
                    st["gross_cap"] = max(0.5, fnum(st.get("gross_cap"), GROSS) * 0.8)
                    st["last_slice_ts"] = time.time()
                    self.log(f"gross_cap adapted to {st['gross_cap']:.2f}")
                else:
                    st["last_slice_ts"] = time.time()
        elif current_notional > (gross + 0.35) * equity and positions:
            # Over target (profit lock / adapted cap): trim proportionally.
            excess_frac = 1 - gross * equity / current_notional
            pos = positions[0]
            qty = fnum(pos.get("qty"))
            trim = qty * excess_frac
            if trim > 0:
                self.place(symbol, "sell", qty=f"{trim:.6f}")
        self.save()


def main() -> int:
    bot = Bot()
    bot.log(f"starting commit8={bot.commit8} once={os.environ.get('ONCE')}")
    while True:
        try:
            bot.cycle()
        except Exception as exc:
            bot.log(f"cycle error: {exc}")
        if os.environ.get("ONCE") == "1":
            return 0
        time.sleep(60)


if __name__ == "__main__":
    raise SystemExit(main())
