#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 022
p=antec-flux-temp
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
chmod 755 "$root"
install -Dm644 packaging/control "$root/DEBIAN/control"
install -Dm755 src/antec_flux_temp.py "$root/usr/bin/$p"
install -Dm644 packaging/70-antec-flux-display.rules "$root/usr/lib/udev/rules.d/70-antec-flux-display.rules"
units="$root/usr/lib/systemd/user"
install -Dm644 "packaging/$p.service" "$units/$p.service"
mkdir -p dist
install -Dm644 README.md "$root/usr/share/doc/$p/README.md"
install -Dm644 LICENSE "$root/usr/share/doc/$p/copyright"
export SOURCE_DATE_EPOCH=1798156800
dpkg-deb --root-owner-group --build "$root" dist/
