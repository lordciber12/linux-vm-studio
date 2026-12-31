# Prior art / Trabajo previo

Linux VM Studio does not replace the tools below; they are older, more capable and better tested.
This page says what each is good at and when you should pick it instead. The descriptions come from
general knowledge of those projects and were **not** re-tested here; check their own documentation
for current details.

| Tool | What it is | Strengths | Trade-offs | When to choose it instead |
| --- | --- | --- | --- | --- |
| virt-manager | Desktop GUI for libvirt | The most capable: every device and option, remote hosts | Exposes libvirt/XML terms; many options for a newcomer | You need fine hardware control, many VMs or remote hosts |
| GNOME Boxes | Simple GNOME VM app | Very simple creation flow | Fewer settings you can change after creation | You want the simplest experience on GNOME |
| Cockpit Machines | Cockpit plug-in, in the browser | Remote/server management through a web UI | Needs Cockpit; advanced hardware via XML | You manage servers through a browser |
| Quickemu / Quickgui | QEMU wrapper (not libvirt) that downloads OS images | One-command VMs with downloaded images | Downloads images (this project never does); not libvirt | You want automatic OS image fetching |
| Proxmox VE | A full hypervisor operating system | Clusters, storage, backups, web UI | It is an OS you install on a machine, not a desktop app | You are building a dedicated virtualization host |

## Where Linux VM Studio tries to be different

1. **Doctor with exact fix commands.** It reports what is missing and prints the command for your
   distro family (package names are *not* verified on every distro).
2. **Host-aware limits.** VM sizes are capped against your host's threads, RAM and free disk.
3. **Snapshot-first.** Snapshots are one command or button away, and restore asks for confirmation.
4. **Bring your own ISO.** No downloads, no bundled images, no network access at all.
5. **No telemetry**, standard library only, user-level by default.

## Where it is behind

Fewer features, far less testing (see [VERIFICATION.md](VERIFICATION.md)), x86-64 oriented, no
remote hosts, no advanced networking. If you need those, use the tools above.
