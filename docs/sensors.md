# Sensors and diagnostics

## Check a reading

Run `antec-flux-temp --check` as your desktop user. The command reads the
sensors without sending anything to USB. For example, `CPU=40750 m°C GPU=44000
m°C source=nvidia:0` means 40.75 °C on the CPU and 44 °C on NVIDIA GPU 0.
The final hexadecimal bytes are the frame the program would send.

| Command | Behavior |
| --- | --- |
| `antec-flux-temp --help` | Show available options and exit. |
| `antec-flux-temp --version` | Show the program version and exit. |
| `antec-flux-temp --check` | Exit 0 if **either** sensor has a valid reading, 1 if neither does. |
| `antec-flux-temp --once` | Attempt one USB frame. Exit 0 on transfer, 1 on USB failure. |
| `antec-flux-temp` | Run continuously. The desktop service normally does this for you. |

Invalid options or an invalid `ANTEC_GPU` value return 2. A successful
`--check` with `GPU=None` means only the CPU was read. A successful `--once`
confirms the transfer even if the frame contains missing readings. Stop
the service before using `--once` or starting a foreground copy. Restart
the service afterwards to resume the regular refresh.

## How readings are chosen

- **AMD CPU** — `k10temp` Tdie takes priority over Tctl. On CPUs that expose
  both, 1.1.2 may show a different value from older versions.
- **Intel CPU** — `coretemp` package readings take priority over individual
  cores. The hottest available channel in the preferred group wins.
- **NVIDIA** — if NVML is available, automatic mode tries GPUs in index order
  and takes the first valid reading. If all fail, the service closes the
  session, falls back to hwmon and retries NVML at intervals of 2 to 60 seconds.
- **Radeon** — `amdgpu` edge or unlabeled `temp1`.
- **Intel GPU** — `xe` or `i915` GPU and package readings, including Xe `pkg`.
  Unlabeled `temp1` and Xe `temp2` are eligible too.

The hottest eligible hwmon GPU reading wins. A dedicated VRAM or junction
reading is never used in its place. An integrated GPU needs its own supported
channel. On mixed systems, pin the desired GPU if the hottest sensor might
belong to another device.

The program discards readings outside 0–125 °C. For valid readings over
99.9 °C the panel stays at 99.9 and the service logs a warning on transition.
Check the underlying sensors for the actual temperature.

## Select a GPU

Test one choice in your shell before making it permanent:

```sh
ANTEC_GPU=nvidia:0 antec-flux-temp --check
```

| Value | Selection |
| --- | --- |
| `auto` | Default order described above. |
| `nvidia:0` | First NVIDIA GPU only. Use `nvidia:1` for the second. Indices may change after reboot. |
| `pci:0000:03:00.0` | Radeon or Intel hwmon GPU at this example PCI address. Find yours with `lspci -D` from `pciutils`. |
| `none` | Leave the GPU field unavailable. |

Pinned selections do not switch to another card if a reading fails.
Use `systemctl --user edit antec-flux-temp.service` and insert the following
above the editor's discard line, replacing the value as needed:

```ini
[Service]
Environment=ANTEC_GPU=nvidia:0
```

Apply with `systemctl --user restart antec-flux-temp.service`. Set `auto`
to restore automatic selection. The service override applies only to the
service. Repeat the same `ANTEC_GPU=…` prefix when checking from your shell.

## Troubleshooting

- **Missing temperature** — run `sensors` from `lm-sensors` for hwmon or
  `nvidia-smi` for NVIDIA if installed. Check the driver and the channels
  listed above. Device paths refresh on change and every minute.
- **Configuration error** — check `systemctl --user cat antec-flux-temp.service`,
  correct the override and restart the service.
- **No display** — check `lsusb -d 2022:0522`. A reconnected panel can take
  up to 30 seconds to be detected. For a permission error, check that your
  graphical session is active and the supplied udev rule is installed.
- **Still stuck?** Review `journalctl --user -u antec-flux-temp -b -n 20`.
  The service logs changes of GPU source and sensor availability. See
  [how to report a problem](../CONTRIBUTING.md#report-a-problem).
