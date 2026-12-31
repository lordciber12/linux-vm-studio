# Security policy / Política de seguridad

## Scope

Linux VM Studio runs as your normal user, makes no network connections and sends no telemetry.
The one elevated action is `install-deps`, which, only after `--yes` **and** typing `INSTALL`,
runs one package-manager command through `sudo` or `pkexec`.

Areas where a bug would matter most: command construction (`runner.py`, `deps.py`), input
validation (`validate.py`), generated libvirt XML (`xmlgen.py`), handling of imported disk images
(`backend.py`), and `install.sh`.

## Reporting a vulnerability

Please do **not** put exploit details in a public issue. Use GitHub's private vulnerability
reporting for this repository (Security tab → "Report a vulnerability") if it is available to you.
If it is not, open a public issue that says only that you have a security report and ask for a
private way to send it. No email address is published here.

Include the version (`python3 -c "import vmstudio; print(vmstudio.__version__)"`), your distribution,
and steps to reproduce.

## Supported versions

Only the latest commit on the default branch. This is alpha software with no security guarantees;
it has not been audited.

## Español

No publiques detalles de la vulnerabilidad en un issue público. Usa el reporte privado de
vulnerabilidades de GitHub (pestaña Security) si está disponible; si no, abre un issue que solo
indique que tienes un reporte de seguridad y pide un canal privado. Es software alfa, sin auditoría.
