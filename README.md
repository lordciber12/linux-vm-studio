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

© 2026 Anthony Atencio / Elementx Corporation. MIT License.
