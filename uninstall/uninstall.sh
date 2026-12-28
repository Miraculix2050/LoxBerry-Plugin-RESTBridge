#!/bin/bash
[[ "$3" =~ ^restbridge[0-9]*$ ]] || exit 1
systemctl disable --now "$3.service"
rm -f -- "/etc/systemd/system/$3.service"
systemctl daemon-reload
