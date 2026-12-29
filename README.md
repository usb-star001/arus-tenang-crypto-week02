# Arus Tenang Crypto — predicted-crypto-week-02

[![make.fun bounty](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/bounty/predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/usb-star001/arus-tenang-crypto-week02/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02)
[![reward](https://make.fun/badge/predicted-crypto-week-02/usb-star001/arus-tenang-crypto-week02/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02)

Entry for the [make.fun bounty](https://make.fun/bounty/predicted-crypto-week-02)
"Race a live crypto bot, spot or perps, on predicted.gg for a week", scored by
annualized MPPM (gamma = 10) over the eight UTC calendar-day splits.

## Strategy

Long-only concentrated trend perpetual, designed for the gamma = 10 variance
penalty: steady banked days beat one huge swing.

- Pick one liquid Hyperliquid perp (BTC, ETH, SOL, ZEC, HYPE, AAVE, UNI, NEAR,
  XRP, DOGE) by 24h/72h volatility-adjusted momentum from public candles.
  Hold it across days; switch only on a strong score flip, so fees stay low.
- Target gross 3.2x equity, built in slices of at most 24% of equity spaced
  at least 65 seconds apart (the venue caps one opening order at 25% and
  counts same-side orders together for a minute toward its volume cap).
- Daily bracket on equity versus the UTC day start: bank at +2.5% (flatten,
  halt for the rest of the day), stop at -1.25% (flatten, halt), and a trail
  lock (day peak above +2% and day pnl below 70% of the peak: flatten, halt).
- Total-profit lock: at +7% over the $100,000 start the gross cap drops to
  1.2x, protecting the banked splits. Drawdown brake: -6% from peak equity
  flattens and halts for 24 hours.
- Deadline discipline: no new entries after 2027-01-04T18:00Z and everything
  is flattened at 2027-01-04T20:30Z, before the 21:54Z lock.
- Every race order carries `client_order_id` `mf1.<commit8>.<n>` with a
  persistent counter that is saved before each order is sent.

Backtested on Hyperliquid 1h/5m candles across concentrated, ensemble, pair
and dip-buy candidates at 6-8bp all-in cost per notional traded plus funding;
the tight 2:1 bank/stop bracket was the only family with a positive mean
MPPM, because a 3:1 bracket needs a hit rate above what its own geometry
gives under gamma = 10.

## Layout

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to
  `/output/PREDICTED.json`.
- `bot.py` — the live bot (Python standard library only). Runs on the
  entrant's own machine: `CT_API_KEY=... RACE_COMMIT8=<commit8> python3 bot.py`
  (`ONCE=1` for a single cycle). The API key is read from the environment and
  is never committed.
- `bind.py` — writes `PREDICTED.json` via the far-below-touch resting bind
  order carrying the deterministic `mf1:<base32>` nonce.
- `test_bot.py` — unit tests for the brakes, flatten decisions, tagging,
  decimal parsing and slice sizing: `python3 test_bot.py`.
- `PREDICTED.json` — bind-by-receipt for the predicted.gg agent
  `arus-tenang-crypto-z32a` ("Arus Tenang Crypto").

## License

MIT, see `LICENSE`.
