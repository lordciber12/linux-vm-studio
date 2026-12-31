# Architecture

Pure Python 3.9+, standard library only, no network access (a test bans `socket`, `urllib`
and `http` imports in `vmstudio/`).

| Module | Role |
| --- | --- |
| `validate.py` | Input validators (VM names, snapshot names, positive integers, paths). |
| `runner.py` | `Runner`: runs argument lists with `shell=False`; results are plain data. Tests inject a recording runner. |
| `limits.py` | Limits guard: `HostInfo`, caps, `check_request`, profiles, `read_host_info`. |
| `doctor.py` | Host readiness checks over an injectable environment; produces checks with fix commands. |
| `deps.py` | One table of distro package names and the `install_deps` gate (dry run unless `--yes` plus the typed word `INSTALL`). |
| `xmlgen.py` | libvirt domain XML via ElementTree (values are escaped; consoles listen on 127.0.0.1). |
| `backend.py` | `Backend` interface; `FakeBackend` (in-memory, used by `--demo`) and `LibvirtBackend` (runs `virsh` and `qemu-img`). |
| `i18n.py` | ES/EN message catalogue; tests check both languages have every key. |
| `viewmodel.py` | GUI logic without tkinter (rows, pills, wizard state, limits feedback) so it is unit-testable. |
| `gui.py` | tkinter dark UI; slow operations run in worker threads. |
| `cli.py` / `__main__.py` | argparse CLI (`vm-studio-cli`, `python3 -m vmstudio`). |

## Data flow

CLI/GUI → validators → limits guard → backend → runner → `virsh` / `qemu-img`.
Nothing is executed through a shell. The real backend is exercised only by tests with a recording
runner, plus `qemu-img` integration tests when the binary is installed.

## Layout

- `assets/` logo, banner and social preview SVGs. `docs/` documentation. `packaging/` desktop entry.
- `install.sh` user-level installer; program files go to `~/.local/share/vm-studio-app` (separate
  from the disks in `~/.local/share/vm-studio/disks`, which uninstall never touches).
- `ci/github-workflows/tests.yml.example` an inert CI example (copy it to `.github/workflows/` by hand).
