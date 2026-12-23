"""Tests for scripts/run/init-project.sh and scripts/internal/generate-project-yaml.py (hub issue #320).

Each test copies the template into a temporary folder and runs the setup script there, with a PATH whose
`python3`, `python` and `py` are either a real Python or a stub that behaves like the Windows Store one.
Run: python3 -m unittest discover -s scripts/tests
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STUB = "#!/bin/sh\necho 'Python was not found; run without arguments to install from the Microsoft Store' >&2\nexit 9009\n"
MANIFEST = {
    "project": {"name": "Banque Exemple", "code": "PRJ-2026-001", "short_code": "BEX",
                "target_go_live": "2027-06-30",
                "client": {"country": "TN", "industry": "banking", "jurisdiction": "BCT"}},
    "modules": {"KYC": {"enabled": True}, "AML": {"enabled": False}, "TFS": {"enabled": False}},
    "team": [{"name": "A. Manager", "role": "PM", "modules": ["all"]}],
    "environment": {},
    "seed_data": {"load_tier1": False, "load_tier2": False},
}


class Setup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "project"
        listed = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                                capture_output=True, text=True, check=True).stdout.split("\0")
        for rel in filter(None, listed):
            src = ROOT / rel
            if src.is_file() and not src.is_symlink():
                (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, self.repo / rel)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()

    def python_as(self, name, real=True):
        """Put `name` in the test PATH: a real Python, or the Store stub."""
        p = self.bin / name
        p.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n' if real else STUB)
        p.chmod(0o755)
        return p

    def run_setup(self, *args, manifest=MANIFEST, stdin="", env=None):
        if manifest is not None:
            (self.repo / "project-manifest.json").write_text(json.dumps(manifest))
        path = str(self.bin) + ":/usr/bin:/bin"
        e = {"PATH": path, "HOME": str(self.tmp), **(env or {})}
        return subprocess.run(["/bin/bash", str(self.repo / "scripts/run/init-project.sh"), *args],
                              cwd=self.repo, env=e, input=stdin, capture_output=True, text=True, timeout=120)

    def shadow_system_pythons(self):
        """Names not set by a test are stubs, so /usr/bin's own python3 is never the one found."""
        for name in ("python3", "python", "py"):
            if not (self.bin / name).exists():
                self.python_as(name, real=False)

    # ── which Python ─────────────────────────────────────────────────────────
    def test_only_python3_runs_to_the_end(self):
        p = self.python_as("python3")
        self.shadow_system_pythons()
        r = self.run_setup()
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn(f"Python: {p}", r.stdout)
        text = (self.repo / "PROJECT.yaml").read_text()
        self.assertIn("PRJ-2026-001", text)
        self.assertIn("TN", text)

    def test_a_store_stub_python3_falls_back_to_python(self):
        self.python_as("python3", real=False)
        p = self.python_as("python")
        self.shadow_system_pythons()
        r = self.run_setup()
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn(f"Python: {p}", r.stdout)

    def test_stubs_everywhere_fall_back_to_py(self):
        self.python_as("python3", real=False)
        self.python_as("python", real=False)
        p = self.python_as("py")
        r = self.run_setup()
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn(f"Python: {p}", r.stdout)

    def test_a_broken_py_variable_is_skipped(self):
        stub = self.python_as("broken", real=False)
        p = self.python_as("python3")
        self.shadow_system_pythons()
        r = self.run_setup(env={"PY": str(stub)})
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn(f"Python: {p}", r.stdout)

    def test_a_working_py_variable_wins(self):
        self.python_as("python3")
        chosen = self.python_as("mypython")
        r = self.run_setup(env={"PY": str(chosen)})
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn(f"Python: {chosen}", r.stdout)

    def test_no_python_at_all_stops_with_a_clear_message(self):
        self.shadow_system_pythons()
        r = self.run_setup()
        self.assertEqual(r.returncode, 1)
        self.assertIn("no working Python 3.8+ found (tried python3, python, py)", r.stderr)
        self.assertFalse((self.repo / "PROJECT.yaml").exists())

    def test_help_needs_no_python(self):
        self.shadow_system_pythons()
        r = self.run_setup("--help", manifest=None)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Usage: init-project.sh", r.stdout)

    # ── required values, manifest mode ───────────────────────────────────────
    def refused(self, change, message):
        m = json.loads(json.dumps(MANIFEST))
        change(m)
        self.python_as("python3")
        self.shadow_system_pythons()
        r = self.run_setup(manifest=m)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(message, r.stderr)
        self.assertFalse((self.repo / "PROJECT.yaml").exists())

    def test_manifest_with_an_empty_country_is_refused(self):
        self.refused(lambda m: m["project"]["client"].update(country=" "), "client country is empty")

    def test_manifest_without_a_code_is_refused(self):
        self.refused(lambda m: m["project"].pop("code"), "project code is empty")

    def test_manifest_without_a_module_is_refused(self):
        self.refused(lambda m: m["modules"]["KYC"].update(enabled=False), "no module is enabled")

    def test_manifest_with_a_wrong_go_live_is_refused(self):
        self.refused(lambda m: m["project"].update(target_go_live="30/06/2027"), "is not a date")

    def test_manifest_with_a_text_false_module_flag_is_refused(self):
        self.refused(lambda m: m["modules"]["KYC"].update(enabled="false"), "give true or false")

    def test_manifest_with_a_non_text_go_live_is_refused(self):
        self.refused(lambda m: m["project"].update(target_go_live=False), "is not a date")

    def test_a_python_with_pyyaml_is_preferred(self):
        no_yaml = self.bin / "python3"
        no_yaml.write_text(f'#!/bin/sh\nexec "{sys.executable}" -S "$@"\n')  # -S: no site-packages, so no PyYAML
        no_yaml.chmod(0o755)
        p = self.python_as("python")
        self.shadow_system_pythons()
        r = self.run_setup()
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn(f"Python: {p}", r.stdout)

    def test_ignored_files_are_not_copied_by_the_fixture(self):
        listed = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--others", "--ignored", "--exclude-standard"],
                                capture_output=True, text=True).stdout.split()
        for rel in listed:
            self.assertFalse((self.repo / rel).exists(), rel)

    def test_manifest_without_go_live_warns_and_goes_on(self):
        m = json.loads(json.dumps(MANIFEST))
        m["project"]["target_go_live"] = ""
        self.python_as("python3")
        self.shadow_system_pythons()
        r = self.run_setup(manifest=m)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn("no target go-live date yet", r.stderr)

    # ── required values, interactive mode ────────────────────────────────────
    def interactive(self, country_lines, go_live_lines=("2027-06-30",), modules=("y", "n", "n")):
        lines = ["Banque Exemple", "PRJ-2026-001", *country_lines, "", "BCT", *go_live_lines, *modules,
                 "A. Manager", "", "", "", "n"]
        self.python_as("python3")
        self.shadow_system_pythons()
        return self.run_setup(manifest=None, stdin="\n".join(lines) + "\n")

    def test_interactive_empty_country_is_asked_again(self):
        r = self.interactive(["", "  ", "TN"])
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertEqual(r.stderr.count("Required: an empty answer is not accepted."), 2)
        self.assertIn("country: TN", (self.repo / "PROJECT.yaml").read_text())

    def test_interactive_end_of_input_on_a_required_answer_stops(self):
        self.python_as("python3")
        self.shadow_system_pythons()
        r = self.run_setup(manifest=None, stdin="Banque Exemple\nPRJ-2026-001\n")
        self.assertEqual(r.returncode, 1)
        self.assertIn("is required", r.stderr)
        self.assertFalse((self.repo / "PROJECT.yaml").exists())

    def test_interactive_wrong_go_live_is_asked_again(self):
        r = self.interactive(["TN"], go_live_lines=("30/06/2027", "2027-06-30"))
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn("Not a date", r.stderr)
        self.assertIn("2027-06-30", (self.repo / "PROJECT.yaml").read_text())

    def test_interactive_no_to_seed_data_loads_nothing(self):
        r = self.interactive(["TN"])
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn("Skipped. Load later", r.stdout)
        self.assertNotIn("psycopg2", r.stdout)

    def test_interactive_no_module_without_a_terminal_stops(self):
        r = self.interactive(["TN"], modules=("n", "n", "n"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("no module selected", r.stderr)
        self.assertFalse((self.repo / "PROJECT.yaml").exists())


if __name__ == "__main__":
    unittest.main()
