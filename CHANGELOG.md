# Changelog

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
