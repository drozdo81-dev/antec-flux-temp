#!/bin/sh
# Test only trusted, locally built .debs. Maintainer scripts run as the
# calling unprivileged user with DPKG_ROOT pointing to an empty staging tree.
set -eu
export LC_ALL=C
[ "$(id -u)" -ne 0 ] || { echo "Run without sudo" >&2; exit 1; }
p=antec-flux-temp
new=${1:?usage: package-lifecycle.sh current.deb [previous.deb]}
old=${2:-}
for deb in "$new" ${old:+"$old"}; do
    test "$(dpkg-deb -f "$deb" Package)" = "$p"
done
version=$(dpkg-deb -f "$new" Version)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
root=$tmp/root
db=$root/var/lib/dpkg
mkdir -p "$db/info" "$tmp/bin"
export HOME="$tmp/home"
mkdir "$HOME"
# Import just the installed dependency metadata. No changes to the host DB.
tomli=
if ! /usr/bin/python3 -I -c 'import tomllib' 2>/dev/null; then tomli=python3-tomli; fi
for dep in python3 $tomli libusb-1.0-0 systemd udev init-system-helpers ${TEST_NVML_PROVIDER:+"$TEST_NVML_PROVIDER"}; do
    name=$(dpkg-query -W -f='${binary:Package}' "$dep")
    dpkg-query -s "$dep" >> "$db/status"
    echo >> "$db/status"
    dpkg-query -L "$dep" > "$db/info/$name.list"
done
# Refuse to contact the host's session manager, even if an alternate-root
# guard regresses. The stub also tests the hook actions below.
export PATH="$tmp/bin:/usr/sbin:/sbin:$PATH" HOOK_LOG="$tmp/actions"
cat > "$tmp/bin/deb-systemd-invoke" <<'STUB'
#!/bin/sh
echo "${0##*/} $*" >> "$HOOK_LOG"
STUB
chmod +x "$tmp/bin/deb-systemd-invoke"
for tool in systemctl systemd-sysusers udevadm; do
    ln -s deb-systemd-invoke "$tmp/bin/$tool"
done

stage() {
    dpkg --root="$root" --log="$tmp/dpkg.log" --force-not-root \
         --force-script-chrootless "$@"
}
installed() {
    test "$(dpkg-query --admindir="$db" -W -f='${db:Status-Status} ${Version}' "$p")" = "installed $1"
}
units=$root/usr/lib/systemd/user
link=$units/graphical-session.target.wants/$p.service
rule=$root/usr/lib/udev/rules.d/70-antec-flux-display.rules
system=$root/usr/lib/systemd/system/$p.service
config=$root/etc/$p
sysusers=$root/usr/lib/sysusers.d/$p.conf
check_install() {
    installed "$version"
    test -x "$root/usr/bin/$p"
    test -s "$rule"
    grep -Fq 'GROUP="antec-flux-temp", MODE="0660", TAG+="uaccess"' "$rule"
    grep -Fxq "ConditionPathExists=!/etc/$p/system-mode" "$units/$p.service"
    grep -Fxq "ConditionPathExists=/etc/$p/system-mode" "$system"
    grep -Fxq "User=$p" "$system"
    grep -Fxq "Group=$p" "$system"
    grep -Fxq "ExecStart=/usr/bin/$p --system" "$system"
    grep -q "^u $p .* /usr/sbin/nologin$" "$sysusers"
    test -d "$config"
    test -s "$root/usr/lib/$p/service_mode.py"
    test -s "$root/usr/share/doc/$p/examples/config.toml"
    "$root/usr/bin/$p" --version | grep -Fxq "$p ${version%-*}"
    # Exercise the private module import from the packaged -I entry point.
    rc=0
    "$root/usr/bin/$p" --service-mode user 2>"$tmp/error" || rc=$?
    test "$rc" = 2
    grep -Fq "sudo $p --service-mode user" "$tmp/error"
    test -s "$root/usr/share/doc/$p/docs/sensors.md"
    test -s "$root/usr/share/doc/$p/LICENSE"
    test "$(readlink -e "$link")" = "$units/$p.service"
    for hook in postinst prerm postrm; do
        test -x "$db/info/$p.$hook"
        sh -n "$db/info/$p.$hook"
    done
}
check_remove() {
    echo 'gpu = "none"' > "$config/config.toml"
    touch "$config/system-mode"
    stage --install "$new"
    check_install
    grep -Fxq 'gpu = "none"' "$config/config.toml"
    test -f "$config/system-mode"
    stage --remove "$p"
    test ! -e "$system"
    test ! -e "$sysusers"
    test ! -e "$root/usr/lib/$p"
    test -f "$config/system-mode"
    test -s "$config/config.toml"
    test ! -e "$root/usr/bin/$p"
    test ! -e "$units/$p.service"
    test ! -L "$link"
    test ! -e "$rule"
    stage --purge "$p"
    test ! -e "$db/info/$p.postrm"
    test ! -e "$config"
}

stage --install "$new"
check_install
test ! -e "$config/system-mode"
test ! -e "$HOOK_LOG"
# Exercise both live-system branches with recording helpers only. Redirect
# the marker and systemd detection to the staging tree, even on non-VM CI.
mkdir -p "$root/run/systemd/system"
for hook in postinst prerm postrm; do
    sed -e "s|/run/systemd/system|$root/run/systemd/system|g" \
        -e "s|/etc/$p|$config|g" "$db/info/$p.$hook" > "$tmp/$hook"
done
(
    unset DPKG_ROOT
    sh "$tmp/postinst" configure
    sh "$tmp/prerm" upgrade "$version"
    sh "$tmp/postinst" configure 1.1.2-1
    touch "$config/system-mode"
    sh "$tmp/postinst" configure "$version"
    sh "$tmp/prerm" remove
    sh "$tmp/postrm" remove
    test -f "$config/system-mode"
    sh "$tmp/prerm" upgrade 1.1.2-1
    test ! -e "$config/system-mode"
)
diff -u - "$HOOK_LOG" <<'ACTIONS'
systemd-sysusers /usr/lib/sysusers.d/antec-flux-temp.conf
udevadm control --reload-rules
udevadm trigger --settle --action=change --subsystem-match=usb --attr-match=idVendor=2022 --attr-match=idProduct=0522 --attr-match=bcdDevice=0006
systemctl daemon-reload
deb-systemd-invoke --user daemon-reload
systemd-sysusers /usr/lib/sysusers.d/antec-flux-temp.conf
udevadm control --reload-rules
udevadm trigger --settle --action=change --subsystem-match=usb --attr-match=idVendor=2022 --attr-match=idProduct=0522 --attr-match=bcdDevice=0006
systemctl daemon-reload
deb-systemd-invoke --user daemon-reload
deb-systemd-invoke --user restart antec-flux-temp.service
systemd-sysusers /usr/lib/sysusers.d/antec-flux-temp.conf
udevadm control --reload-rules
udevadm trigger --settle --action=change --subsystem-match=usb --attr-match=idVendor=2022 --attr-match=idProduct=0522 --attr-match=bcdDevice=0006
systemctl daemon-reload
deb-systemd-invoke --user daemon-reload
deb-systemd-invoke --user stop antec-flux-temp.service
systemctl --no-reload enable antec-flux-temp.service
deb-systemd-invoke restart antec-flux-temp.service
deb-systemd-invoke stop antec-flux-temp.service
deb-systemd-invoke --user stop antec-flux-temp.service
systemctl --no-reload disable antec-flux-temp.service
systemctl daemon-reload
deb-systemd-invoke --user daemon-reload
deb-systemd-invoke stop antec-flux-temp.service
systemctl --no-reload disable antec-flux-temp.service
ACTIONS
rm "$HOOK_LOG"
check_remove
if [ -n "$old" ]; then
    previous=$(dpkg-deb -f "$old" Version)
    dpkg --compare-versions "$previous" lt "$version"
    stage --install "$old"
    installed "$previous"
    stage --install "$new"
    check_install
    if dpkg --compare-versions "$previous" lt 1.2.0; then
        # Downgrades must not leave the pre-login service selected. No
        # service or device operations are allowed outside the staged root.
        boot=$root/etc/systemd/system/multi-user.target.wants/$p.service
        mkdir -p "$(dirname "$boot")"
        ln -s "/usr/lib/systemd/system/$p.service" "$boot"
        touch "$config/system-mode"
        echo 'gpu = "none"' > "$config/config.toml"
        stage --install "$old"
        installed "$previous"
        test ! -e "$config/system-mode"
        test ! -L "$boot"
        grep -Fxq 'gpu = "none"' "$config/config.toml"
        test ! -e "$HOOK_LOG"
        stage --install "$new"
        check_install
    fi
    check_remove
fi
test ! -e "$HOOK_LOG"
test -z "$(ls -A "$HOME")"
echo 'Package lifecycle passed'
