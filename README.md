# linux-vm-studio
Free, open-source (MIT) dark-UI visual manager for KVM/QEMU on Linux: detect virtualization, create/import/start/stop VMs, snapshots, disks and resource limits. Bring your own ISO. ES/EN.

## What it is

Linux VM Studio is a KVM/QEMU manager written in pure Python 3.9+ (standard library only). It makes no network connections, has no telemetry and no donation links.

**Status: alpha, under construction.** Only the groundwork exists so far: a safe command runner, input validators, a resource "limits guard" and ES/EN strings. Try the limits check:

```
python -m vmstudio limits --vcpus 2 --ram-mib 4096 --disk-gib 32 --json --lang en
make test
```

© 2026 Anthony Atencio / Elementx Corporation. MIT License.
