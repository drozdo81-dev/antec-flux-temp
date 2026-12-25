# Contributing to antec-flux-temp

## Report a problem

Search [existing issues](https://github.com/drozdo81-dev/antec-flux-temp/issues)
first. A useful report includes the case edition, OS and kernel versions,
CPU and GPU models, graphics driver, steps to reproduce, and the expected and
observed readings. Include whether the problem follows login, suspend or a GPU change.

Collect only the relevant output as your desktop user:

```sh
antec-flux-temp --version
antec-flux-temp --check
lsusb -d 2022:0522
systemctl --user is-active antec-flux-temp.service
journalctl --user -u antec-flux-temp.service -b -n 20 --no-pager
```

Report any `ANTEC_GPU` override separately. Remove usernames, hostnames,
serial numbers and unrelated log entries before posting. For a sensor
discrepancy, include the driver name, channel labels and readings from the
same time. A [hardware report](https://github.com/drozdo81-dev/antec-flux-temp/issues/new)
is especially useful for configurations currently marked as simulated.

## Build and test

On Kubuntu amd64, install the build and test dependencies. The Python
module loads libusb during import. NVML and a physical panel are optional
for the unit tests.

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
