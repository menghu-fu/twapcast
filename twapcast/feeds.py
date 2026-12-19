"""Public data feeds (no keys): Polymarket Gamma/CLOB for market price + settlement,
Binance for BTC spot (miner feature)."""
import json, urllib.request, time
UA = {"User-Agent": "twapcast/0.1"}
def _get(url, timeout=10):
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout))

def market(start):
    d = _get(f"https://gamma-api.polymarket.com/markets?slug=btc-updown-5m-{start}&closed=true") or \
        _get(f"https://gamma-api.polymarket.com/markets?slug=btc-updown-5m-{start}")
    if not d: return None
    m = d[0]
    tok = json.loads(m["clobTokenIds"]); op = json.loads(m.get("outcomePrices") or "[]")
    y = 1 if op == ["1", "0"] else 0 if op == ["0", "1"] else None
    bb, ba = m.get("bestBid"), m.get("bestAsk")
    mid = (float(bb) + float(ba)) / 2 if bb is not None and ba is not None else None
    return dict(up_token=tok[0], down_token=tok[1], outcome=y, closed=m.get("closed"), mid=mid)

def mid_up(start):
    """Current Polymarket mid for 'Up' (Gamma best bid/ask)."""
    try:
        m = market(start); return m["mid"] if m else None
    except Exception: return None

def binance_klines(sec=120):
    k = _get(f"https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=1s&limit={sec}")
    return [float(x[4]) for x in k]
