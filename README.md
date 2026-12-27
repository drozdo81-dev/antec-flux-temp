# Antec FLUX Pro temperature display for Linux

[![Tests and package build](https://github.com/drozdo81-dev/antec-flux-temp/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/drozdo81-dev/antec-flux-temp/actions/workflows/test.yml)
[![Latest release](https://raw.githubusercontent.com/drozdo81-dev/antec-flux-temp/download-stats/release.svg)](https://github.com/drozdo81-dev/antec-flux-temp/releases/latest)
[![.deb downloads](https://raw.githubusercontent.com/drozdo81-dev/antec-flux-temp/download-stats/downloads.svg)](https://github.com/drozdo81-dev/antec-flux-temp/releases)
[![License: MIT](https://raw.githubusercontent.com/drozdo81-dev/antec-flux-temp/download-stats/license.svg)](LICENSE)

Show CPU and GPU temperatures on your Antec FLUX Pro case display. The
service starts at **desktop login** by default. Choose **system mode** to
start at boot, before anyone logs in. Both modes run without root privileges
and leave fan and pump control to your existing setup.

![Antec FLUX Pro display showing CPU at 27.9 °C and GPU at 40.0 °C](docs/flux-pro-2304.webp)

*Antec FLUX Pro Noctua Edition running antec-flux-temp 1.2.0 on Kubuntu 26.04 with AMD Ryzen and NVIDIA GeForce RTX.*

> This is an independent, community-developed open-source project. It is not affiliated with, endorsed by, or sponsored by Antec, Inc. All trademarks belong to their respective owners.

[Releases](https://github.com/drozdo81-dev/antec-flux-temp/releases) ·
[What's new](CHANGELOG.md) · [Sensors and diagnostics](docs/sensors.md) ·
[Contribute](CONTRIBUTING.md)

## Will it work on my PC?

Connect the display to an internal USB header. With `usbutils` installed,
run `lsusb -d 2022:0522`. The service expects **one** matching panel,
revision `0006`, with interrupt OUT endpoint `03` on interface 0. Version 1.2.0
rejects other revisions. The USB ID alone does not confirm compatibility.
After installation, run `antec-flux-temp --doctor` to check the revision
and endpoint.

The `.deb` targets **amd64**. Debian, Ubuntu and their derivatives may work
if they meet the package dependencies. You need Python 3.11 or newer
(or 3.8–3.10 with `python3-tomli`), `libusb-1.0-0`, systemd 250 or newer,
udev and `init-system-helpers` 1.66 or newer. Login mode also needs logind
and a desktop that starts `graphical-session.target`. KDE Plasma is optional.

| Hardware | Automatic selection | Validation |
| --- | --- | --- |
| FLUX Pro Noctua Edition | USB panel described above | Tested on Kubuntu 26.04 |
| AMD Ryzen | `k10temp` Tdie, then Tctl | Tctl tested on hardware, Tdie simulated |
| NVIDIA | NVML, first readable GPU | Tested on hardware |
| Intel CPU | `coretemp` package, then hottest core | Simulated only |
| AMD Radeon | `amdgpu` edge | Simulated only |
| Intel GPU | `xe` or `i915` when a supported sensor is available | Simulated only |
| Multiple GPUs or CPU only | Automatic or explicit selection | Simulated only |

Simulated tests use sample inputs. The Ubuntu 24.04 CI job checks code and
packaging without a physical display. On Kubuntu 26.04 with AMD Ryzen and NVIDIA hardware, we
verified that version 1.2.0 displayed both temperatures before graphical
login after a reboot. The same service continued running after login.
We also tested service startup in an Ubuntu 24.04 virtual machine.
Resume recovery still needs [hardware reports](CONTRIBUTING.md#report-a-problem).

## Install

Coming from a standalone script or a manually enabled unit? Follow
[Migration](#migration) first. Package-managed installations from 1.1.1
onward can upgrade directly.

These instructions target **1.2.0**. Use the `.deb` and `SHA256SUMS` from
the same [release](https://github.com/drozdo81-dev/antec-flux-temp/releases)
in an empty directory, or [build this checkout](CONTRIBUTING.md#build-and-test)
and use `dist/`. In that directory, run

```sh
sha256sum -c SHA256SUMS &&
  sudo apt install ./antec-flux-temp_1.2.0-1_amd64.deb
```

Stop if verification fails. The checksum checks file integrity and does
not authenticate the publisher.

- **First install** — reboot once to apply USB permissions and log in.
- **Upgrade** — the package requests a restart of the active service.
  If you stopped it for migration, run `systemctl --user daemon-reload`
  and `systemctl --user restart antec-flux-temp.service` after installation.

## User mode

The package starts the service at graphical login. Run these commands
as your desktop user. No manual `enable` is needed.

```sh
antec-flux-temp --version
antec-flux-temp --doctor
systemctl --user is-active antec-flux-temp.service
journalctl --user -u antec-flux-temp.service -b -n 20 --no-pager
```

To choose specific sensors or change the default two-second sampling
interval, run the setup prompts and restart the service. Skip this step if
automatic selection works.

```sh
antec-flux-temp --list-sensors
antec-flux-temp --configure
systemctl --user restart antec-flux-temp.service
```

## System mode

To show temperatures at the login screen, switch the whole machine to
system mode. The switch needs administrator privileges. The display
service runs as the dedicated `antec-flux-temp` account. It uses
`/etc/antec-flux-temp/config.toml` independently of your personal settings.

```sh
sudo antec-flux-temp --service-mode system
systemctl is-active antec-flux-temp.service
sudo journalctl -u antec-flux-temp.service -b -n 20 --no-pager
```

To verify boot startup, reboot and wait at the login screen. Check that
each enabled sensor shows a reading. If you set `gpu = "none"`, only
the CPU reading is expected. After login, run these commands without sudo.

```sh
antec-flux-temp --doctor
systemctl --user is-active antec-flux-temp.service
```

Expect system mode with the system service active. The user service
should report `inactive` (a nonzero exit status is expected). If the
panel stays blank, check the journal command above for `USB OK` or
a device error from this boot.

For custom system settings, run `sudo antec-flux-temp --configure --system`
and then `sudo systemctl restart antec-flux-temp.service`. The `--system`
option selects the configuration file. Only `--service-mode` changes startup.

The switch stops user copies of the display service and enables the system
service now and at boot. To restore startup in active and future graphical
sessions, run

```sh
sudo antec-flux-temp --service-mode user
```

Use the mode switch to keep the two services from competing for the panel.
See [configuration, reset and JSON diagnostics](docs/sensors.md) for both modes.

## Check the display

`antec-flux-temp --check` reads sensors without sending anything to USB.
`CPU=40750` means 40.75 °C. `None` marks a missing reading. Exit code 0
means at least one sensor worked, so check both fields. Both `--check` and `--doctor`
follow the selected service mode by default. For the actual service, look for `active`
and a `USB OK` entry after the last `Display:` error in its journal.
Check the panel visually to confirm the readings.

| Symptom | Next check |
| --- | --- |
| `lsusb` finds no panel | Check the case USB connection with the machine powered off. |
| Service is active but the panel is dark | Check the journal for permission or device errors. Make sure only one program drives the panel. |
| No startup at login | In user mode, check `systemctl --user is-active graphical-session.target` and any personal unit mask. |
| Missing reading or stale display after suspend | Follow the [sensor and resume checks](docs/sensors.md#troubleshooting). |

To opt out of login startup, run `systemctl --user mask --now antec-flux-temp.service`.
Run `systemctl --user unmask antec-flux-temp.service` to restore it for the next login.

## Migration

For a manually enabled service, including a typical 1.1.0 installation,
run this as the account that enabled it **before upgrading**.

```sh
systemctl --user disable --now antec-flux-temp.service
```

For a standalone installation, back up and move any old
`~/.config/systemd/user/antec-flux-temp.service` outside the unit directory.
Check for an overriding `/etc/udev/rules.d/70-antec-flux-display.rules` and
back up your local changes before moving it aside. Remove only startup entries
you created for this program. Keep the old script until the new service works.
A previous [`ANTEC_GPU` override](docs/sensors.md#select-a-gpu) takes
precedence in user mode only. Continue with [installation](#install).

## Remove

```sh
sudo apt remove antec-flux-temp
```

Removal asks the services to stop and retains your mode selection and
configuration for a reinstall. Use `sudo apt purge antec-flux-temp`
to also clear the machine's mode selection and system configuration.
The service account, personal settings, masks and overrides remain.
For an old manual enable link, follow [Migration](#migration) before removal.

## Build from source

See [build prerequisites, commands and tests](CONTRIBUTING.md#build-and-test).

## License

[MIT](LICENSE)
