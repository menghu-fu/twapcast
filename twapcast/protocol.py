"""TWAPcast protocol: round schedule, payload format, drand timelock helpers.

A round = one Polymarket "Bitcoin Up or Down" 5-minute market (slug btc-updown-5m-<start>),
settled by Chainlink BTC/USD 60s TWAP at end vs at start.
Miners must publish P(Up) before the round's CUTOFF (start + CUTOFF_S), timelocked so nobody
(validators or other miners) can read it until after the round ends.
"""
import math, time

ROUND_S = 300          # 5-minute markets
CUTOFF_S = 60          # forecasts must be on-chain within first 60 s of the round
P_MIN, P_MAX = 0.02, 0.98
VERSION = "tc1"

# drand quicknet (the beacon Bittensor timelock uses)
DRAND_GENESIS = 1692803367
DRAND_PERIOD = 3

def drand_round_at(ts: float) -> int:
    return int((ts - DRAND_GENESIS) // DRAND_PERIOD) + 1

def round_start(ts: float) -> int:
    return int(ts // ROUND_S) * ROUND_S

def slug(start: int) -> str:
    return f"btc-updown-5m-{start}"

def reveal_round_for(start: int) -> int:
    # reveal only after the market has settled (+30 s margin)
    return drand_round_at(start + ROUND_S + 30)

def channel_for(start: int, n_channels: int = 64) -> int:
    # rotate channels so each write lands in a fresh per-epoch write budget
    return (start // ROUND_S) % n_channels

def encode(start: int, p_up: float) -> str:
    p = min(P_MAX, max(P_MIN, float(p_up)))
    return f"{VERSION}|{start}|{p:.4f}"

def decode(s: str):
    try:
        v, st, p = s.strip().split("|")
        if v != VERSION: return None
        p = float(p)
        if not (0 < p < 1) or math.isnan(p): return None
        return int(st), min(P_MAX, max(P_MIN, p))
    except Exception:
        return None
