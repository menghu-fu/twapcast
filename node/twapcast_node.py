#!/usr/bin/env python3
"""TWAPcast single-process node (testnet): 1 validator + N reference miners in ONE process.

Every 5-minute Polymarket "Bitcoin Up or Down" round:
  t+5..40s   each miner publishes P(Up), drand-timelocked, as an on-chain channel commitment
  t+62s      validator snapshots market mid q and which miners already hold a sealed commitment
  after end  chain reveals forecasts; validator scores log-loss skill vs q against the outcome
  every K scored rounds  validator sets weights; leaderboard.json is written

Network calls (outbound HTTPS/WSS only, no listening ports):
  - Bittensor testnet RPC (via the bittensor SDK)
  - gamma-api.polymarket.com   (market mid + settled outcome, public, no key)
  - data-api.binance.vision    (BTC 1s klines, public, no key)
No real funds, no mainnet. Keys used: testnet-only wallet files under --wallet-path.
"""
import argparse, json, math, os, random, time, urllib.request
from collections import defaultdict

import bittensor as bt
from bittensor.wallet import Wallet

# ---------------- protocol ----------------
ROUND_S, CUTOFF_S, P_MIN, P_MAX, VERSION = 300, 60, 0.02, 0.98, "tc1"
DRAND_GENESIS, DRAND_PERIOD = 1692803367, 3           # drand quicknet (Bittensor timelock beacon)

def round_start(ts): return int(ts // ROUND_S) * ROUND_S
def drand_round_at(ts): return int((ts - DRAND_GENESIS) // DRAND_PERIOD) + 1
def reveal_round_for(start): return drand_round_at(start + ROUND_S + 30)
def channel_for(start): return (start // ROUND_S) % 64
def clip(p): return min(P_MAX, max(P_MIN, float(p)))
def encode(start, p): return f"{VERSION}|{start}|{clip(p):.4f}"
def decode(s):
    try:
        v, st, p = s.strip().split("|")
        p = float(p)
        return (int(st), clip(p)) if v == VERSION and 0 < p < 1 else None
    except Exception:
        return None

# ---------------- public data feeds ----------------
def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "twapcast/0.1"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)

def market(start):
    for q in ("&closed=true", ""):
        d = _get(f"https://gamma-api.polymarket.com/markets?slug=btc-updown-5m-{start}{q}")
        if d: break
    else:
        return None
    m = d[0]
    op = json.loads(m.get("outcomePrices") or "[]")
    y = 1 if op == ["1", "0"] else 0 if op == ["0", "1"] else None
    bb, ba = m.get("bestBid"), m.get("bestAsk")
    mid = (float(bb) + float(ba)) / 2 if bb is not None and ba is not None else None
    return {"mid": mid, "outcome": y}

def model_forecast(start, q):
    """Reference model: market logit + BTC 60s-TWAP drift since round start (fit on Aug-Oct 2026 replay)."""
    k = _get("https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=1s&limit=120")
    px = [float(x[4]) for x in k]
    el = int(time.time()) - start
    now = sum(px[-60:]) / 60
    then = sum(px[-60 - el:-el]) / 60 if 0 < el < 60 else now
    z = 1.023 * math.log(q / (1 - q)) + 0.065 * math.tanh((now - then) / 50)
    return 1 / (1 + math.exp(-z))

# ---------------- scoring ----------------
def logloss(p, y):
    p = clip(p); return -math.log(p if y == 1 else 1 - p)

def round_skill(forecasts, q, y):
    """skill = logloss(market) - logloss(miner); identical forecasts share one credit."""
    base, groups, out = logloss(q, y), defaultdict(list), {}
    for hk, p in forecasts.items(): groups[round(p, 4)].append(hk)
    for p, hks in groups.items():
        for hk in hks: out[hk] = (base - logloss(p, y)) / len(hks)
    return out

def weights_from(hist, hotkeys, window=864, K=20):
    raw = {}
    for hk in hotkeys:
        xs = [s for _, s in hist.get(hk, [])][-window:]
        n = len(xs)
        if n < 2: raw[hk] = 0.0; continue
        m = sum(xs) / n
        raw[hk] = max(0.0, m * n / (n + K))          # shrunk mean, positive part only
    tot = sum(raw.values())
    return {hk: v / tot for hk, v in raw.items() if v > 0} if tot > 0 else {}

# ---------------- chain helpers ----------------
def is_sealed(sub, netuid, hk, start):
    try:
        c = sub.identity.channel_commitment(netuid=netuid, mechid=0, channel=channel_for(start), hotkey_ss58=hk)
        return bool(c and any("TimelockEncrypted" in f for f in (c.fields or [])))
    except Exception:
        return False

def revealed(sub, netuid, hk, start):
    try:
        c = sub.identity.channel_commitment(netuid=netuid, mechid=0, channel=channel_for(start), hotkey_ss58=hk)
    except Exception:
        return None
    for e in reversed(c.revealed or []):
        d = decode(e.get("data", ""))
        if d and d[0] == start: return d[1]
    return None

def log(*a): print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)

# ---------------- main loop ----------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--netuid", type=int, default=742)
    ap.add_argument("--network", default="test")
    ap.add_argument("--wallet-path", required=True)
    ap.add_argument("--coldkey", default="tc")
    ap.add_argument("--validator-hotkey", default="validator")
    ap.add_argument("--miners", default="model:model,copier:market", help="hotkey:strategy,... (model|market|noise)")
    ap.add_argument("--state-dir", required=True)
    ap.add_argument("--weights-every", type=int, default=4)
    ap.add_argument("--owner-uid", type=int, default=0)
    a = ap.parse_args()

    os.makedirs(a.state_dir, exist_ok=True)
    hist_path = os.path.join(a.state_dir, "history.json")
    hist = json.load(open(hist_path)) if os.path.exists(hist_path) else {}
    vw = Wallet(name=a.coldkey, hotkey=a.validator_hotkey, path=a.wallet_path)
    miners = [(Wallet(name=a.coldkey, hotkey=h, path=a.wallet_path), s)
              for h, s in (x.split(":") for x in a.miners.split(",") if x)]
    sub = bt.Subtensor(network=a.network)
    committed, snaps, scored_n = set(), {}, 0
    log("start", "validator", vw.hotkey.ss58_address, "miners", [(w.hotkey_str, s) for w, s in miners])

    while True:
        try:
            now = time.time(); st = round_start(now); el = now - st

            # A) miners commit sealed forecasts
            if 5 <= el < CUTOFF_S - 20 and st not in committed and miners:
                committed.add(st)
                m = market(st); q = (m or {}).get("mid") or 0.5
                pm = model_forecast(st, q)
                for w, strat in miners:
                    p = {"model": pm, "market": q, "noise": clip(q + random.gauss(0, 0.08))}[strat]
                    r = sub.execute(bt.SetChannelCommitment(netuid=a.netuid, mechid=0, channel=channel_for(st),
                                    data=encode(st, p), reveal_round=reveal_round_for(st), max_burn_tao="0"), w,
                                    wait_for_finalization=False)   # inclusion (~12 s) is enough; must land before t+60s
                    log("commit", w.hotkey_str, strat, st, "p=%.4f q=%.4f" % (p, q), "ok" if r.success else f"ERR {r.error.code}")

            # B) validator snapshot at cutoff
            if CUTOFF_S + 2 <= el < CUTOFF_S + 120 and st not in snaps:
                m = market(st)
                if m and m["mid"]:
                    hks = list(sub.subnets.metagraph(netuid=a.netuid).hotkeys)
                    sealed = [hk for hk in hks if is_sealed(sub, a.netuid, hk, st)]
                    snaps[st] = {"q": m["mid"], "sealed": sealed, "hotkeys": hks}
                    log("snapshot", st, "q=%.3f" % m["mid"], "sealed", len(sealed))

            # C) score settled rounds
            for s0 in sorted(snaps):
                if time.time() < s0 + ROUND_S + 75: continue
                m = market(s0)
                if not m or m["outcome"] is None:
                    if time.time() > s0 + 3600: snaps.pop(s0)
                    continue
                snap = snaps.pop(s0)
                f = {hk: p for hk in snap["sealed"] if (p := revealed(sub, a.netuid, hk, s0)) is not None}
                sk = round_skill(f, snap["q"], m["outcome"])
                for hk in snap["hotkeys"]:
                    hist.setdefault(hk, []).append([s0, round(sk.get(hk, 0.0), 6)])   # absent = 0 skill
                    hist[hk] = hist[hk][-864:]
                json.dump(hist, open(hist_path + ".tmp", "w")); os.replace(hist_path + ".tmp", hist_path)
                log("scored", s0, "UP" if m["outcome"] else "DOWN", "q=%.3f" % snap["q"],
                    {hk[:6]: round(p, 3) for hk, p in f.items()})
                scored_n += 1
                if scored_n % a.weights_every == 0:
                    hks = snap["hotkeys"]
                    W = weights_from(hist, hks) or {hks[a.owner_uid]: 1.0}   # nobody beats market -> burn to owner
                    uids = [hks.index(h) for h in W]; ws = [W[h] for h in W]
                    try:
                        r = sub.execute(bt.SetWeights(netuid=a.netuid, uids=uids, weights=ws), vw)
                        msg = "ok" if r.success else f"ERR {r.error.code}"
                    except Exception as e:
                        msg = f"deferred: {str(e)[:100]}"; scored_n -= 1
                    log("set_weights", dict(zip(uids, [round(x, 3) for x in ws])), msg)
                    board = sorted(({"uid": hks.index(hk), "hotkey": hk, "rounds": len(hist.get(hk, [])),
                                     "mean_skill_mnats": round(1000 * sum(x for _, x in hist.get(hk, [])) / max(1, len(hist.get(hk, []))), 3),
                                     "weight": round(W.get(hk, 0.0), 4)} for hk in hks), key=lambda r: -r["weight"])
                    json.dump({"updated": int(time.time()), "netuid": a.netuid, "rows": board},
                              open(os.path.join(a.state_dir, "leaderboard.json"), "w"), indent=1)
            committed = {x for x in committed if x >= st - 3600}
        except Exception as e:
            log("loop error", repr(e)[:200])
            time.sleep(20)
        time.sleep(5)

if __name__ == "__main__":
    main()
