#!/bin/sh
# Fully remove TWAPcast from this server
systemctl disable --now twapcast-validator twapcast-miners 2>/dev/null
rm -f /etc/systemd/system/twapcast-*.service /etc/logrotate.d/twapcast
systemctl daemon-reload
rm -rf /opt/twapcast
echo removed
