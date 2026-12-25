# Sensors and diagnostics

## Check a reading

Run these commands as your desktop user. They work while the service
is running and send no frames to the display.

```sh
antec-flux-temp --list-sensors
antec-flux-temp --check
antec-flux-temp --doctor
```

`--list-sensors` shows available sensor IDs and readings. `--check` shows
the selected readings and the hexadecimal frame the program would send.
For example, `CPU=40750 m°C GPU=44000 m°C` means 40.75 °C on the CPU and
44 °C on the GPU. `None` marks a missing reading.

`--doctor` checks the configuration, sensors, service state, panel identity
and USB permissions. Both `--doctor` and `--check` use the active mode’s
configuration by default. Add `--system` to inspect system settings even
when the login service is selected. Access
checks always use the invoking account. To investigate a discrepancy between
your shell and the [system service](../README.md#system-mode), also run

```sh
sudo -u antec-flux-temp antec-flux-temp --doctor --system
sudo journalctl -u antec-flux-temp.service -b -n 20 --no-pager
```

That shell command checks the service account's permissions. The journal
shows what happened inside the running unit.

## Choose a sensor

In user mode run `antec-flux-temp --configure` as your desktop user. In
system mode use `sudo antec-flux-temp --configure --system`. Enter the number for each sensor and
the sampling interval in seconds. Press Enter to keep a current choice.
Review the TOML preview and type `y` to save. Pressing Enter at the final
prompt leaves the file unchanged.

You can also edit the TOML file directly. Missing files and omitted settings
use these defaults, also installed as
`/usr/share/doc/antec-flux-temp/examples/config.toml`.

```toml
cpu = "auto"
gpu = "auto"
sample_interval = 2.0
```

Set `sample_interval` to a number from 0.5 to 60 inclusive. The service
refreshes the panel every half second independently of the sensor interval.

| Operation | User mode | System mode |
| --- | --- | --- |
| Configuration | `~/.config/antec-flux-temp/config.toml` | `/etc/antec-flux-temp/config.toml` |
| Configure | `antec-flux-temp --configure` | `sudo antec-flux-temp --configure --system` |
| Restore defaults | `antec-flux-temp --reset-config` | `sudo antec-flux-temp --reset-config --system` |
| Apply changes | `systemctl --user restart antec-flux-temp.service` | `sudo systemctl restart antec-flux-temp.service` |

If `XDG_CONFIG_HOME` is an absolute path, the user file lives under that
directory instead of `~/.config`. Reset deletes the selected file without
a prompt. Back it up first if you want to keep custom settings. Switching
[service mode](../README.md#system-mode) leaves the configurations separate.

## Select a CPU

Use `"auto"` for the normal CPU reading. AMD `k10temp` prefers Tdie and
falls back to Tctl. Intel `coretemp` prefers package readings and falls back
to cores. The hottest available channel in the preferred group wins.

To follow a particular channel, copy its exact ID from `--list-sensors`.
For example, on a machine that reports this Tctl channel, set

```toml
cpu = "hwmon:k10temp:0000:00:18.3:tctl"
```

A channel such as `tccd1` measures an individual AMD chiplet. Select it
explicitly if that is the reading you want. Avoid copying another
machine's channel ID or relying on a `hwmonN` directory number.

## Select a GPU

In automatic mode the service tries NVIDIA GPUs through NVML in index
order and takes the first valid reading. If none works it tries Linux
hwmon, using the hottest eligible GPU channel.

- **Radeon** — `amdgpu` edge or unlabeled `temp1`.
- **Intel** — `xe` or `i915` GPU and package readings, including Xe `pkg`.
  Unlabeled `temp1` and Xe `temp2` are eligible too.

An integrated GPU needs its own supported channel. Automatic selection
excludes dedicated VRAM and junction readings. On mixed systems, pin the
intended card if the hottest sensor might belong to another device.

| Example `gpu` value | Selection |
| --- | --- |
| `"auto"` | Default order described above. |
| `"nvidia:0"` | First NVIDIA GPU only. Indices may change after a reboot. |
| `"nvidia:GPU-…"` | Use the full UUID from `--list-sensors` to follow the same card across index changes. |
| `"pci:0000:03:00.0"` | Supported hwmon GPU at that PCI address. Find yours with `lspci -D` from `pciutils`. |
| `"hwmon:amdgpu:0000:03:00.0:edge"` | One specific Radeon channel from `--list-sensors`. |
| `"none"` | Leave the GPU field unavailable, for example on a CPU-only machine. |

When a pinned sensor disappears its reading becomes unavailable. Only
choose an unambiguous ID. The existing `ANTEC_GPU` variable takes
precedence over TOML in user mode only. System mode ignores it. Test a one-off choice in your shell with

```sh
ANTEC_GPU=nvidia:0 antec-flux-temp --check
```

A user unit’s `Environment=ANTEC_GPU=…` override only affects that service.
Check `systemctl --user cat antec-flux-temp.service` for a previous override.
Remove that line from the drop-in if you want TOML to control GPU selection.
After editing the drop-in, run `systemctl --user daemon-reload` and restart the user service.

## JSON and exit codes

Use `--json` with either diagnostic below to get machine-readable output.

```sh
antec-flux-temp --list-sensors --json
antec-flux-temp --doctor --json
```

The inventory has a `sensors` array. Each entry contains `kind`, `label`,
`selector` and `millidegrees` (`null` when unavailable). `automatic` means
the sensor is eligible for automatic selection. Only pin a selector when
`unique` is true.

The diagnostic report includes `service_mode`, both `services` states,
`usb` details and the selected `config` scope. Each of `cpu` and `gpu`
shows the requested `selector`, actual `source` and `millidegrees`.
If the configuration cannot be read or is invalid, `--doctor --json`
returns only an `{"error": "..."}` object. Check the exit status before
parsing the report (1 for a file access error, 2 for invalid settings).

Service state is informational. A stopped service can still pass sensor
and USB checks.

| Command | Exit status |
| --- | --- |
| `--list-sensors` | 0 even if no sensors were found. |
| `--doctor` | 1 if USB checks fail or an enabled reading is missing. |
| `--check` | 0 if **either** reading is valid, 1 if neither is valid. |
| `--once` | 0 on a successful USB transfer, 1 on USB failure. |

Invalid options and invalid sensor settings return 2. A successful
`--once` confirms the transfer even if the frame contains missing readings.

### Test a single USB transfer

For routine checks, use `--check` or `--doctor` while the service runs.
For a real transfer, the panel must be free. Check the mode with
`antec-flux-temp --doctor`, then use only the matching block below.
If the stop command fails, skip the test. Run the final start command
even if the transfer fails. If the service was intentionally stopped
before testing, leave it stopped.

**User mode** (run as the logged-in desktop user)

```sh
systemctl --user stop antec-flux-temp.service &&
  antec-flux-temp --once
systemctl --user start antec-flux-temp.service
```

**System mode** (the transfer runs as the dedicated service account)

```sh
sudo systemctl stop antec-flux-temp.service &&
  sudo -u antec-flux-temp antec-flux-temp --system --once
sudo systemctl start antec-flux-temp.service
```

Stopping the service temporarily pauses updates. It does not change
the selected startup mode. Avoid running another foreground copy while
the service owns the panel.

## Troubleshooting

- **Missing temperature** — compare `--list-sensors` with `sensors` from
  `lm-sensors` or `nvidia-smi` if installed. Check the driver, label and
  configured ID. If NVML loses the card, the service retries with delays
  of 2 to 60 seconds.
- **Panel reads 99.9 °C** — the program discards readings outside 0–125 °C.
  Valid readings above the panel limit display as 99.9 °C and trigger a
  warning when they cross that limit. Check the underlying sensor.
- **Configuration error** — check the selected file and any `ANTEC_GPU`
  override. Correct the setting or reset the file, then restart the service.
- **No display** — check `lsusb -d 2022:0522`. A reconnected panel can take
  up to 30 seconds to be detected. In user mode, check the active local
  session. In system mode, check the account and USB rule.
- **After suspend** — look for `Resume detected` and a fresh `USB OK` in
  the [user](../README.md#user-mode) or [system](../README.md#system-mode)
  journal. On detecting time spent asleep, the service refreshes sensor
  paths and resets NVML. It retries the USB connection if a transfer fails.
  If recovery stalls, collect the journal and `--doctor` output before
  restarting. See [how to report a problem](../CONTRIBUTING.md#report-a-problem).
