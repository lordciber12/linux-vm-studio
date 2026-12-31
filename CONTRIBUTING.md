# Contributing / Contribuir

Thanks for helping. The project is alpha software; honest bug reports are as valuable as code.

## Ground rules

- Standard library only. **No network access and no telemetry**, ever (a test enforces the former
  for `vmstudio/`).
- Nothing may run as root, or through a shell. Commands are argument lists via `vmstudio.runner`.
- Anything destructive needs an explicit confirmation.
- Do not bundle or download ISOs/images.
- Every user-facing string needs both Spanish and English in `vmstudio/i18n.py`.
- Be honest in docs: say what was verified and what was not. Do not claim compatibility you have
  not tested.
- Do not add external links you have not verified.

## Workflow

```sh
git clone https://github.com/lordciber12/linux-vm-studio
cd linux-vm-studio
python3 -m compileall -q vmstudio tests
python3 -m unittest discover -s tests -t . -v
sh -n install.sh
```

Add tests with your change. Keep the GUI logic in `viewmodel.py` where it can be unit-tested
without tkinter. If you ran the tool on a real KVM host or another Python version, say so in your
pull request with the exact commands and results, so `docs/VERIFICATION.md` can be updated.

The `.github/` directory is maintained separately; a CI example lives in
`ci/github-workflows/tests.yml.example`.

By contributing you agree that your contribution is licensed under the MIT License.
