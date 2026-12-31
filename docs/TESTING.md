# Testing

Everything uses the standard library `unittest`; no extra packages are needed.

```sh
python3 -m compileall -q vmstudio tests
python3 -m unittest discover -s tests -t . -v
sh -n install.sh
```

`make test` runs the same suite. Exact counts from the last run are in
[VERIFICATION.md](VERIFICATION.md).

## What is covered

- Validators, limits math, XML generation, i18n key parity (ES/EN), doctor and deps tables.
- The backends: the in-memory fake, and the libvirt backend against a recording runner
  (no real `virsh` is invoked).
- CLI behaviour including the typed-`INSTALL` gate and `--yes` confirmations.
- View-model logic without tkinter; no-network import ban.
- `tests/test_packaging.py`: SVG validity, repo-wide forbidden strings, README/docs structure,
  desktop entry, license holder, version consistency, `install.sh` (syntax, `--help`, refusal as
  root through a stub `id` in `PATH`, dry run, install/uninstall inside a temporary `HOME`).

## Tests that skip themselves

- GUI smoke tests skip when `tkinter` is not installed. To run them under a virtual display:
  `xvfb-run -a python3 -m unittest tests.test_gui -v` (needs `python3-tk` and `xvfb`).
- `tests/test_qemu_img_integration.py` skips when `qemu-img` is not installed. It only creates
  files in temporary directories.

A skip is not a pass: see VERIFICATION.md for which tests skipped in the recorded run.

## Not tested

Real VM boots, a real libvirt daemon, real distro package names, networking, live resize, Wayland,
and Python versions other than the one noted in VERIFICATION.md. The CI example in
`ci/github-workflows/tests.yml.example` (Python 3.9 and 3.12) has never been run.
