# Antec FLUX Pro temperature display for Linux

[![Tests and package build](https://github.com/drozdo81-dev/antec-flux-temp/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/drozdo81-dev/antec-flux-temp/actions/workflows/test.yml)
[![Latest release](https://img.shields.io/github/v/release/drozdo81-dev/antec-flux-temp)](https://github.com/drozdo81-dev/antec-flux-temp/releases/latest)
[![.deb downloads](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fdrozdo81-dev%2Fantec-flux-temp%2Fdownload-stats%2Fcount.json)](https://github.com/drozdo81-dev/antec-flux-temp/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Show CPU and GPU temperatures on the case display automatically after desktop login.
A small Python service reads the sensors every two seconds and refreshes the panel
twice per second to keep it lit. It leaves fan and pump control to your existing setup.

> This is an independent, community-developed open-source project. It is not affiliated with, endorsed by, or sponsored by Antec, Inc. All trademarks belong to their respective owners.

[Download the latest release](https://github.com/drozdo81-dev/antec-flux-temp/releases/latest) ·
[What's new](CHANGELOG.md) · [Choose a GPU](docs/sensors.md#select-a-gpu) · [Contribute](CONTRIBUTING.md)

## Will it work on my PC?

The `.deb` is built for **amd64** and may work on Debian, Ubuntu and
their derivatives if they meet the requirements below. KDE Plasma is optional.

- **Hardware tested** on Kubuntu 26.04.
- **Automated tests** run on Ubuntu 24.04 and cover the code, package build,
  installation, upgrade and removal. Other distributions have not been
  tested with the physical display.

You need Python 3, `libusb-1.0-0`, systemd 250 or newer, udev, logind and
`init-system-helpers` 1.66 or newer. For automatic startup, your local
desktop session must activate `graphical-session.target`. After logging in,
run `systemctl --user is-active graphical-session.target` and look for `active`.

Connect the case display to an internal USB header. With `usbutils` installed, run
`lsusb -d 2022:0522`. The service expects exactly one matching panel, revision
`0006`, with interrupt OUT endpoint `03` on interface 0.

| Component | Reading | Validation |
| --- | --- | --- |
| FLUX Pro Noctua Edition | USB panel described above | Hardware tested |
| AMD Ryzen | `k10temp` Tdie, then Tctl | Tctl hardware tested, Tdie simulated |
| NVIDIA | NVML, first readable GPU | Hardware tested |
| Intel CPU | `coretemp` package, then hottest core | Simulated only |
| AMD Radeon | `amdgpu` edge | Simulated only |
| Intel GPU | `xe` or `i915` when a supported sensor is available | Simulated only |
| Multiple GPUs or CPU only | Automatic or explicit selection | Simulated only |

Other case revisions are unverified. Compatibility depends on the panel and
available driver sensors. **Simulated only** means the code was tested with
sample inputs and still needs confirmation on that hardware.

## Install

**Coming from a local script or a manually enabled service?** Follow
[Migration](#migration) first. For a first installation or a normal package
upgrade, download `antec-flux-temp_1.1.2-1_amd64.deb` and `SHA256SUMS` from
[the same release](https://github.com/drozdo81-dev/antec-flux-temp/releases/tag/v1.1.2)
into an empty directory. Open a terminal there and run:

```sh
sha256sum -c SHA256SUMS &&
  sudo apt install ./antec-flux-temp_1.1.2-1_amd64.deb
```

If verification fails, stop and download both files again. The checksum
checks file integrity. It is not a digital signature.

- **First install** — reboot once to apply the USB access rule, then log in.
- **Upgrade** — the package requests a restart of active services. If you stopped
  the old service or the display did not update, run the two commands below.

```sh
systemctl --user daemon-reload
systemctl --user restart antec-flux-temp.service
```

Run all `systemctl --user` commands as your desktop user. The package starts the
service through `graphical-session.target`. No personal enable link is required.

## Migration

Skip this section if you have always used the package-managed login startup
introduced in 1.1.1. For a manually enabled service, including a typical 1.1.0
installation, run this as the account that enabled it **before upgrading**:

```sh
systemctl --user disable --now antec-flux-temp.service
```

For a standalone installation, back up and move any old
`~/.config/systemd/user/antec-flux-temp.service` outside the unit directory.
Check for an overriding `/etc/udev/rules.d/70-antec-flux-display.rules` and
back up your local changes before moving it aside. Remove only startup entries
you created for this program. Keep the old script until the new service works.
Continue with [installation](#install), including the restart after migration.

## Check the display

```sh
antec-flux-temp --version
antec-flux-temp --check
systemctl --user is-active antec-flux-temp.service
journalctl --user -u antec-flux-temp.service -b -n 20 --no-pager
```

`--check` reads sensors without sending anything to USB. For example,
`CPU=40750` means 40.75 °C. Exit code 0 means at least one sensor worked,
so check both fields. `None` marks a missing reading. Look for `active` and
a `USB OK` entry after the last `Display:` error to confirm that the service sent a frame.
A successful USB transfer alone cannot confirm what the panel shows.

| Symptom | Next check |
| --- | --- |
| `lsusb` finds no panel | Check the case USB connection with the machine powered off. |
| Service is active but the panel is dark | Check the journal for permission, revision or device errors. Make sure only one program is driving the panel. |
| `is-enabled` reports `disabled` | The package owns the login link. Check `is-active` after graphical login. |
| CPU or GPU reading is missing or unexpected | Check [sensor sources, selection and limits](docs/sensors.md). |

To opt out of automatic startup, run `systemctl --user mask --now antec-flux-temp.service`.
Run `systemctl --user unmask antec-flux-temp.service` to restore it for the next login.

## Remove

```sh
sudo apt remove antec-flux-temp
```

The package requests a stop in running sessions and removes its login link.
If local policy prevents the stop, log out and back in. Your personal masks,
overrides and legacy links remain. For an old manual enable link, run the
[migration command](#migration) before removing the package.

## Build from source

See [build prerequisites, commands and tests](CONTRIBUTING.md#build-and-test).

## License

[MIT](LICENSE)
