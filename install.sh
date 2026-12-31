#!/bin/sh
# Linux VM Studio - user-level installer.
#
# Copies the vmstudio package from this checkout into your home directory and
# creates two small launcher scripts, a menu entry and an icon. It never uses
# sudo, never runs as root, and makes no network connections.
set -eu

APP=vm-studio
MARKER="# managed-by: linux-vm-studio install.sh"

usage() {
    cat <<'USAGE'
Usage: ./install.sh [--user] [--dry-run] [--uninstall] [--help]

  --user       install for the current user (this is the only mode; default)
  --dry-run    print what would be done and change nothing
  --uninstall  remove the files this script installed
  -h, --help   show this help

Installs into (XDG_DATA_HOME defaults to ~/.local/share):
  $XDG_DATA_HOME/vm-studio-app/lib/vmstudio    the Python package
  ~/.local/bin/vm-studio-cli, ~/.local/bin/vm-studio   launchers
  $XDG_DATA_HOME/applications/vm-studio.desktop        menu entry
  $XDG_DATA_HOME/icons/hicolor/scalable/apps/vm-studio.svg

Refuses to run as root. Uses no sudo and no network. Needs python3 >= 3.9.
The GUI additionally needs tkinter (a distro package such as python3-tk).
Run "python3 -m vmstudio doctor" to see what the host still needs.

Uso: ./install.sh [--user] [--dry-run] [--uninstall] [--help]
Instala solo en tu carpeta personal; se niega a ejecutarse como root, no usa
sudo y no usa la red. Con --dry-run solo muestra lo que haria.
USAGE
}

die() {
    printf 'install.sh: %s\n' "$*" >&2
    exit 1
}

mode=install
dry=0
for arg in "$@"; do
    case $arg in
        --user) ;;
        --dry-run) dry=1 ;;
        --uninstall) mode=uninstall ;;
        -h|--help) usage; exit 0 ;;
        *) printf 'install.sh: unknown option: %s\n' "$arg" >&2
           usage >&2
           exit 2 ;;
    esac
done

if [ "$(id -u)" -eq 0 ]; then
    die "refusing to run as root. Run it as your normal user (no sudo). / Ejecutalo como usuario normal, sin sudo."
fi

[ -n "${HOME:-}" ] || die "HOME is not set"
case $HOME in /*) ;; *) die "HOME must be an absolute path" ;; esac

data_home=${XDG_DATA_HOME:-$HOME/.local/share}
case $data_home in /*) ;; *) die "XDG_DATA_HOME must be an absolute path" ;; esac
bin_dir=$HOME/.local/bin
# NOTE: ~/.local/share/vm-studio/disks holds your VM disks, so program files
# go in a different directory that uninstall may delete freely.
app_dir=$data_home/vm-studio-app
lib_dir=$app_dir/lib
desktop_dir=$data_home/applications
icon_dir=$data_home/icons/hicolor/scalable/apps

# Paths are written into generated scripts; refuse characters that would need
# escaping rather than trying to escape them.
for p in "$bin_dir" "$lib_dir" "$desktop_dir" "$icon_dir"; do
    case $p in
        *[!A-Za-z0-9_./@+,:=-]*) die "unsupported character in path: $p" ;;
    esac
done

say() { printf '%s\n' "$*"; }

# Remove a launcher/desktop file only if this script wrote it.
remove_managed() {
    f=$1
    if [ ! -e "$f" ] && [ ! -L "$f" ]; then
        return 0
    fi
    if [ -f "$f" ] && grep -q "managed-by: linux-vm-studio" "$f" 2>/dev/null; then
        if [ "$dry" -eq 1 ]; then say "would remove $f"; else rm -f "$f"; say "removed $f"; fi
    else
        say "leaving $f (not installed by this script)"
    fi
}

if [ "$mode" = uninstall ]; then
    remove_managed "$bin_dir/vm-studio-cli"
    remove_managed "$bin_dir/vm-studio"
    remove_managed "$desktop_dir/vm-studio.desktop"
    if [ -f "$icon_dir/vm-studio.svg" ] && [ -f "$app_dir/.installed-by-install-sh" ]; then
        if [ "$dry" -eq 1 ]; then say "would remove $icon_dir/vm-studio.svg"
        else rm -f "$icon_dir/vm-studio.svg"; say "removed $icon_dir/vm-studio.svg"; fi
    fi
    if [ -f "$app_dir/.installed-by-install-sh" ]; then
        if [ "$dry" -eq 1 ]; then say "would remove $app_dir"
        else rm -rf "$app_dir"; say "removed $app_dir"; fi
    fi
    say "Your VMs and disks (libvirt, ~/.local/share/vm-studio/disks) are not touched."
    exit 0
fi

src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
[ -f "$src/vmstudio/__init__.py" ] || die "run this script from a checkout of linux-vm-studio (vmstudio/ not found)"
[ -f "$src/packaging/vm-studio.desktop" ] || die "packaging/vm-studio.desktop not found"
[ -f "$src/assets/logo.svg" ] || die "assets/logo.svg not found"

command -v python3 >/dev/null 2>&1 || die "python3 not found"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' \
    || die "python3 >= 3.9 is required"

say "Installing Linux VM Studio for user $(id -un)"
if [ "$dry" -eq 1 ]; then
    say "would copy $src/vmstudio -> $lib_dir/vmstudio"
    say "would write launchers $bin_dir/vm-studio-cli and $bin_dir/vm-studio"
    say "would write $desktop_dir/vm-studio.desktop"
    say "would copy $src/assets/logo.svg -> $icon_dir/vm-studio.svg"
    say "(dry run: nothing was changed)"
    exit 0
fi

mkdir -p "$lib_dir" "$bin_dir" "$desktop_dir" "$icon_dir"
rm -rf "$lib_dir/vmstudio"
cp -R "$src/vmstudio" "$lib_dir/vmstudio"
find "$lib_dir/vmstudio" -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
: > "$app_dir/.installed-by-install-sh"

write_launcher() {
    # $1 = file, $2 = python module
    {
        printf '#!/bin/sh\n%s\n' "$MARKER"
        printf 'PYTHONPATH="%s${PYTHONPATH:+:$PYTHONPATH}" exec python3 -m %s "$@"\n' "$lib_dir" "$2"
    } > "$1"
    chmod 755 "$1"
}
write_launcher "$bin_dir/vm-studio-cli" vmstudio
write_launcher "$bin_dir/vm-studio" vmstudio.gui

{
    sed "s|^Exec=.*|Exec=$bin_dir/vm-studio|" "$src/packaging/vm-studio.desktop"
    printf '%s\n' "$MARKER"
} > "$desktop_dir/vm-studio.desktop"
chmod 644 "$desktop_dir/vm-studio.desktop"
cp "$src/assets/logo.svg" "$icon_dir/vm-studio.svg"

say "Installed:"
say "  $bin_dir/vm-studio-cli   (command line)"
say "  $bin_dir/vm-studio       (GUI, needs tkinter)"
say "  $desktop_dir/vm-studio.desktop"
case ":$PATH:" in
    *":$bin_dir:"*) ;;
    *) say "Note: $bin_dir is not in your PATH; add it or call the launchers by full path." ;;
esac
say "Next: run 'vm-studio-cli doctor' to see what this host still needs."
say "Remove everything with: ./install.sh --uninstall"
