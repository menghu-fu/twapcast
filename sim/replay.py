"""Replay the incentive mechanism on 27k real Polymarket BTC 5m rounds (Aug-Dec 2026,
PendulumFlow order books + Gamma settlements) with synthetic miner strategies."""
import numpy as np, sys, json
sys.path.insert(0, '.')
from twapcast.scoring import Ledger, round_skill, logloss
D = np.load('/workspace/work/pf/pfdense.npz', allow_pickle=True)
A0, A1, UP, MV, start = D['A0'], D['A1'], D['UP'], D['MVp'], D['start']
C = 60
q = (A0[:, C] + (1 - A1[:, C])) / 2
ok = ~np.isnan(q) & ~np.isnan(UP) & ~np.isnan(MV[:, C]) & (q > 0.02) & (q < 0.98)
q, y, mv, st = q[ok], UP[ok].astype(int), MV[ok, C], start[ok]
n = len(q); half = n // 2
lg = lambda p: np.log(p / (1 - p)); sg = lambda z: 1 / (1 + np.exp(-z))
# "informed" miner: logistic recalibration of market + Binance TWAP move, fit on first half only
from numpy.linalg import lstsq
def fit(X, y, it=300, lr=0.5):
    w = np.zeros(X.shape[1])
    for _ in range(it):
        p = sg(X @ w); w -= lr * X.T @ (p - y) / len(y)
    return w
X = np.c_[lg(q), np.tanh(mv / 50), np.ones(n)]
w = fit(X[:half], y[:half]); p_inf = sg(X @ w)
rng = np.random.default_rng(7)
miners = {
  'informed': p_inf,
  'sybil_1': p_inf, 'sybil_2': p_inf, 'sybil_3': p_inf,          # 3 copies of the informed miner
  'market_copier': q,
  'noise': np.clip(q + rng.normal(0, 0.08, n), 0.02, 0.98),
  'coinflip_50': np.full(n, 0.5),
  'overconfident': sg(2.5 * lg(q)),
  'lazy_informed': p_inf,   # only submits 30% of rounds (cherry-picking test)
}
lazy = rng.random(n) < 0.3
hk = list(miners)
L = Ledger()
for i in range(half, n):           # evaluate only out-of-sample half
    f = {m: float(miners[m][i]) for m in hk if not (m == 'lazy_informed' and not lazy[i])}
    L.add_round(int(st[i]), f, float(q[i]), int(y[i]), hk)
W = L.weights(hk); W = {m: W.get(m, 0.0) for m in hk}
print('OOS rounds', n - half, 'informed coef', np.round(w, 3))
print(f"{'miner':15s} {'mean skill(mnats)':>18s} {'t':>6s} {'weight':>7s}")
res = {}
for m in hk:
    mu, t, k = L.stats(m)
    res[m] = dict(skill_mnats=round(mu * 1000, 3), t=round(t, 2), weight=round(W[m], 3))
    print(f"{m:15s} {mu*1000:18.3f} {t:6.2f} {W[m]:7.3f}")
# raw (unsplit) log-loss improvement of informed vs market
d = np.array([logloss(q[i], y[i]) - logloss(p_inf[i], y[i]) for i in range(half, n)])
print('informed raw skill', d.mean() * 1000, 'mnats, t', d.mean() / d.std() * np.sqrt(len(d)))
json.dump(res, open('sim/replay_result.json', 'w'), indent=1)
