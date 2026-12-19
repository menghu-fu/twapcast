#!/bin/sh
# TWAPcast quick status
systemctl --no-pager --lines=0 status twapcast-validator twapcast-miners | grep -E "●|Active|Memory|CPU"
echo; echo "== last validator lines"; tail -n 5 /opt/twapcast/logs/validator.log
echo; echo "== last miner lines"; tail -n 3 /opt/twapcast/logs/miners.log
echo; free -m | head -2
