# Changelog

## 1.2.0

### Sensors & Diagnostics

- List sensor IDs and readings with `--list-sensors`. Use `--doctor` to
  check the panel, USB permissions, sensor selection and service status.
  Both commands accept `--json` and leave the display running.
- Choose CPU and GPU channels and a sampling interval with `--configure`.
  Settings live in TOML. `--reset-config` restores the defaults for the
  selected configuration. Existing `ANTEC_GPU` overrides take priority in user mode.
- Pin a particular hwmon channel or choose an NVIDIA card by UUID. The
  service rescans sensors and resets NVML after detecting resume.
- Desktop login remains the default. To start at boot before login, run
  `sudo antec-flux-temp --service-mode system`. The system service runs as
  a dedicated unprivileged account and has its own configuration. Switch
  back with `sudo antec-flux-temp --service-mode user`.
- Verified CPU and GPU readings on the physical panel before login and
  continued operation after login on Kubuntu 26.04 (AMD Ryzen, NVIDIA).

### Install or upgrade on amd64

Use the matching package and checksum in an empty directory. If you have
a standalone script or manually enabled unit, follow the
[migration steps](https://github.com/drozdo81-dev/antec-flux-temp/blob/main/README.md#migration)
first. Stop if checksum verification fails.

```sh
sha256sum -c SHA256SUMS &&
  sudo apt install ./antec-flux-temp_1.2.0-1_amd64.deb
```

Reboot once after a first install, then log in. Run `antec-flux-temp --doctor`
to check the default setup. For system settings, add `--system` to
`--doctor`, `--configure` or `--reset-config`. Changing system settings
requires administrator privileges.

The 1.1.2 reference setup used a FLUX Pro Noctua Edition (USB `2022:0522`,
revision `0006`), AMD Ryzen and NVIDIA on Kubuntu. Intel CPU and GPU, AMD
Radeon, multi-GPU and CPU-only configurations have simulation coverage only.

## 1.1.2

### Changes

- Added `--help` and `--version`. Unknown options and invalid GPU settings
  now exit with code 2 before the program opens the display.
- AMD CPUs now prefer Tdie when present and fall back to Tctl. Only systems
  exposing both readings may show a change due to this choice.
- Reduced repeated probes when the panel or NVIDIA driver is unavailable.
  The connected panel still receives a frame every half second.
- Added a [sensor guide](https://github.com/drozdo81-dev/antec-flux-temp/blob/v1.1.2/docs/sensors.md)
  with GPU selection examples and diagnostic exit codes.

### Install or upgrade on Kubuntu amd64

If you installed a local script or manually enabled an older unit, follow
[the migration steps](https://github.com/drozdo81-dev/antec-flux-temp/blob/v1.1.2/README.md#migration)
first. Download the `.deb` and `SHA256SUMS` from this release into an empty
directory and run the following there. Stop if checksum verification fails.

```sh
sha256sum -c SHA256SUMS &&
  sudo apt install ./antec-flux-temp_1.1.2-1_amd64.deb
```

**First install** — reboot once and log in to apply the USB access rule.
**Upgrading a stopped service or migrating** — after installation, run as
your desktop user:

```sh
systemctl --user daemon-reload
systemctl --user restart antec-flux-temp.service
systemctl --user is-active antec-flux-temp.service
```

Run `antec-flux-temp --version` and `antec-flux-temp --check` to check the
installed version and sensor readings. The sensor check does not send USB data.

### Hardware coverage

The reference system uses AMD Ryzen, NVIDIA and an Antec FLUX Pro Noctua
Edition panel (USB `2022:0522`, revision `0006`). Intel CPU and GPU, AMD Radeon,
multi-GPU and CPU-only configurations have simulation coverage only.

## 1.1.1

- Fixed Intel Xe `pkg` detection and excluded VRAM readings.
- Added explicit GPU selection, NVML recovery, sensor path caching and USB
  identity checks. Added a warning when a reading exceeds the panel range.
- Added package-managed graphical login startup and upgrade/removal hooks.

## 1.1.0

- Added Intel CPU, Radeon and Intel GPU sensor support.
- Made NVIDIA's NVML library optional so the CPU display can run independently.

## 1.0.0

- Initial Linux service and Debian package for the FLUX Pro panel with AMD
  Ryzen and NVIDIA temperature readings.
