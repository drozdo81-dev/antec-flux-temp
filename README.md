# Antec FLUX Pro temperature display for Linux

> This is an independent, community-developed open-source project. It is not affiliated with, endorsed by, or sponsored by Antec, Inc. All trademarks belong to their respective owners.

An unofficial Linux service for the Antec FLUX Pro temperature display.
It does not control fans or pumps.

## Compatibility and test status (1.1.0)

Requires USB 2022:0522 revision 0006, interrupt OUT endpoint 03 and a local
graphical session with systemd, udev and logind. Tested on Kubuntu amd64
with the FLUX Pro Noctua Edition.

| Device | Temperature source | Validation |
| --- | --- | --- |
| AMD Ryzen | k10temp Tctl | Hardware tested |
| NVIDIA | NVML, GPU 0 | Hardware tested |
| Intel CPU | coretemp package or hottest core | Simulated only, hardware untested |
| Radeon | amdgpu edge or unlabeled temp1 | Simulated only, hardware untested |
| Intel GPU | xe or i915 hwmon when exposed | Simulated only, hardware untested |
| CPU only | GPU field unavailable | Simulated only, hardware untested |

NVML is optional. A usable NVIDIA reading takes priority, otherwise the
highest eligible GPU reading is shown. Integrated graphics work only if
the driver exposes a supported sensor. Missing readings use the panel's
unavailable code. VRAM is not used as a substitute for GPU temperature.

The service samples every two seconds and sends each reading four times to
keep the display lit. It retries USB access after disconnects. Temperatures
above 99.9 °C up to 125 °C are capped at 99.9 on the display.

## Build and install

Download the amd64 .deb from GitHub Releases and run the apt command below from its directory (omit dist/). To build from source instead, run all three commands from the repository root.

```sh
python3 -m unittest discover -s tests -v
./build.sh
sudo apt install ./dist/antec-flux-temp_1.1.0-1_amd64.deb
```

Enable autostart for your account after installation. Reboot once to apply
the USB rule and start the service at login.

```sh
systemctl --user daemon-reload
systemctl --user enable antec-flux-temp.service
```

If migrating from a local script, back up and move any same-named unit and
its default.target.wants link out of ~/.config/systemd/user before enabling.
Check for an older overriding USB rule in /etc/udev/rules.d.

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
systemctl --user disable --now antec-flux-temp.service
sudo apt remove antec-flux-temp
```

## License

[MIT](LICENSE)
