#!/bin/bash
set -eu
folder=$3
[[ "$folder" =~ ^restbridge[0-9]*$ ]] || exit 2
/usr/bin/python3 -c 'import paho.mqtt.publish'
unit="$folder.service"
cat > "/etc/systemd/system/$unit" <<EOF
[Unit]
Description=RESTBridge MQTT
After=network-online.target
[Service]
User=loxberry
Group=loxberry
Environment="RESTBRIDGE_DIR=$LBPCONFIG/$folder"
ExecStart=/usr/bin/python3 "$LBPBIN/$folder/bridge.py" run
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
UMask=0077
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable "$unit"
systemctl restart "$unit"
