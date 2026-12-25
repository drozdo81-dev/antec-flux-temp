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
install -Dm755 src/antec_flux_temp.py "$root/usr/lib/$p/antec_flux_temp.py"
install -Dm644 src/service_mode.py "$root/usr/lib/$p/service_mode.py"
mkdir -p "$root/usr/bin" "$root/etc/$p"
ln -s "../lib/$p/antec_flux_temp.py" "$root/usr/bin/$p"
install -Dm644 "packaging/$p.conf" "$root/usr/lib/sysusers.d/$p.conf"
install -Dm644 "packaging/$p.system.service" "$root/usr/lib/systemd/system/$p.service"
install -Dm644 packaging/config.toml "$root/usr/share/doc/$p/examples/config.toml"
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
for doc in CHANGELOG.md CONTRIBUTING.md; do
    install -Dm644 "$doc" "$root/usr/share/doc/$p/$doc"
done
printf 'Installed-Size: %s\n' "$(du --apparent-size -sk "$root/usr" | cut -f1)" >> "$root/DEBIAN/control"
# Fixed release epoch, also reproducible from a source archive without .git.
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-1798156800}"
version=$(awk '/^Version:/ {print $2}' packaging/control)
file="${p}_${version}_amd64.deb"
dpkg-deb --root-owner-group -Zxz -z6 --threads-max=1 --build "$root" "dist/$file"
(cd dist && sha256sum "$file" > SHA256SUMS)
