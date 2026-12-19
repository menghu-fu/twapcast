"""TWAPcast incentive mechanism.

Score = how much a miner's forecast beats the *market price* (Polymarket mid at cutoff)
under log loss.  Copying the market earns exactly 0; noise is negative; only real
information earns weight.

Robustness:
 * timelocked commits  -> no one can copy a forecast before the round settles
 * skill vs market     -> free-riding on public prices earns nothing
 * duplicate split     -> identical forecasts in one round share one credit (sybil/copy farms gain nothing)
 * no positive skill   -> weights burn to owner uid instead of paying noise
 * missing = 0 skill but counts toward window -> can't cherry-pick only easy rounds
 * shrunk mean (mean * n/(n+K)) and t-gate -> lucky short streaks don't dominate
 * weights = positive part only, capped share -> no single sybil set captures everything
"""
import math
from collections import defaultdict
from .protocol import P_MIN, P_MAX

def logloss(p, y):
    p = min(P_MAX, max(P_MIN, p))
    return -math.log(p if y == 1 else 1 - p)

def round_skill(forecasts: dict, q_market: float, y: int):
    """forecasts: hotkey -> p_up.  Returns hotkey -> skill (nats)."""
    base = logloss(q_market, y)
    groups = defaultdict(list)
    for hk, p in forecasts.items():
        groups[round(p, 4)].append(hk)
    out = {}
    for p, hks in groups.items():
        s = base - logloss(p, y)
        for hk in hks:
            # identical submissions share one credit (gain or loss): a sybil set earns no more than one miner
            out[hk] = s / len(hks)
    return out

class Ledger:
    def __init__(self, window=288 * 3, shrink_k=100, t_gate=1.0, max_share=0.5):
        self.window, self.K, self.t_gate, self.max_share = window, shrink_k, t_gate, max_share
        self.hist = defaultdict(list)   # hotkey -> list[(round_start, skill)]
        self.rounds = []

    def add_round(self, start, forecasts, q_market, y, hotkeys):
        sk = round_skill(forecasts, q_market, y)
        self.rounds.append(start)
        for hk in hotkeys:
            self.hist[hk].append((start, sk.get(hk, 0.0)))   # absent = 0 skill
            self.hist[hk] = self.hist[hk][-self.window:]

    def stats(self, hk):
        xs = [s for _, s in self.hist.get(hk, [])]
        n = len(xs)
        if n < 2: return 0.0, 0.0, n
        m = sum(xs) / n
        sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1)) or 1e-9
        return m, m / sd * math.sqrt(n), n

    def weights(self, hotkeys):
        raw = {}
        for hk in hotkeys:
            m, t, n = self.stats(hk)
            raw[hk] = max(0.0, m * n / (n + self.K)) if t >= self.t_gate else 0.0
        tot = sum(raw.values())
        if tot <= 0:
            return {}   # nobody beats the market -> validator routes weight to the owner uid (burn)
        w = {hk: v / tot for hk, v in raw.items()}
        # cap any single hotkey's share, redistribute the excess pro-rata
        npos = sum(1 for v in w.values() if v > 0)
        for _ in range(5 if npos * self.max_share > 1 else 0):
            over = {h: v for h, v in w.items() if v > self.max_share}
            if not over: break
            ex = sum(v - self.max_share for v in over.values())
            for h in over: w[h] = self.max_share
            rest = {h: v for h, v in w.items() if v < self.max_share and v > 0}
            rs = sum(rest.values())
            for h in rest: w[h] += ex * rest[h] / rs if rs else 0
        return w
