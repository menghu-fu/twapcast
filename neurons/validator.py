"""TWAPcast validator.
Per 5-min round:
  1. at the cutoff (start+60s) snapshot the market price q = Polymarket mid for "Up";
  2. after settlement, read every miner's drand-timelocked channel commitment for that round
     (revealed by the chain itself, so the validator cannot peek early either);
  3. score log-loss skill vs q against the Polymarket/Chainlink-TWAP outcome;
  4. every --weights-every rounds set weights from the Ledger (shrunk, t-gated, sybil-split).
State is persisted so restarts don't reset scores."""
import argparse, json, os, sys, time, pickle
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bittensor as bt
from bittensor.wallet import Wallet
from twapcast import protocol as P, feeds
from twapcast.scoring import Ledger

def committed_by_cutoff(sub, netuid, hks, start):
    """At the cutoff, record which miners already have a (still sealed) commitment for this round's channel."""
    ch, ok = P.channel_for(start), set()
    for hk in hks:
        try:
            c = sub.identity.channel_commitment(netuid=netuid, mechid=0, channel=ch, hotkey_ss58=hk)
            if c and any("TimelockEncrypted" in f for f in (c.fields or [])): ok.add(hk)
        except Exception: pass
    return ok

def read_forecast(sub, netuid, hk, start):
    """After the chain reveals it: the miner's forecast for `start`, or None."""
    try:
        c = sub.identity.channel_commitment(netuid=netuid, mechid=0, channel=P.channel_for(start), hotkey_ss58=hk)
    except Exception:
        return None
    for e in reversed(c.revealed or []):
        d = P.decode(e.get("data", ""))
        if d and d[0] == start: return d[1]
    return None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--netuid", type=int, required=True)
    ap.add_argument("--wallet", default="validator"); ap.add_argument("--hotkey", default="default")
    ap.add_argument("--wallet-path", default=os.path.expanduser("~/.bittensor/wallets"))
    ap.add_argument("--network", default="test")
    ap.add_argument("--state", default="validator_state.pkl")
    ap.add_argument("--weights-every", type=int, default=4)
    ap.add_argument("--owner-uid", type=int, default=0)
    ap.add_argument("--rounds", type=int, default=0)
    a = ap.parse_args()
    w = Wallet(name=a.wallet, hotkey=a.hotkey, path=a.wallet_path)
    sub = bt.Subtensor(network=a.network)
    L = pickle.load(open(a.state, "rb")) if os.path.exists(a.state) else Ledger(shrink_k=20, t_gate=0.0)
    pending = {}   # start -> q at cutoff
    done = 0
    while True:
        now = time.time(); start = P.round_start(now)
        if start not in pending and now - start >= P.CUTOFF_S and now - start < P.CUTOFF_S + 60:
            q = feeds.mid_up(start)
            if q:
                hks0 = list(sub.subnets.metagraph(netuid=a.netuid).hotkeys)
                sealed = committed_by_cutoff(sub, a.netuid, hks0, start)
                pending[start] = (q, sealed)
                print(time.strftime("%H:%M:%S"), "snapshot", start, "q=%.3f" % q, "sealed", len(sealed), flush=True)
        for st in sorted(pending):
            if time.time() < st + P.ROUND_S + 75: continue
            m = feeds.market(st)
            if not m or m["outcome"] is None:
                if time.time() > st + 3600: pending.pop(st)
                continue
            q, sealed = pending.pop(st)
            mg = sub.subnets.metagraph(netuid=a.netuid)
            hks = list(mg.hotkeys)
            f = {}
            for hk in hks:
                if hk not in sealed: continue          # late or missing commitment -> scored as market (0)
                p = read_forecast(sub, a.netuid, hk, st)
                if p is not None: f[hk] = p
            L.add_round(st, f, q, m["outcome"], hks)
            pickle.dump(L, open(a.state, "wb"))
            print(time.strftime("%H:%M:%S"), "scored", st, "outcome", "UP" if m["outcome"] else "DOWN",
                  "q=%.3f" % q, "forecasts", {hk[:6]: round(p, 3) for hk, p in f.items()}, flush=True)
            done += 1
            if done % a.weights_every == 0:
                W = L.weights(hks)
                if not W:  # nobody beats the market: burn to owner uid
                    W = {hks[a.owner_uid]: 1.0}
                uids = [hks.index(h) for h in W]; ws = [W[h] for h in W]
                try:
                    r = sub.execute(bt.SetWeights(netuid=a.netuid, uids=uids, weights=ws), w)
                    msg = "ok" if r.success else f"ERR {r.error.code}: {r.error.remediation}"
                except Exception as e:
                    msg = f"deferred: {str(e)[:120]}"; done -= 1   # retry after next scored round
                print(time.strftime("%H:%M:%S"), "set_weights", dict(zip(uids, [round(x, 3) for x in ws])), msg, flush=True)
            if a.rounds and done >= a.rounds: return
        time.sleep(10)

if __name__ == "__main__":
    main()
