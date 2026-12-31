# linux-vm-studio
Free, open-source (MIT) dark-UI visual manager for KVM/QEMU on Linux: detect virtualization, create/import/start/stop VMs, snapshots, disks and resource limits. Bring your own ISO. ES/EN.

## What it is

Linux VM Studio is a KVM/QEMU manager written in pure Python 3.9+ (standard library only). It makes no network connections, has no telemetry and no donation links.

**Status: alpha, under construction.** Only the groundwork exists so far: a safe command runner, input validators, a resource "limits guard" and ES/EN strings. Try the limits check:

```
python -m vmstudio limits --vcpus 2 --ram-mib 4096 --disk-gib 32 --json --lang en
make test
```

VM commands (a `--demo` flag uses an in-memory backend with 2 fake VMs and touches nothing; `--uri` defaults to `qemu:///session`; disks live in `~/.local/share/vm-studio/disks`):

```
python -m vmstudio --demo --json list
python -m vmstudio create myvm --iso ~/Downloads/distro.iso --vcpus 2 --ram-mib 4096 --disk-gib 32 [--sha256 HEX]
python -m vmstudio {import,start,stop,delete,edit} ...
python -m vmstudio snapshot {create,list,restore,delete} NAME [SNAP]
python -m vmstudio disk {info,grow} NAME
```

ISOs and images must be local files (nothing is ever downloaded). Force-stop, delete and snapshot restore need `--yes`. Disks can only grow. The real backend runs `virsh` and `qemu-img`; it is only exercised by unit tests with a recording runner and, for `qemu-img`, by integration tests when the binary is installed (these are skipped otherwise). Nothing here has booted a VM.

## GUI (dark, tkinter)

```
python -m vmstudio.gui --demo        # fake in-memory VMs, touches nothing
vm-studio --uri qemu:///session      # after `pip install .`
python -m vmstudio gui [--demo]      # same window, via the CLI
```

A sidebar with the VM list and state pills (running / stopped / paused), a detail panel with CPU/RAM/disk bars drawn against the limits-guard caps, and buttons Start, Stop, Force stop, Snapshot, Restore, Console, Delete (force stop, restore and delete always ask first). The New VM wizard goes source (ISO or import) → resources with live limits feedback → review → create. The Doctor screen lists checks as green/amber/red, can show each fix command, and "Install with my consent" shows the exact command, defaults to Cancel and only enables Install after you type `INSTALL`. ES/EN can be switched at runtime (default from `LANG`). Console starts `virt-viewer`/`remote-viewer` only if installed, otherwise it shows the display URI. Slow operations run in worker threads so the window stays responsive.

It needs `tkinter` (a distro package such as `python3-tk`); without it the command prints a message pointing to the CLI and exits with status 2. In `--demo` mode the Doctor screen uses canned data and the installer is only simulated.

![Main window in demo mode](docs/images/main.png)

The screenshot was captured from the demo window running under Xvfb.

© 2026 Anthony Atencio / Elementx Corporation. MIT License.
