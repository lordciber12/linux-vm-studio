"""Branding, docs and packaging checks (no network, no root, no real VMs)."""

import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SVG_NS = "{http://www.w3.org/2000/svg}"


def path(*parts):
    return os.path.join(ROOT, *parts)


def read(*parts):
    with open(path(*parts), encoding="utf-8") as f:
        return f.read()


def repo_text_files():
    skip_dirs = {".git", "__pycache__", ".venv", "build", "dist"}
    for dp, dns, fns in os.walk(ROOT):
        dns[:] = [d for d in dns if d not in skip_dirs and not d.endswith(".egg-info")]
        for fn in fns:
            p = os.path.join(dp, fn)
            try:
                with open(p, encoding="utf-8") as f:
                    yield p, f.read()
            except (UnicodeDecodeError, OSError):
                continue  # binary file such as the PNG screenshot


class TestSvgAssets(unittest.TestCase):
    FILES = {"logo.svg": (256, 256), "banner.svg": (1280, 320),
             "social-preview.svg": (1280, 640)}

    def test_every_svg_in_repo_parses(self):
        found = []
        for dp, dns, fns in os.walk(ROOT):
            dns[:] = [d for d in dns if d not in (".git", "__pycache__")]
            found += [os.path.join(dp, f) for f in fns if f.endswith(".svg")]
        self.assertGreaterEqual(len(found), 3)
        for p in found:
            root = ET.parse(p).getroot()
            self.assertEqual(root.tag, SVG_NS + "svg", p)

    def test_expected_assets_and_sizes(self):
        for name, (w, h) in self.FILES.items():
            root = ET.parse(path("assets", name)).getroot()
            self.assertEqual(root.get("viewBox"), "0 0 %d %d" % (w, h), name)
            self.assertEqual((root.get("width"), root.get("height")),
                             (str(w), str(h)), name)

    def test_no_scripts_or_external_references(self):
        for name in self.FILES:
            text = read("assets", name)
            self.assertNotIn("<script", text.lower())
            self.assertNotIn("<image", text.lower())
            self.assertNotIn("<foreignobject", text.lower())
            # the only URL allowed is the SVG namespace declaration
            urls = re.findall(r"https?://[^\s\"']+", text)
            self.assertEqual(set(urls), {"http://www.w3.org/2000/svg"}, name)

    def test_brand_gradient_colors(self):
        for name in self.FILES:
            text = read("assets", name).lower()
            self.assertIn("#22d3ee", text, name)
            self.assertIn("#8b5cf6", text, name)

    def test_banner_and_social_text(self):
        for name in ("banner.svg", "social-preview.svg"):
            root = ET.parse(path("assets", name)).getroot()
            texts = " ".join("".join(t.itertext()) for t in root.iter(SVG_NS + "text"))
            self.assertIn("Linux VM Studio", texts)
            self.assertRegex(texts, "ISO|KVM")          # English tagline
            self.assertRegex(texts, "M\u00e1quinas|Gestor")  # Spanish tagline

    def test_no_mockup_posing_as_screenshot(self):
        mock = path("docs", "images", "mockup.svg")
        if os.path.exists(mock):
            self.assertIn("illustrative mockup, not a real screenshot", read("docs", "images", "mockup.svg"))


class TestForbiddenStrings(unittest.TestCase):
    # Built from pieces so this file does not match itself.
    PATTERNS = [
        "pay" + "pal", "ko" + "-fi", "ko" + "fi\\.", "git" + "hub\\.com/spon" + "sors",
        "do" + "nat", "pat" + "reon", "buy ?me ?a ?cof" + "fee", "liber" + "apay",
        "open" + "collective", "TO BE " + "FILLED", "TODO_" + "CONFIRM",
        "spon" + "sor",
    ]

    def test_no_forbidden_strings_anywhere(self):
        rx = re.compile("|".join(self.PATTERNS), re.I)
        hits = []
        count = 0
        for p, text in repo_text_files():
            count += 1
            m = rx.search(text)
            if m:
                hits.append((os.path.relpath(p, ROOT), m.group(0)))
        self.assertGreater(count, 20)
        self.assertEqual(hits, [])

    def test_readme_has_no_support_section(self):
        heading = re.compile(r"^#+\s*(support|soporte|apoya|ap\u00f3yanos|help us|ay\u00fadanos)\b",
                             re.I | re.M)
        for name in ("README.md",):
            text = read(name)
            self.assertIsNone(heading.search(text), name)
            self.assertNotRegex(text, r"(?i)support section|secci\u00f3n de apoyo")

    def test_install_script_runs_no_network_or_privileged_commands(self):
        bad = {"curl", "wget", "sudo", "pkexec", "su", "doas", "ssh", "scp", "git",
               "pip", "pip3", "pipx", "apt", "apt-get", "dnf", "pacman", "zypper", "nc"}
        term = None  # skip here-document bodies (usage text)
        for ln in read("install.sh").splitlines():
            if term is not None:
                if ln.strip() == term:
                    term = None
                continue
            m = re.search(r"<<-?\s*['\"]?(\w+)['\"]?", ln)
            if m:
                term = m.group(1)
            tokens = re.split(r"[\s;|&()`{}]+", ln.strip())
            if not tokens or tokens[0].startswith("#") or tokens[0] in ("printf", "say", "die"):
                continue
            self.assertFalse(bad.intersection(tokens[:2]), ln)


class TestLicenseAndVersion(unittest.TestCase):
    def test_license_is_mit_with_holder(self):
        text = read("LICENSE")
        self.assertTrue(text.startswith("MIT License"))
        self.assertIn("Copyright (c) 2026 Anthony Atencio / Elementx Corporation", text)
        self.assertIn("Permission is hereby granted, free of charge", text)

    def test_copyright_line_in_readme(self):
        self.assertIn("\u00a9 2026 Anthony Atencio / Elementx Corporation", read("README.md"))

    def test_version_matches_pyproject(self):
        import vmstudio
        m = re.search(r'^version\s*=\s*"([^"]+)"', read("pyproject.toml"), re.M)
        self.assertEqual(m.group(1), vmstudio.__version__)
        self.assertIn("0.1.0", read("CHANGELOG.md"))


class TestDocsPresent(unittest.TestCase):
    DOCS = ["README.md", "CONTRIBUTING.md", "SECURITY.md", "CHANGELOG.md",
            "docs/PRIOR_ART.md", "docs/ARCHITECTURE.md", "docs/USAGE.md",
            "docs/TESTING.md", "docs/VERIFICATION.md",
            "ci/github-workflows/tests.yml.example", "packaging/vm-studio.desktop"]

    def test_files_exist_and_nonempty(self):
        for rel in self.DOCS:
            self.assertGreater(os.path.getsize(path(*rel.split("/"))), 200, rel)

    def test_relative_markdown_links_resolve(self):
        link = re.compile(r"\]\((?!https?:|#|mailto:)([^)#\s]+)")
        for rel in [d for d in self.DOCS if d.endswith(".md")]:
            base = os.path.dirname(path(*rel.split("/")))
            for target in link.findall(read(*rel.split("/"))):
                self.assertTrue(os.path.exists(os.path.normpath(os.path.join(base, target))),
                                "%s -> %s" % (rel, target))

    def test_readme_structure(self):
        text = read("README.md")
        for needle in ("assets/banner.svg", "Download / Descargar", "Honest limitations",
                       "Limitaciones honestas", "VERIFIED", "NOT VERIFIED", "<a id=\"english\">",
                       "<a id=\"espanol\">", "python3 -m vmstudio doctor",
                       "./install.sh --user", "git clone", "no release binaries",
                       "Quickemu", "Proxmox", "Cockpit", "GNOME Boxes", "virt-manager",
                       "INSTALL", "no telemetry"):
            self.assertIn(needle, text, needle)
        for badge in ("MIT", "Linux", "Python", "free", "telemetry"):
            self.assertRegex(text, r"(?i)img\.shields\.io[^\n]*%s|alt=\"[^\"]*%s" % (badge, badge))

    def test_readme_screenshot_wording(self):
        text = read("README.md")
        if os.path.exists(path("docs", "images", "main.png")):
            self.assertIn("real screenshot (demo mode, fake VMs)", text)
            self.assertIn("docs/images/main.png", text)
        else:
            self.assertNotIn("main.png", text)

    def test_pip_install_not_presented_as_working(self):
        # pip/venv were unavailable when this was written; see docs/VERIFICATION.md
        for rel in ("README.md", "docs/USAGE.md"):
            self.assertNotIn("pipx install", read(*rel.split("/")), rel)

    def test_workflow_example_is_inert_and_has_matrix(self):
        text = read("ci", "github-workflows", "tests.yml.example")
        self.assertIn('"3.9"', text)
        self.assertIn('"3.12"', text)
        self.assertIn(".github/workflows", text)
        self.assertFalse(os.path.exists(path(".github", "workflows", "tests.yml.example")))

    def test_desktop_entry(self):
        lines = read("packaging", "vm-studio.desktop").splitlines()
        self.assertEqual(lines[0], "[Desktop Entry]")
        keys = dict(ln.split("=", 1) for ln in lines if "=" in ln)
        self.assertEqual(keys["Type"], "Application")
        self.assertEqual(keys["Exec"], "vm-studio")
        self.assertEqual(keys["Icon"], "vm-studio")
        self.assertTrue(keys["Categories"].endswith(";"))


@unittest.skipUnless(shutil.which("sh"), "sh not available")
class TestInstallScript(unittest.TestCase):
    SCRIPT = path("install.sh")

    def run_sh(self, args, env_extra=None, fake_uid=None):
        env = dict(os.environ)
        tmp = self.tmp
        if fake_uid is not None:
            fake_bin = os.path.join(tmp, "fakebin")
            os.makedirs(fake_bin, exist_ok=True)
            fid = os.path.join(fake_bin, "id")
            with open(fid, "w") as f:
                f.write('#!/bin/sh\ncase "$1" in -u) echo %d;; -un) echo tester;; *) echo tester;; esac\n'
                        % fake_uid)
            os.chmod(fid, 0o755)
            env["PATH"] = fake_bin + os.pathsep + env.get("PATH", "")
        env["HOME"] = os.path.join(tmp, "home")
        env.pop("XDG_DATA_HOME", None)
        os.makedirs(env["HOME"], exist_ok=True)
        env.update(env_extra or {})
        return subprocess.run(["sh", self.SCRIPT] + args, env=env, cwd=tmp,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=60)

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")

    def test_syntax(self):
        r = subprocess.run(["sh", "-n", self.SCRIPT], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_executable_and_shebang(self):
        self.assertTrue(os.stat(self.SCRIPT).st_mode & stat.S_IXUSR)
        self.assertEqual(read("install.sh").splitlines()[0], "#!/bin/sh")

    def test_help_works_even_as_root(self):
        r = self.run_sh(["--help"], fake_uid=0)
        self.assertEqual(r.returncode, 0)
        self.assertIn("Usage:", r.stdout)
        self.assertIn("root", r.stdout)

    def test_unknown_option(self):
        r = self.run_sh(["--bogus"], fake_uid=1000)
        self.assertEqual(r.returncode, 2)

    def test_refuses_root_and_writes_nothing(self):
        for args in ([], ["--user"], ["--uninstall"]):
            r = self.run_sh(args, fake_uid=0)
            self.assertEqual(r.returncode, 1, args)
            self.assertIn("refusing to run as root", r.stderr)
        self.assertEqual(os.listdir(self.home), [])

    def test_dry_run_changes_nothing(self):
        r = self.run_sh(["--user", "--dry-run"], fake_uid=1000)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("would copy", r.stdout)
        self.assertEqual(os.listdir(self.home), [])

    def test_install_run_and_uninstall_keeps_disks(self):
        disks = os.path.join(self.home, ".local", "share", "vm-studio", "disks")
        os.makedirs(disks)
        keep = os.path.join(disks, "keep.qcow2")
        open(keep, "w").close()
        r = self.run_sh(["--user"], fake_uid=1000)
        self.assertEqual(r.returncode, 0, r.stderr)
        cli = os.path.join(self.home, ".local", "bin", "vm-studio-cli")
        gui = os.path.join(self.home, ".local", "bin", "vm-studio")
        for p in (cli, gui):
            self.assertTrue(os.access(p, os.X_OK), p)
        desktop = read_abs(os.path.join(self.home, ".local", "share", "applications",
                                        "vm-studio.desktop"))
        self.assertIn("Exec=" + gui, desktop)
        self.assertTrue(os.path.exists(os.path.join(
            self.home, ".local", "share", "icons", "hicolor", "scalable", "apps", "vm-studio.svg")))
        py = shutil.which("python3")
        if py:
            env = dict(os.environ, HOME=self.home)
            env.pop("PYTHONPATH", None)
            out = subprocess.run([cli, "--demo", "--json", "list"], env=env, cwd=self.tmp,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 universal_newlines=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("demo-", out.stdout)
        r = self.run_sh(["--uninstall"], fake_uid=1000)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(cli))
        self.assertFalse(os.path.exists(gui))
        self.assertTrue(os.path.exists(keep))

    def test_uninstall_leaves_foreign_files(self):
        bin_dir = os.path.join(self.home, ".local", "bin")
        os.makedirs(bin_dir)
        mine = os.path.join(bin_dir, "vm-studio-cli")
        with open(mine, "w") as f:
            f.write("#!/bin/sh\necho not ours\n")
        r = self.run_sh(["--uninstall"], fake_uid=1000)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(mine))


def read_abs(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


if __name__ == "__main__":
    unittest.main()
