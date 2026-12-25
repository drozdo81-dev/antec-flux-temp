#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 022
p=antec-flux-temp
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
chmod 755 "$root"
install -Dm644 packaging/control "$root/DEBIAN/control"
for script in postinst prerm postrm; do
    install -m755 "packaging/$script" "$root/DEBIAN/$script"
done
install -Dm755 src/antec_flux_temp.py "$root/usr/bin/$p"
install -Dm644 packaging/70-antec-flux-display.rules "$root/usr/lib/udev/rules.d/70-antec-flux-display.rules"
units="$root/usr/lib/systemd/user"
install -Dm644 "packaging/$p.service" "$units/$p.service"
# Package-owned login dependency disappears on removal, even from a GUI.
mkdir -p "$units/graphical-session.target.wants" dist
ln -s "../$p.service" "$units/graphical-session.target.wants/$p.service"
install -Dm644 README.md "$root/usr/share/doc/$p/README.md"
install -Dm644 LICENSE "$root/usr/share/doc/$p/copyright"
ln -s copyright "$root/usr/share/doc/$p/LICENSE"
install -Dm644 docs/sensors.md "$root/usr/share/doc/$p/docs/sensors.md"
export SOURCE_DATE_EPOCH=1798156800
dpkg-deb --root-owner-group --build "$root" dist/
