# Usage / Uso

## English

Run from a checkout with `python3 -m vmstudio ...`, or after `./install.sh --user` as
`vm-studio-cli ...` (GUI: `vm-studio`). Global flags (`--demo`, `--uri`, `--json`, `--lang en|es`)
work before or after the subcommand.

```sh
vm-studio-cli doctor                      # read-only host check with fix commands
vm-studio-cli install-deps                # DRY RUN: prints the install command only
vm-studio-cli install-deps --yes          # asks you to type INSTALL, then runs it via sudo
vm-studio-cli install-deps --yes --elevate pkexec
vm-studio-cli limits --vcpus 2 --ram-mib 4096 --disk-gib 32
vm-studio-cli xml --name t --vcpus 2 --ram-mib 2048 --disk /tmp/t.qcow2 --uefi   # print XML only
vm-studio-cli create NAME --iso FILE.iso --vcpus 2 --ram-mib 4096 --disk-gib 32 [--uefi] [--sha256 HEX]
vm-studio-cli import NAME --image FILE.qcow2 --vcpus 2 --ram-mib 4096 [--uefi]
vm-studio-cli list | start NAME | stop NAME [--force --yes]
vm-studio-cli delete NAME [--remove-disk] --yes
vm-studio-cli snapshot create|restore|delete NAME SNAP     # restore needs --yes
vm-studio-cli snapshot list NAME
vm-studio-cli disk info NAME | disk grow NAME --size-gib 64   # grow only
vm-studio-cli edit NAME [--vcpus N] [--ram-mib N] [--disk-gib N]  # shut-off VMs
vm-studio-cli gui [--demo]
```

- `--demo` uses an in-memory backend with two fake VMs and touches nothing.
- `--uri` defaults to `qemu:///session` (per-user libvirt, no root).
- ISOs and images must be local files. Nothing is downloaded.
- Exit codes: `doctor` returns 0 when the host is ready and 1 otherwise.
- The GUI needs `tkinter` (for example the distro package `python3-tk`). Without it the command
  prints a message and exits with status 2; the CLI keeps working.
- Installed by `install.sh`? Remove with `./install.sh --uninstall` (VMs and disks are kept).

Not verified: real-VM behaviour on any distribution. See [VERIFICATION.md](VERIFICATION.md).

## Español

Ejecuta desde el repositorio con `python3 -m vmstudio ...` o, tras `./install.sh --user`, como
`vm-studio-cli ...` (GUI: `vm-studio`). Las opciones globales (`--demo`, `--uri`, `--json`,
`--lang en|es`) valen antes o después del subcomando.

```sh
vm-studio-cli --lang es doctor            # revisión de solo lectura, con comandos de arreglo
vm-studio-cli install-deps                # SIMULACRO: solo muestra el comando
vm-studio-cli install-deps --yes          # te pide escribir INSTALL y luego usa sudo
vm-studio-cli limits --vcpus 2 --ram-mib 4096 --disk-gib 32
vm-studio-cli create MIVM --iso ARCHIVO.iso --vcpus 2 --ram-mib 4096 --disk-gib 32
vm-studio-cli snapshot create MIVM antes-de-actualizar
vm-studio-cli snapshot restore MIVM antes-de-actualizar --yes
vm-studio-cli stop MIVM --force --yes
vm-studio-cli --demo list
```

- `--demo`: VMs falsas en memoria, no toca nada. `--uri` por defecto: `qemu:///session`.
- Las ISOs e imágenes deben ser archivos locales. No se descarga nada.
- La GUI necesita `tkinter` (por ejemplo el paquete `python3-tk`).
- Para desinstalar: `./install.sh --uninstall` (tus VMs y discos se conservan).
