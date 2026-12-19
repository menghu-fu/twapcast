#!/usr/bin/env python3
"""TWAPcast testnet key setup. TESTNET ONLY - these keys never hold real funds.

  python setup_testnet.py create  --wallet-path DIR   # makes coldkey 'tc' + hotkeys validator/model/copier (no password)
  python setup_testnet.py show    --wallet-path DIR   # prints PUBLIC addresses only (safe to share)
  python setup_testnet.py register --wallet-path DIR  # after the coldkey holds ~1 test TAO: register 3 hotkeys on netuid 742
                                                      # and stake 0.2 test TAO to the validator hotkey
Mnemonics are NOT printed. Never paste key files or mnemonics anywhere.
"""
import argparse
import bittensor as bt
from bittensor.wallet import Wallet

HOTKEYS = ["validator", "model", "copier"]
ap = argparse.ArgumentParser()
ap.add_argument("action", choices=["create", "show", "register"])
ap.add_argument("--wallet-path", required=True)
ap.add_argument("--netuid", type=int, default=742)
a = ap.parse_args()
ws = {h: Wallet(name="tc", hotkey=h, path=a.wallet_path) for h in HOTKEYS}

if a.action == "create":
    ws["validator"].create_new_coldkey(use_password=False, overwrite=False, suppress=True, on_mnemonic=lambda m: None)
    for w in ws.values():
        w.create_new_hotkey(use_password=False, overwrite=False, suppress=True, on_mnemonic=lambda m: None)
    a.action = "show"

if a.action == "show":
    print("coldkey (public):", ws["validator"].coldkeypub.ss58_address)
    for h, w in ws.items():
        print(f"hotkey {h:9s} (public):", w.hotkey.ss58_address)

if a.action == "register":
    sub = bt.Subtensor(network="test")
    for h, w in ws.items():
        r = sub.execute(bt.BurnedRegister(netuid=a.netuid, hotkey_ss58=w.hotkey.ss58_address, max_burn_tao="0.15"), w)
        print("register", h, "ok" if r.success else r.error)
    r = sub.execute(bt.AddStake(hotkey_ss58=ws["validator"].hotkey.ss58_address, netuid=a.netuid, amount_tao="0.2"), ws["validator"])
    print("stake 0.2 to validator", "ok" if r.success else r.error)
