# Contributing to antec-flux-temp

## Report a problem

Search [existing issues](https://github.com/drozdo81-dev/antec-flux-temp/issues)
first. A useful report includes the case edition, OS and kernel versions,
CPU and GPU models, graphics driver, steps to reproduce, and the expected and
observed readings. State which service mode you use and whether the problem
follows boot, login, suspend or a GPU change.

Collect the relevant output before restarting the service. In user mode, run

```sh
antec-flux-temp --version
antec-flux-temp --doctor
antec-flux-temp --list-sensors
journalctl --user -u antec-flux-temp.service -b -n 20 --no-pager
```

In system mode, run `sudo -u antec-flux-temp antec-flux-temp --doctor --system`
and `sudo journalctl -u antec-flux-temp.service -b -n 20 --no-pager`.
For machine-readable reports, both diagnostic commands support `--json`.

Include any `ANTEC_GPU` override separately. Review text and JSON before
posting. Remove usernames, hostnames, file paths containing personal data,
GPU UUIDs, serial numbers and unrelated log entries. For a sensor
discrepancy, include the driver name, channel labels and readings from the
same time. A [hardware report](https://github.com/drozdo81-dev/antec-flux-temp/issues/new)
is especially useful for configurations currently marked as simulated.

## Build and test

On Kubuntu amd64, install the build and test dependencies. Building the
package requires dpkg 1.21.9 or newer for `dpkg-deb --threads-max`.
This requirement applies only to building from source. Use Python 3.11
or newer, or install `python3-tomli` for Python 3.8–3.10. The unit
tests use libusb. NVML and a physical panel are optional.

```sh
sudo apt install git python3 dpkg coreutils libusb-1.0-0 systemd udev init-system-helpers
git clone https://github.com/drozdo81-dev/antec-flux-temp.git
cd antec-flux-temp
```

Use a fresh checkout. Run these steps from the repository root as an
ordinary user. Check that each step succeeds before continuing.

```sh
python3 -B -m unittest discover -s tests -v
./build.sh
(cd dist && sha256sum -c SHA256SUMS)
./tests/package-lifecycle.sh dist/*.deb
```

The build places the package and checksum in `dist/`. To exercise the
upgrade path, pass the path to a verified older package as a second
argument to `tests/package-lifecycle.sh`. Keep older packages outside
`dist/` so the glob matches one file. The script runs maintainer code as
your user against a temporary dpkg database and intercepts service calls.
Use only trusted packages. It does not test a real desktop login.

To install your own build, follow the [installation instructions](README.md#install)
from `dist/`. Use the actual filename if the version differs.

## Hardware checks

Record the package version, service mode, drivers and sensor IDs for each
test. Separate results obtained on a physical case from simulated inputs
and tests in a VM. These checks change the service on the whole machine,
so use a test installation and save any existing configurations first.

1. With the default user service, verify the panel after desktop login.
   Compare `--check` and both displayed readings with the driver outputs.
2. Select a channel reported by `--list-sensors`, restart the service and
   check the selected source. Try `--reset-config` and restart again.
3. Switch to [system mode](README.md#system-mode). Verify the system
   service runs as `antec-flux-temp` and the user service is inactive.
   Reboot and check the display before login, after login and after logout.
4. Suspend and resume. Check for fresh readings, flicker and journal
   errors. Repeat after returning to user mode. Record the time to recover.
5. Confirm the original service mode and settings are restored after testing.

## Submit changes

- Keep each pull request focused. Describe the behavior before and after the
  change and add a regression test for bug fixes.
- Separate simulation results from physical tests. List the panels, drivers
  and sensors tested, plus any untested combinations.
- For display changes, check the panel visually for flicker and record any
  login or suspend tests. See [sensor diagnostics](docs/sensors.md).
- Update documentation for changed options, output, dependencies or startup
  behavior. Keep built packages and private diagnostic logs out of Git.
- Contributions are distributed under the project's [MIT license](LICENSE).
