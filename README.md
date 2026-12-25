# Antec FLUX Pro temperature display for Linux

> This is an independent, community-developed open-source project. It is not affiliated with, endorsed by, or sponsored by Antec, Inc. All trademarks belong to their respective owners.

An unofficial Linux service for the Antec FLUX Pro temperature display.
It does not control fans or pumps.

## Compatibility and test status (1.1.1)

Requires USB 2022:0522 revision 0006, interrupt OUT endpoint 03 and a local
graphical session with systemd, udev and logind. Tested on Kubuntu amd64
with the FLUX Pro Noctua Edition.

| Device | Temperature source | Validation |
| --- | --- | --- |
| AMD Ryzen | k10temp Tctl | Hardware tested |
| NVIDIA | NVML, first readable GPU | Hardware tested |
| Intel CPU | coretemp package or hottest core | Simulated only, hardware untested |
| Radeon | amdgpu edge or unlabeled temp1 | Simulated only, hardware untested |
| Intel GPU | xe (including pkg) or i915 hwmon when exposed | Simulated only, hardware untested |
| CPU only | GPU field unavailable | Simulated only, hardware untested |

See [sensor selection and troubleshooting](docs/sensors.md) for GPU selection and fallback behavior.

NVML is optional. A usable NVIDIA reading takes priority, otherwise the
highest eligible GPU reading is shown. Integrated graphics work only if
the driver exposes a supported sensor. Missing readings use the panel's
unavailable code. VRAM is not used as a substitute for GPU temperature.

The service samples every two seconds and sends each reading four times to
keep the display lit. It retries USB access after disconnects. Temperatures
above 99.9 °C up to 125 °C are capped at 99.9 on the display.

## Build and install

Use Kubuntu 24.04 or newer on amd64 with a systemd graphical session.
Before migrating a local script or a previous per-user installation, stop
and disable the old service **as the account that enabled it**. Skip this
step for a fresh installation.

```sh
systemctl --user disable --now antec-flux-temp.service
```

Back up and move any same-named local unit out of
`~/.config/systemd/user/`. Check for a local USB rule overriding the
packaged one in `/etc/udev/rules.d/`. Never remove unrelated rules.

For a binary installation, download the .deb and SHA256SUMS from the same
GitHub release, then run in their directory:

```sh
sha256sum -c SHA256SUMS
sudo apt install ./antec-flux-temp_1.1.1-1_amd64.deb
```

Alternatively, build and install from the repository root:

```sh
python3 -m unittest discover -s tests -v
./build.sh
sudo apt install ./dist/antec-flux-temp_1.1.1-1_amd64.deb
```

Reboot once after a fresh install to apply the USB rule. The package
starts the service with `graphical-session.target` for desktop users.
The login dependency belongs to the package, so `is-enabled` may report
`disabled` without a personal enable link. Check `is-active` after login.
To opt out, run `systemctl --user mask --now antec-flux-temp.service`.
Use `unmask` to restore startup on subsequent logins.

Upgrades request a restart of active services through Debian's systemd
helper. If you stopped the old unit during migration or local policy
prevents an automatic restart, run:

```sh
systemctl --user daemon-reload
systemctl --user restart antec-flux-temp.service
```

## Diagnostics

```sh
antec-flux-temp --check
systemctl --user status antec-flux-temp
journalctl --user -u antec-flux-temp -b -n 20
```

The check prints CPU and GPU millidegrees and the encoded frame without
writing to USB. If the panel stays dark, check the internal USB connection,
the device revision and session permissions. Run as the logged-in user.
To report a problem, include the OS, panel revision, GPU driver version
and relevant log lines with personal information removed.

## Remove

```sh
sudo apt remove antec-flux-temp
```

Removal requests a stop in running user sessions and removes the packaged
login dependency. If local service policy blocks the request, log out
and back in. The package never edits personal unit files, enable links
or masks. Remove any legacy per-user enable link with the migration step
above **before** uninstalling.

## License

[MIT](LICENSE)
