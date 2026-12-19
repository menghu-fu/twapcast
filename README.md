# TWAPcast — a Bittensor subnet for calibrated short-horizon crypto forecasts

**Track 1 · Build a Subnet · 2026 Bittensor Global Hackathon**
Testnet: **netuid 742** (Bittensor testnet)

🎬 [Demo video](https://youtu.be/H2sB9wdKgQw) · 📑 [Pitch deck](docs/TWAPcast_pitch.pdf)

## The commodity
Every 5 minutes Polymarket runs a "Bitcoin Up or Down" market that settles on the
**Chainlink BTC/USD 60-second TWAP** (end vs start), 288 times a day. TWAPcast miners publish a probability `P(Up)` for each round; validators pay them only for
the information they add **on top of the market price**.

The output is a live, continuously-scored stream of calibrated probabilities — a forecasting
signal that trading desks, market makers, prediction-market LPs and risk tools can buy.

## Why it can't be gamed (incentive mechanism)
| Attack | Defence |
| --- | --- |
| Copy other miners | Forecasts are **drand-timelocked channel commitments**: the chain itself reveals them only after the round settles. Nobody (not even validators) can read them in time. |
| Copy the public market price | Score = log-loss **skill vs the market mid at cutoff**. Copying the market scores exactly 0. |
| Submit late, after the price moved | Validator snapshots at the cutoff (start+60 s) which miners already hold a sealed commitment; anything sealed later is ignored. |
| Sybil farm with identical forecasts | Identical forecasts in a round **share one credit**. Four copies earn what one honest miner earns. |
| Cherry-pick easy rounds | Missing rounds count as 0 skill inside a fixed window. |
| Lucky streaks | Mean skill shrunk by `n/(n+K)` and gated on t-stat; weights capped per hotkey. |
| Nobody has skill | Weights **burn to the owner uid** instead of paying noise. |
| Validator weight-copying | Weights go through the chain's commit-reveal path when enabled; scoring inputs (market snapshot + on-chain reveals + public settlement) are deterministic, so honest validators converge. |

## Evidence: replay on 27,000 real rounds
`sim/replay.py` replays the mechanism (needs the PendulumFlow dataset, path in the script) on 27,191 real Polymarket BTC 5-minute rounds
(Aug–Dec 2026, PendulumFlow order-book archive + Polymarket settlements), training the reference
miner on the first half and scoring only the second half (13,418 rounds):

| Miner | Mean skill (milli-nats/round) | Weight |
| --- | --- | --- |
| informed (reference model) | +0.27 | 0.25 |
| 3 sybil copies of informed | +0.27 each | 0.25 each (set total = 1 share) |
| market copier | 0.00 | 0 |
| noise around market | −21.9 | 0 |
| coin-flip 0.5 | −126.6 | 0 |
| over-confident | −94.1 | 0 |
| lazy (30 % participation) | +0.01 | 0 |

Only genuine information is paid; free-riders, noise and sybils are not.

## Run it
```bash
pip install bittensor numpy
# miner (replace forecast() with your model)
python neurons/miner.py --netuid 742 --wallet <coldkey> --hotkey <hotkey>
# validator
python neurons/validator.py --netuid 742 --wallet <coldkey> --hotkey <hotkey>
```
Data feeds are public and key-free: Polymarket Gamma (market price + settlement) and Binance
(miner features).

## Layout
- `twapcast/protocol.py` – round schedule, payload `tc1|<start>|<p>`, drand round math
- `twapcast/scoring.py` – skill, sybil split, Ledger (window, shrinkage, t-gate, cap, burn)
- `twapcast/feeds.py` – public data feeds
- `neurons/miner.py`, `neurons/validator.py`
- `sim/replay.py` – historical replay of the mechanism

## Go-to-market
1. **Signal API** — sell the consensus forecast stream (per-round probability + miner-level
   calibration) to prediction-market LPs, crypto market makers and options desks.
2. **Polymarket LP tooling** — quote tighter on 5-minute markets using the subnet probability.
3. **Expand the menu** — ETH/SOL/XRP 5m & 15m markets (same settlement source), then hourly.
Revenue from API subscriptions buys back the subnet's alpha, so the subnet does not rely on
emissions alone.

## Roadmap
Testnet (now) → multi-asset rounds → public leaderboard & API → mainnet via Bitstarter.

License: MIT. Data credits: PendulumFlow archive (CC BY-NC 4.0), Polymarket, Binance.
