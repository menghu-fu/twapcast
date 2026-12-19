"""Run several reference miners (different strategies, different hotkeys) in ONE process to save RAM.
Usage: python neurons/miners_multi.py --netuid 742 --wallet-path W miner1:model miner2:market miner3:noise"""
import argparse, os, sys, time, random
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bittensor as bt
from bittensor.wallet import Wallet
from twapcast import protocol as P
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from miner import forecast

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--netuid", type=int, required=True)
    ap.add_argument("--wallet-path", default=os.path.expanduser("~/.bittensor/wallets"))
    ap.add_argument("--network", default="test")
    ap.add_argument("miners", nargs="+", help="wallet:strategy")
    a = ap.parse_args()
    ms = [(Wallet(name=s.split(":")[0], hotkey="default", path=a.wallet_path), s.split(":")[1]) for s in a.miners]
    sub = bt.Subtensor(network=a.network)
    while True:
        now = time.time(); start = P.round_start(now); el = now - start
        if el > P.CUTOFF_S - 15:
            time.sleep(start + P.ROUND_S + 20 - now); continue
        if el < 20: time.sleep(20 - el)
        try:
            p_model, q = forecast(start)
        except Exception as e:
            print(time.strftime("%H:%M:%S"), "feed error", e, flush=True); time.sleep(30); continue
        for w, strat in ms:
            p = {"model": p_model, "market": q, "noise": min(.98, max(.02, q + random.gauss(0, .08)))}[strat]
            try:
                r = sub.execute(bt.SetChannelCommitment(netuid=a.netuid, mechid=0, channel=P.channel_for(start),
                        data=P.encode(start, p), reveal_round=P.reveal_round_for(start), max_burn_tao="0"), w)
                msg = "ok" if r.success else f"ERR {r.error.code}"
            except Exception as e:
                msg = f"ERR {str(e)[:100]}"
            print(time.strftime("%H:%M:%S"), w.name, strat, "round", start, "p_up=%.4f market=%.4f" % (p, q), msg, flush=True)
        time.sleep(max(5, start + P.ROUND_S + 20 - time.time()))

if __name__ == "__main__":
    main()
