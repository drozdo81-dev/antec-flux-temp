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
for dep in python3 libusb-1.0-0 systemd udev init-system-helpers ${TEST_NVML_PROVIDER:+"$TEST_NVML_PROVIDER"}; do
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
echo "$*" >> "$HOOK_LOG"
STUB
chmod +x "$tmp/bin/deb-systemd-invoke"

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
check_install() {
    installed "$version"
    test -x "$root/usr/bin/$p"
    test -s "$rule"
    test -s "$root/usr/share/doc/$p/docs/sensors.md"
    test -s "$root/usr/share/doc/$p/LICENSE"
    test "$(readlink -e "$link")" = "$units/$p.service"
    for hook in postinst prerm postrm; do
        test -x "$db/info/$p.$hook"
        sh -n "$db/info/$p.$hook"
    done
}
check_remove() {
    stage --remove "$p"
    test ! -e "$root/usr/bin/$p"
    test ! -e "$units/$p.service"
    test ! -L "$link"
    test ! -e "$rule"
    stage --purge "$p"
    test ! -e "$db/info/$p.postrm"
}

stage --install "$new"
check_install
if [ -d /run/systemd/system ]; then
    # Exercise the live-system branches with a recording helper only.
    (
        unset DPKG_ROOT
        "$db/info/$p.postinst" configure
        "$db/info/$p.prerm" upgrade "$version"
        "$db/info/$p.postinst" configure 1.1.0-1
        "$db/info/$p.prerm" remove
        "$db/info/$p.postrm" remove
    )
    diff -u - "$HOOK_LOG" <<'ACTIONS'
--user daemon-reload
--user daemon-reload
--user restart antec-flux-temp.service
--user stop antec-flux-temp.service
--user daemon-reload
ACTIONS
    rm "$HOOK_LOG"
fi
check_remove
if [ -n "$old" ]; then
    previous=$(dpkg-deb -f "$old" Version)
    dpkg --compare-versions "$previous" lt "$version"
    stage --install "$old"
    installed "$previous"
    stage --install "$new"
    check_install
    check_remove
fi
test ! -e "$HOOK_LOG"
test -z "$(ls -A "$HOME")"
echo 'Package lifecycle passed'
