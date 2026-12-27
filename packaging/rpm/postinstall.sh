#!/bin/sh
chgrp snmpeye /etc/snmpeye/env
[ -d /run/systemd/system ] && systemctl daemon-reload
exit 0
