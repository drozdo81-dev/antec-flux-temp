# Antec FLUX Pro temperature display for Linux

> This is an independent, community-developed open-source project. It is not affiliated with, endorsed by, or sponsored by Antec, Inc. All trademarks belong to their respective owners.

A small, unofficial user service that shows AMD CPU and NVIDIA GPU temperatures
on the case display. Tested on Kubuntu amd64 with the FLUX Pro Noctua Edition.
No fan or pump control.

## Hardware requirements

- One USB panel with ID 2022:0522, revision 0006, interrupt OUT endpoint 03.
- AMD k10temp with the Tctl sensor and an NVIDIA driver providing NVML (GPU 0).
- A local graphical session with systemd, udev and logind. AMD Radeon and Intel GPUs are not supported. Other panels and
  GPU vendors have not been tested.

The service samples every two seconds and sends each reading four times to
keep the display lit. It retries USB access after disconnects. Temperatures
above 99.9 °C up to 125 °C are capped at 99.9 on the display.

## Build and install

Run these commands from the repository root on Kubuntu with the NVIDIA driver installed.

```sh
python3 -m unittest discover -s tests -v
./build.sh
sudo apt install ./dist/antec-flux-temp_1.0.0-2_amd64.deb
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
