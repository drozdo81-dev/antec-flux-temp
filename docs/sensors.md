# Temperature sources

Run `antec-flux-temp --check` as your desktop user. The command displays
millidegrees Celsius, the GPU source and the outgoing frame without sending
anything to USB. Exit code 0 means at least one valid reading. Code 1
indicates no valid readings or an error. A missing reading shows as
`None` in diagnostics and uses the panel's unavailable code.

- AMD CPUs use k10temp Tctl, with Tdie as a fallback. Intel CPUs use
  coretemp package readings, then core readings. The highest available
  reading in the preferred group wins.
- NVIDIA uses NVML if the library and driver are available. Automatic
  selection tries device indices in order and takes the first valid reading.
  On failure of all devices, the service closes the NVML session, tries
  hwmon and retries NVML on the next sample. Changes of GPU source are
  reported to the user journal.
- Radeon uses amdgpu edge. Intel uses GPU or package channels, including
  the Xe `pkg` label. Unlabeled temp1 and Xe temp2 can also be used.
  The highest eligible hwmon GPU temperature wins. No dedicated VRAM or
  junction reading is substituted.
- hwmon channels are rediscovered once per minute and on stale-path errors.
  A newly connected device may take up to a minute to appear.
- Readings outside 0–125 °C are discarded. Values over 99.9 °C within
  that range are capped on the display and a warning is logged on transition.
  Consult the underlying sensors for thermal monitoring.

## Select a GPU

Set one value of `ANTEC_GPU` to override automatic selection. Try it first:

```sh
ANTEC_GPU=nvidia:1 antec-flux-temp --check
```

| Value | Selection |
| --- | --- |
| `auto` | Default order described above |
| `nvidia:1` | NVIDIA index 1 only. Indexing starts at 0 and order can change on reboot. |
| `pci:0000:03:00.0` | Only an eligible hwmon GPU at this example PCI address, as listed by `lspci -D` |
| `none` | Leave the GPU field unavailable |

Explicit selections never substitute a different card when a reading fails.
To persist a choice, run `systemctl --user edit antec-flux-temp.service`
and add the following lines with the appropriate value:

```ini
[Service]
Environment=ANTEC_GPU=nvidia:1
```

Apply with `systemctl --user restart antec-flux-temp.service`.
Remove that line or use `auto` to restore automatic selection.
