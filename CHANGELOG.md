# Changelog

Format loosely follows Keep a Changelog.

## 0.1.0 (alpha) - 2026

First public alpha. Not verified against a real KVM host; see `docs/VERIFICATION.md`.

### Added
- Limits guard (host-aware caps for vCPUs, RAM, disk) and profiles.
- Doctor with exact fix commands for Debian/Ubuntu, Fedora/RHEL, Arch and openSUSE families.
- `install-deps`: dry run by default; needs `--yes` and the typed word `INSTALL`.
- libvirt domain XML generation; libvirt and in-memory (`--demo`) backends.
- CLI: create (local ISO, optional SHA-256), import, start, stop, delete, snapshots, disk info/grow, edit.
- Dark tkinter GUI: VM list, detail panel, New VM wizard, Doctor screen, ES/EN switch.
- Spanish and English strings.
- Branding: logo, banner and social preview SVGs.
- Bilingual README and docs: prior art, architecture, usage, testing, verification.
- `install.sh` (user-level, refuses root, no sudo, no network), desktop entry, CI workflow example.
- Packaging/branding tests (SVG validity, forbidden strings, installer behaviour).

### Changed
- License holder is now Anthony Atencio / Elementx Corporation.
- Version bumped from 0.0.1 to 0.1.0.

### Known limitations
- No release binaries. pip/pipx install unverified. See README "Honest limitations".
