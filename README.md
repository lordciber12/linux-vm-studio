<p align="center">
  <img src="assets/banner.svg" alt="Linux VM Studio - banner" width="100%">
</p>

<p align="center">
  <a href="#english">English</a> · <a href="#espanol">Español</a> ·
  <a href="#download--descargar">Download / Descargar</a> ·
  <a href="#honest-limitations--limitaciones-honestas">Honest limitations / Limitaciones honestas</a>
</p>

<p align="center">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-22d3ee">
  <img alt="Platform: Linux" src="https://img.shields.io/badge/platform-Linux-8b5cf6">
  <img alt="Python 3.9+" src="https://img.shields.io/badge/python-3.9%2B-22d3ee">
  <img alt="free and open source" src="https://img.shields.io/badge/price-free-8b5cf6">
  <img alt="no telemetry" src="https://img.shields.io/badge/telemetry-none-22d3ee">
  <img alt="status: alpha" src="https://img.shields.io/badge/status-alpha-orange">
</p>

<a id="english"></a>

# Linux VM Studio

**A small, dark-themed desktop manager for KVM/QEMU virtual machines that tells you the truth.**
Create a VM from your own ISO, keep it inside sane limits for your machine, take a snapshot
before you break something, and get the *exact* command to fix whatever your host is missing.
Pure Python (standard library only), no network, no telemetry, free and MIT-licensed.

> **Alpha (0.1.0).** It is unit-tested, but it has **not** been run against a real KVM host
> in the environment where it was built. Please read
> [Honest limitations](#honest-limitations--limitaciones-honestas) before you rely on it.

![Main window in demo mode](docs/images/main.png)

*A real screenshot (demo mode, fake VMs): the GUI running with `--demo` under Xvfb.
The two VMs shown are in-memory fakes; nothing was created on any host.*

## Download / Descargar

**There are no release binaries yet.** / **Todavía no hay binarios de lanzamiento.**
Install from source (Python 3.9+, nothing else to download):

```sh
git clone https://github.com/lordciber12/linux-vm-studio
cd linux-vm-studio
python3 -m vmstudio doctor      # what does this host still need? (read-only)
./install.sh --user             # copies files into ~/.local, no sudo, no network
```

`install.sh` refuses to run as root, uses no `sudo` and no network. `./install.sh --dry-run`
shows what it would do; `./install.sh --uninstall` removes only what it installed (your VMs
and disks are never touched). You can also skip installing and run
`python3 -m vmstudio ...` straight from the checkout.

A `pip`/`pipx` install is declared in `pyproject.toml`, but **it is unverified**: `pip` and
`venv` were not available in the sandbox where this was built, so it is not documented here
as a working method. See [docs/VERIFICATION.md](docs/VERIFICATION.md).

## Features

- **Doctor**: checks CPU virtualization flags, `/dev/kvm`, groups, `virsh`, `qemu-img`,
  `qemu-system-x86_64`, the libvirt service, UEFI firmware (OVMF) and `swtpm`, and prints the
  exact fix command for your distro family (Debian/Ubuntu, Fedora/RHEL, Arch, openSUSE).
- **Host-aware limits guard**: refuses VM sizes that would starve your own machine.
- **Create from your own ISO** (optional SHA-256 check) or **import** a qcow2/raw/vmdk/vdi image.
- **Start / stop / force stop / delete**, with confirmation for anything destructive.
- **Snapshots**: create, list, restore, delete.
- **Disks**: info and grow-only resize. **Edit** vCPUs/RAM/disk of a shut-off VM.
- **GUI** (tkinter, dark): VM list with state pills, resource bars, New VM wizard, Doctor screen,
  ES/EN switch at runtime. **CLI** with `--json` output for scripts.
- **Demo mode** (`--demo`): in-memory fake VMs, touches nothing.
- Spanish and English throughout.

## Quick start

```sh
python3 -m vmstudio --demo list                 # try it with fake VMs, touches nothing
python3 -m vmstudio doctor                      # host readiness, with fix commands
python3 -m vmstudio gui --demo                  # the GUI (needs tkinter, e.g. python3-tk)
```

Real VMs use libvirt (`--uri` defaults to `qemu:///session`, so no root is needed for the
default per-user setup). Disks live in `~/.local/share/vm-studio/disks`.

## CLI examples

```sh
python3 -m vmstudio limits --vcpus 2 --ram-mib 4096 --disk-gib 32
python3 -m vmstudio create myvm --iso ~/Downloads/distro.iso --vcpus 2 --ram-mib 4096 --disk-gib 32 \
    --sha256 <expected-hash>
python3 -m vmstudio start myvm
python3 -m vmstudio snapshot create myvm before-upgrade
python3 -m vmstudio snapshot list myvm
python3 -m vmstudio snapshot restore myvm before-upgrade --yes
python3 -m vmstudio disk grow myvm --size-gib 64
python3 -m vmstudio edit myvm --ram-mib 6144
python3 -m vmstudio stop myvm            # polite shutdown
python3 -m vmstudio stop myvm --force --yes
python3 -m vmstudio delete myvm --remove-disk --yes
python3 -m vmstudio --json list
```

After `./install.sh --user` the same commands are available as `vm-studio-cli ...`, and the GUI
as `vm-studio`. More in [docs/USAGE.md](docs/USAGE.md).

## Safety model

- **Nothing runs as root.** The app never needs it; `install.sh` refuses to run as root. The default
  libvirt URI is per-user (`qemu:///session`).
- **`install-deps` is opt-in and typed.** By default it only prints the command (dry run). It runs
  a package-manager command through `sudo` or `pkexec` only if you pass `--yes` **and** type the
  word `INSTALL`. That single command is the only place elevation is ever requested.
- **No network.** The code imports no networking modules (a test enforces this). Nothing is
  downloaded: not ISOs, not images, not updates.
- **No telemetry.** No analytics, no phone-home, no accounts.
- **Your own or official ISO only.** Nothing is bundled. Verify the download yourself, or let the
  tool check a SHA-256 you provide.
- Commands run as argument lists, never through a shell. VM names and paths are validated;
  imported images with backing files or external extents are refused; VM consoles listen on
  `127.0.0.1` only.
- Force stop, delete and snapshot restore always need confirmation.

## Limits guard

Before a VM is created or edited, the requested size is checked against your host:

| Resource | Cap |
| --- | --- |
| vCPUs | host threads − 1 (at least 1) |
| RAM | host RAM minus a reserve of max(25 %, 2048 MiB) |
| Disk | 90 % of free space on `/` (minimum VM disk: 8 GiB) |

Over the cap, the tool refuses and says what the maximum is. `limits` previews a size without
creating anything; the GUI wizard shows the same feedback live. Profiles (light / balanced /
performance) suggest sizes clamped to these caps.

## Snapshot workflow

Snapshot-first means: take one *before* the risky thing.

```sh
python3 -m vmstudio snapshot create myvm clean-install     # right after installing the OS
python3 -m vmstudio snapshot create myvm before-upgrade    # before anything risky
# ... something went wrong ...
python3 -m vmstudio snapshot restore myvm before-upgrade --yes
python3 -m vmstudio snapshot delete myvm clean-install     # tidy up when you no longer need it
```

Snapshots are created by libvirt (`virsh snapshot-create-as`). Taking them is a habit the UI makes
easy, not something done silently for you. Whether snapshots work on a given disk/VM configuration
with real libvirt has **not** been verified here.

## How it compares

Other tools are excellent and mature. Linux VM Studio is young, so use it where its focus helps.

| Tool | What it is | When to choose it instead |
| --- | --- | --- |
| **virt-manager** | The most capable libvirt GUI; exposes libvirt/XML terms and every hardware option. | You need fine-grained hardware control, many VMs, remote hosts, or you already know libvirt. |
| **GNOME Boxes** | Very simple desktop VM app; fewer options to change after creation. | You want the simplest possible "make a VM" experience on GNOME. |
| **Cockpit Machines** | Browser-based management; needs Cockpit; advanced hardware goes through XML. | You manage a server through a web UI or want remote management. |
| **Quickemu / Quickgui** | A QEMU wrapper that downloads OS images; it is not libvirt-based. | You want one-command VMs with automatic OS image downloads. |
| **Proxmox VE** | A full hypervisor operating system. | You are building a dedicated virtualization host or cluster. |

Our honest positioning: **doctor with exact fix commands**, **host-aware limits**,
**snapshot-first**, and **bring-your-own-ISO** (nothing downloaded). Details and caveats in
[docs/PRIOR_ART.md](docs/PRIOR_ART.md).

## Honest limitations / Limitaciones honestas

**We do not promise compatibility** with any distribution, hardware, libvirt/QEMU version or
desktop. This is alpha software. What has and has not been checked:

**VERIFIED in the build sandbox** (details and exact counts: [docs/VERIFICATION.md](docs/VERIFICATION.md))

- The full unit-test suite runs and passes (some tests skip, with reasons listed there).
- The code compiles; the CLI runs; demo mode works; `doctor` runs and reports failures correctly on a
  host with no KVM.
- XML generation, validators, limits math, i18n, view-model logic, the typed-`INSTALL` gate.
- `install.sh`: syntax check, `--help`, refusal as root (using a stub `id`), dry run, install and
  uninstall into a temporary home, and the installed launcher running in demo mode.
- All SVG assets parse as XML.
- The screenshot above exists in the repository (made in an earlier slice from the demo GUI under Xvfb). It could **not** be re-captured in this final sandbox (no tkinter), and it is the only evidence of a real display.

**NOT VERIFIED**

- A **real VM boot with KVM** (the sandbox has no `/dev/kvm`).
- **Real libvirt** on a desktop distribution (the libvirt backend is tested with a recording runner only).
- **Distro package names** in the doctor/install tables.
- **OVMF firmware paths** on each distro.
- **Networking and bridges** (only the per-user default network is generated).
- **Live resize** of running VMs (editing is for shut-off VMs only).
- **Wayland**, and any real display other than the one in the screenshot.
- **`pip`/`pipx` installation** (pip and venv were unavailable).
- **Python versions other than 3.13**: 3.9 and 3.12 are claimed but were **not run**.
- The SVG artwork has been validated as XML but **not rendered** in a browser here.
- `qemu-img`-backed tests were **skipped** (binary missing) and the GUI tests were **skipped**
  (tkinter missing) in the final run.

## FAQ

**Does it download ISOs?** No. Never. Download an official ISO yourself.

**Do I need root?** No for normal use. Only `install-deps`, after you type `INSTALL`, asks your
elevation tool (`sudo`/`pkexec`) to install packages.

**Why not just use virt-manager?** If virt-manager works for you, keep using it. This project is for
people who want fewer terms, hard guardrails and a doctor that says what to do.

**Does it work on Wayland / my distro?** Unknown, see the limitations. Reports are welcome.

**Windows or macOS?** No. Linux with KVM only.

**Is anything sent anywhere?** No.

## Contributing

Issues and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Run the tests with
`python3 -m unittest discover -s tests -t .`. Please do not add network access or telemetry.

## Security

Please report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

## Roadmap

- Verify on real KVM hosts and on several distributions; record the results in `docs/VERIFICATION.md`.
- Verify pip/pipx packaging and publish release artifacts.
- Optional: more networking choices, live-resize research, Wayland testing.
- Not planned: downloading images, telemetry, accounts.

See [CHANGELOG.md](CHANGELOG.md).

---

<a id="espanol"></a>

# Linux VM Studio (Español)

**Un gestor de escritorio pequeño y oscuro para máquinas virtuales KVM/QEMU que te dice la verdad.**
Crea una VM desde tu propia ISO, mantenla dentro de límites sensatos para tu equipo, haz un
snapshot antes de romper algo y obtén el comando *exacto* para arreglar lo que le falte a tu
sistema. Python puro (solo biblioteca estándar), sin red, sin telemetría, libre y con licencia MIT.

> **Alfa (0.1.0).** Tiene pruebas unitarias, pero **no** se ha ejecutado contra un host KVM real
> en el entorno donde se construyó. Lee las
> [Limitaciones honestas](#limitaciones-honestas) antes de depender de él.

*Captura real (modo demo, VMs falsas) más arriba: la interfaz con `--demo` bajo Xvfb.*

<a id="descargar"></a>

## Descargar

**Todavía no hay binarios de lanzamiento.** Instala desde el código fuente (Python 3.9+):

```sh
git clone https://github.com/lordciber12/linux-vm-studio
cd linux-vm-studio
python3 -m vmstudio doctor      # ¿qué le falta a este equipo? (solo lectura)
./install.sh --user             # copia archivos a ~/.local, sin sudo y sin red
```

`install.sh` se niega a ejecutarse como root, no usa `sudo` ni red. `--dry-run` muestra lo que haría;
`--uninstall` quita solo lo que instaló (tus VMs y discos no se tocan). La instalación con
`pip`/`pipx` está declarada en `pyproject.toml` pero **no está verificada** (en el entorno de
construcción no había `pip` ni `venv`), así que no se documenta como método que funcione.

## Características

- **Doctor**: revisa virtualización de CPU, `/dev/kvm`, grupos, `virsh`, `qemu-img`,
  `qemu-system-x86_64`, el servicio libvirt, firmware UEFI (OVMF) y `swtpm`, e imprime el comando
  exacto para tu familia de distro.
- **Límites según tu equipo**: rechaza tamaños de VM que dejarían tu máquina sin recursos.
- **Crear desde tu propia ISO** (con comprobación SHA-256 opcional) o **importar** imágenes
  qcow2/raw/vmdk/vdi.
- **Iniciar / apagar / forzar apagado / eliminar**, con confirmación en lo destructivo.
- **Snapshots**: crear, listar, restaurar, borrar. **Discos**: info y ampliar (solo crecer).
- **GUI** oscura (tkinter) y **CLI** con salida `--json`. **Modo demo** (`--demo`) sin tocar nada.
- Español e inglés.

## Inicio rápido

```sh
python3 -m vmstudio --demo list        # prueba con VMs falsas, no toca nada
python3 -m vmstudio doctor             # estado del equipo, con comandos de arreglo
python3 -m vmstudio gui --demo         # la interfaz (necesita tkinter, p. ej. python3-tk)
python3 -m vmstudio --lang es doctor   # en español
```

Las VMs reales usan libvirt (`--uri` por defecto es `qemu:///session`: sin root en la configuración
por usuario). Los discos van en `~/.local/share/vm-studio/disks`.

## Modelo de seguridad

- **Nada se ejecuta como root.** `install.sh` se niega a ejecutarse como root.
- **`install-deps` es opcional y exige escribir `INSTALL`.** Por defecto solo muestra el comando.
  Solo con `--yes` **y** escribiendo `INSTALL` pide a `sudo`/`pkexec` instalar paquetes.
- **Sin red**: no se descarga nada (ni ISOs, ni imágenes, ni actualizaciones).
- **Sin telemetría.**
- **Solo tu ISO u ISOs oficiales.** No se incluye ninguna.
- Los comandos se ejecutan como listas de argumentos, nunca por un shell; las consolas escuchan solo
  en `127.0.0.1`.

## Guardia de límites

vCPUs: hilos del host − 1. RAM: la del host menos una reserva de max(25 %, 2048 MiB). Disco: 90 % del
espacio libre en `/` (mínimo 8 GiB). Si te pasas, la herramienta se niega e indica el máximo.

## Flujo de snapshots

```sh
python3 -m vmstudio snapshot create mivm instalacion-limpia
python3 -m vmstudio snapshot create mivm antes-de-actualizar
python3 -m vmstudio snapshot restore mivm antes-de-actualizar --yes
```

Primero el snapshot, después lo arriesgado. No se toman snapshots automáticos a tus espaldas.

## Comparación

Las otras herramientas son excelentes y más maduras: **virt-manager** (la más completa, expone
términos de libvirt/XML), **GNOME Boxes** (muy simple), **Cockpit Machines** (navegador),
**Quickemu/Quickgui** (envoltorio de QEMU que descarga imágenes) y **Proxmox VE** (sistema
hipervisor completo). Consulta la tabla en inglés y [docs/PRIOR_ART.md](docs/PRIOR_ART.md) para saber
cuándo elegirlas en lugar de esta.

<a id="limitaciones-honestas"></a>

## Limitaciones honestas

**No prometemos compatibilidad** con ninguna distribución, hardware ni versión de libvirt/QEMU.
Es software alfa.

**VERIFICADO en el sandbox de construcción:** la suite de pruebas unitarias, compilación, CLI y modo
demo, `doctor` en un equipo sin KVM, `install.sh` (sintaxis, rechazo como root con un `id` falso,
dry-run, instalación/desinstalación en un HOME temporal), y que los SVG son XML válido.

**NO VERIFICADO:** arranque real de una VM con KVM; libvirt real en una distro de escritorio; nombres
de paquetes por distro; rutas de OVMF; redes y bridges; redimensionado en vivo; Wayland y pantallas
reales (salvo la captura); instalación con `pip`/`pipx`; versiones de Python distintas de 3.13
(3.9 y 3.12 **no** se ejecutaron); los SVG no se han renderizado. Las pruebas de `qemu-img` y de la
GUI se **omitieron** por falta de binario y de tkinter.

Detalles y cifras exactas: [docs/VERIFICATION.md](docs/VERIFICATION.md).

## Contribuir, seguridad, hoja de ruta

Ver [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) y [CHANGELOG.md](CHANGELOG.md).
Hoja de ruta: verificar en hosts KVM reales y varias distribuciones, verificar el empaquetado con
pip/pipx, y publicar artefactos. No planeado: descargar imágenes, telemetría, cuentas.

---

© 2026 Anthony Atencio / Elementx Corporation. MIT License — see [LICENSE](LICENSE).
