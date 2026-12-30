# Verification record (0.1.0 alpha)

What was actually run in the build sandbox, and what was not. Nothing here is a promise that the
software works on your machine. Spanish summary at the end.

## Environment

- Python 3.13.5 only (`/usr/bin/python3`, `/usr/bin/python3.13`). No 3.9, 3.12 or other interpreter.
- Running as root inside a container; no `/dev/kvm`, no CPU virtualization flags, no libvirt, no
  `virsh`, no `qemu-img`, no `qemu-system-x86_64`.
- `tkinter` not installed (`xvfb-run` exists but is useless without tkinter).
- No `pip`, no `ensurepip`, no `setuptools`, no `wheel`; `shellcheck` not installed.
- No SVG renderer (no `rsvg-convert`, `inkscape`, ImageMagick or Pillow).

## Commands and results (final tree)

| Command | Exit code | Result |
| --- | --- | --- |
| `python3 -m compileall -q vmstudio tests` | 0 | all modules compile |
| `python3 -m unittest discover -s tests -t .` | 0 | **Ran 251 tests, OK (skipped=19)** |
| `sh -n install.sh` | 0 | no syntax errors |
| `python3 -m vmstudio --help` | 0 | CLI usage printed (as `vm-studio-cli`) |
| `python3 -m venv /tmp/v` | 1 | **failed**: `ensurepip` is not available |
| `python3 -m pip --version` | 1 | **failed**: `No module named pip` |

### Test counts

- **Total: 251** (224 existing + 27 in `tests/test_packaging.py`).
- **Passed: 232. Failed: 0. Errors: 0. Skipped: 19.**

### The 19 skipped tests, and why

- **6** in `tests/test_gui.py` (`TestGuiSmoke`: console URI, doctor and consent, force stop/delete
  confirmation, language switch, list/detail/start/stop, wizard create): *tkinter is not installed*.
- **13** in `tests/test_qemu_img_integration.py` (`TestRealQemuImg`: create, delete, disk info,
  grow, edit, grow with internal snapshot, import accepted formats, import garbage, backing file,
  other formats, oversized virtual size, external VMDK extent, internal snapshots):
  *qemu-img is not installed*.

So the GUI widgets and the real `qemu-img` code paths were **not exercised** in this run.

### Packaging checks done by tests and by hand

- `install.sh`: `--help`, refusal as root (a stub `id` that reports uid 0 is placed first in `PATH`;
  the sandbox is really root, so this also shows the refusal), unknown option (exit 2), `--dry-run`
  writes nothing, install into a temporary `HOME`, the installed `vm-studio-cli --demo --json list`
  runs, uninstall removes only files it installed and keeps `~/.local/share/vm-studio/disks`.
- SVGs: every `.svg` parses with `xml.etree`; sizes, brand colours, no scripts/external references.
- Repo-wide scan for forbidden strings (payment-link and placeholder wording) finds nothing.

### pip install: NOT VERIFIED

`python3 -m venv` and `pip` are unavailable here (commands above), so
`pip install .`, the `vm-studio-cli`/`vm-studio` entry points from `pyproject.toml`, and `pipx`
were **not** exercised. The README therefore does not present them as working. `pyproject.toml`
metadata (version, classifiers) was edited but never built.

## Not verified

- Booting a real VM with KVM; real libvirt on a desktop distribution.
- Distro package names in `deps.py` and OVMF paths in `doctor.py` on real systems.
- Networking, bridges, live resize, Wayland, any real display other than the existing screenshot.
- Python 3.9 and 3.12 (named in the CI example): **not run**. Only 3.13.5 ran.
- The CI example `ci/github-workflows/tests.yml.example` has never run.
- SVG artwork rendering in browsers (XML validity only).
- `docs/images/main.png` is a real capture of the demo GUI (fake VMs) from an earlier slice; it could
  not be regenerated in this sandbox because tkinter is missing.

## Resumen en español

En el sandbox solo había Python 3.13.5, sin KVM, libvirt, qemu-img, tkinter ni pip. Se ejecutaron
251 pruebas: 232 pasaron, 0 fallaron y 19 se omitieron (6 de la GUI por falta de tkinter y 13 de
qemu-img por falta del binario). La instalación con pip/pipx, el arranque de VMs reales, los nombres
de paquetes por distro, las rutas de OVMF, redes, Wayland y otras versiones de Python **no** se
verificaron.
