"""TWAPcast reference miner.
Each 5-min round: read market price + BTC 60s TWAP drift, publish P(Up) as a drand-timelocked
channel commitment before the cutoff. Replace `forecast()` with your own model."""
import argparse, math, time, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bittensor as bt
from bittensor.wallet import Wallet
from twapcast import protocol as P, feeds

def forecast(start):
    q = feeds.mid_up(start) or 0.5
    px = feeds.binance_klines(120)
    twap_now = sum(px[-60:]) / 60
    # drift since round start (approx: seconds elapsed into round)
    el = int(time.time()) - start
    twap_start = sum(px[-60 - el:-el]) / 60 if 0 < el < 60 else twap_now
    z = math.log(q / (1 - q)) * 1.023 + 0.065 * math.tanh((twap_now - twap_start) / 50)   # coefficients fit on Aug-Oct 2026 replay
    return 1 / (1 + math.exp(-z)), q

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--netuid", type=int, required=True)
    ap.add_argument("--wallet", default="miner1"); ap.add_argument("--hotkey", default="default")
    ap.add_argument("--wallet-path", default=os.path.expanduser("~/.bittensor/wallets"))
    ap.add_argument("--network", default="test")
    ap.add_argument("--rounds", type=int, default=0, help="0 = forever")
    ap.add_argument("--strategy", default="model", choices=["model", "market", "noise"])
    a = ap.parse_args()
    w = Wallet(name=a.wallet, hotkey=a.hotkey, path=a.wallet_path)
    sub = bt.Subtensor(network=a.network)
    done = 0
    while True:
        now = time.time(); start = P.round_start(now)
        el = now - start
        if el > P.CUTOFF_S - 15:          # too late for this round; wait for next
            time.sleep(start + P.ROUND_S + 20 - now); continue
        if el < 20: time.sleep(20 - el)
        p, q = forecast(start)
        if a.strategy == "market": p = q
        elif a.strategy == "noise":
            import random; p = min(.98, max(.02, q + random.gauss(0, .08)))
        intent = bt.SetChannelCommitment(netuid=a.netuid, mechid=0, channel=P.channel_for(start),
                                         data=P.encode(start, p), reveal_round=P.reveal_round_for(start),
                                         max_burn_tao="0")
        r = sub.execute(intent, w)
        print(time.strftime("%H:%M:%S"), "round", start, "p_up=%.4f market=%.4f" % (p, q),
              "ok" if r.success else f"ERR {r.error.code}: {r.error.remediation}", flush=True)
        done += 1
        if a.rounds and done >= a.rounds: break
        time.sleep(max(5, start + P.ROUND_S + 20 - time.time()))

if __name__ == "__main__":
    main()
