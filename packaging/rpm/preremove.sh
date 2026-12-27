#!/bin/sh
# $1 is 0 on removal and 1 on upgrade. Settings and data are kept.
if [ "$1" = 0 ] && [ -d /run/systemd/system ]; then
    systemctl disable --now snmpeye.service snmpeye-agent.service >/dev/null 2>&1
fi
exit 0
