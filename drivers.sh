#!/bin/bash
set -eu
modules=(usbserial ftdi_sio ch341 cp210x pl2303 cdc_acm)
echo "Noyau $(uname -r) • $(dpkg --print-architecture)"
for module in "${modules[@]}"; do
    if [[ -d /sys/module/$module ]]; then
        echo "[OK] $module actif"
    elif [[ ${1:-} == --load ]] && modprobe "$module" 2>/dev/null; then
        echo "[OK] $module chargé"
    elif modinfo "$module" >/dev/null 2>&1; then
        echo "[i] $module disponible, non chargé"
    else
        echo "[!] $module absent ou intégré au noyau. Vérifie les modules du noyau $(uname -r)."
    fi
done
echo 'RS-232 natif • UART et pilotes du noyau'
if [[ -r /proc/tty/driver/serial ]]; then cat /proc/tty/driver/serial; fi
if [[ -r /sys/class/tty/console/active ]]; then echo "Console(s) Linux : $(cat /sys/class/tty/console/active)"; fi
systemctl list-units --no-pager --state=active 'serial-getty@*.service' || true
echo 'Adaptateurs USB et pilotes associés'
lsusb || true
lsusb -t || true
echo 'Ports série et permissions'
shopt -s nullglob
for port in /dev/tty{USB,ACM,S,AMA}[0-9]*; do
    ls -l "$port"
    fuser -v "$port" 2>&1 || true
    readlink -f "/sys/class/tty/${port##*/}/device/driver" || true
done
if [[ -d /dev/serial/by-id ]]; then ls -l /dev/serial/by-id; fi
echo 'Les modules disponibles sont normalement rechargés par udev au branchement.'
