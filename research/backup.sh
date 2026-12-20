#!/bin/bash
# Run as the desktop user. Keep personal settings outside the repository.
set -euo pipefail
umask 077
[[ $EUID != 0 ]] || { echo 'Run backup without sudo.' >&2; exit 1; }
queue=Lenovo_LJ2405D
installer="${1:-$HOME/Downloads/LenovoPrinterDrivers_4.0.3.dmg}"
backup="$(mktemp -d "$HOME/LJ2405D-backup.XXXXXXXX")"
echo "Backup: $backup"
cp "$installer" "$backup/Lenovo.dmg"
cd "$backup"
cp "/etc/cups/ppd/$queue.ppd" .
for file in "$HOME/.cups/lpoptions" "$HOME/Library/Preferences/com.apple.print.custompresets.forprinter.$queue.plist"; do
    if [[ -f "$file" ]]; then cp "$file" .; fi
done
lpstat -v "$queue" > device.txt
grep -q 'usb://Lenovo/LJ2405D' device.txt
lpstat -d > default.txt
lpoptions -p "$queue" > options.txt
ditto -c -k --keepParent /Library/Printers/Lenovo Lenovo.zip
unzip -tq Lenovo.zip
shasum -a 256 ./* > SHA256SUMS
shasum -a 256 -c SHA256SUMS
