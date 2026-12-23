"""core.doctor — `qcheck doctor` subcommand.

Detects common installation issues. Today: checks whether `qcheck` is on
PATH, and offers to add it (Windows: HKCU\\Environment registry write,
no admin needed; Unix: append to ~/.bashrc / ~/.zshrc / ~/.profile).

This used to live in the repo-root init.py, which only helped people who
cloned the repo. Now it ships inside the wheel so consumers who only have
the .whl can run `python -m core doctor` (or `qcheck doctor` once PATH
is fixed) to self-diagnose.
"""
from __future__ import annotations

import os
import shutil
import sys
import sysconfig
from pathlib import Path

IS_WIN = sys.platform == "win32"


# ── VENDORED DELTA (reis-delivery) ───────────────────────────────
# Upstream doctor assumes a pip install and, when it finds no `qcheck` script,
# tells the user to `pip install reis-quality-toolkit` and exits 1. In this repo
# the toolkit is vendored and run through ./qcheck (no install), so that advice
# is wrong. When we detect the vendored layout we report it and check the
# third-party deps instead — the only thing a consultant still has to install.
# Re-vendoring upstream? Re-apply this block. See reis-quality-toolkit/VENDORED.md
VENDOR_DEPS = [
    ("openpyxl", "openpyxl"),
    ("yaml", "pyyaml"),
    ("dotenv", "python-dotenv"),
    ("psycopg2", "psycopg2-binary"),
    ("pdfplumber", "pdfplumber"),
    ("anthropic", "anthropic"),
]


def _vendored_root() -> Path | None:
    """Return the vendored toolkit root (dir holding qcheck.py), else None."""
    root = Path(__file__).resolve().parent.parent
    return root if (root / "qcheck.py").is_file() else None


def _repo_root(root: Path) -> Path | None:
    """Walk up from the vendored code to the repo root (the dir holding the
    `qcheck` launcher). The code lives in `.claude/plugins/reis-quality-checks/`,
    so the launcher is several levels up — not simply `root.parent`."""
    for cand in [root, *root.parents]:
        if (cand / "qcheck").is_file() or (cand / "qcheck.cmd").is_file():
            return cand
    return None


def _run_vendored(root: Path) -> int:
    import importlib.util

    repo = _repo_root(root)
    print(f"  ✓ vendored in-repo — no pip install of the toolkit needed")
    print(f"    code:     {root}")
    if repo is not None:
        print(f"    launcher: {repo / 'qcheck'}  (or qcheck.cmd on Windows)")
    else:
        print(f"    launcher: run {root / 'qcheck.py'} with your python")
    print(f"    python:   {sys.version.split()[0]}  ({sys.executable})")
    print()

    missing = [pkg for mod, pkg in VENDOR_DEPS
               if importlib.util.find_spec(mod) is None]
    if not missing:
        print("  ✓ all third-party dependencies importable")
        print()
        return 0

    print("  ✗ missing third-party dependencies:")
    for pkg in missing:
        print(f"      - {pkg}")
    print()
    print("    Install them (the toolkit itself is NOT pip-installed):")
    print(f"       {sys.executable} -m pip install -r "
          f"{root / 'requirements.txt'}")
    print()
    return 1


def run() -> int:
    """Entry point for `qcheck doctor`. Returns process exit code."""
    print()
    print("  REIS Quality Toolkit — doctor")
    print("  " + "─" * 30)
    print()

    _root = _vendored_root()
    if _root is not None:
        return _run_vendored(_root)

    qcheck_path, on_path = _find_qcheck_script()

    if qcheck_path and on_path:
        print(f"  ✓ `qcheck` is on PATH at {qcheck_path}")
        print()
        return 0

    if not qcheck_path:
        print("  ✗ Could not locate `qcheck` script anywhere.")
        print("    The toolkit may not be installed. Try:")
        print(f"       {sys.executable} -m pip install reis-quality-toolkit")
        print()
        return 1

    _try_fix_path(qcheck_path)
    return 0


# ── PATH detection ─────────────────────────────────────────────────────────

def _find_qcheck_script() -> tuple[str | None, bool]:
    """Find where `qcheck` (or `qcheck.exe`) was installed.

    Returns (path_or_None, on_PATH). When `on_PATH` is True the shell can call
    `qcheck` directly. When False, `qcheck` was installed but the directory is
    not on PATH — the user must either fix PATH or fall back to
    `python -m core`.
    """
    on_path = shutil.which("qcheck")
    if on_path:
        return on_path, True

    exe_name = "qcheck.exe" if IS_WIN else "qcheck"
    candidates: list[Path] = []

    user_scheme = "nt_user" if IS_WIN else "posix_user"
    try:
        candidates.append(Path(sysconfig.get_path("scripts", scheme=user_scheme)))
    except KeyError:
        pass

    try:
        candidates.append(Path(sysconfig.get_path("scripts")))
    except KeyError:
        pass

    if IS_WIN:
        appdata = os.environ.get("APPDATA")
        if appdata:
            python_dirs = sorted(Path(appdata, "Python").glob("Python*"))
            for d in python_dirs:
                candidates.append(d / "Scripts")

    seen: set[str] = set()
    for d in candidates:
        key = str(d)
        if key in seen:
            continue
        seen.add(key)
        candidate = d / exe_name
        if candidate.exists():
            return str(candidate), False

    return None, False


# ── prompt helper ──────────────────────────────────────────────────────────

def _ask_yn(prompt: str, default: bool = True) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    try:
        v = input(f"  {prompt} {suffix}: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    if not v:
        return default
    return v in ("y", "yes", "o", "oui")


# ── PATH writers ───────────────────────────────────────────────────────────

def _add_to_path_windows(scripts_dir: Path) -> tuple[bool, str]:
    """Permanently add `scripts_dir` to the *User* PATH on Windows via the
    registry (HKEY_CURRENT_USER\\Environment). No admin needed.
    """
    try:
        import winreg
    except ImportError:
        return False, "winreg unavailable (not Windows?)"

    scripts_str = str(scripts_dir)
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            "Environment",
            0,
            winreg.KEY_READ | winreg.KEY_WRITE,
        ) as key:
            try:
                current, regtype = winreg.QueryValueEx(key, "Path")
            except FileNotFoundError:
                current, regtype = "", winreg.REG_EXPAND_SZ

            existing_lower = {p.strip().lower() for p in current.split(";") if p.strip()}
            if scripts_str.lower() in existing_lower:
                return True, "already in User PATH"

            new_path = scripts_str + (";" + current if current else "")
            winreg.SetValueEx(key, "Path", 0, regtype or winreg.REG_EXPAND_SZ, new_path)

        os.environ["PATH"] = scripts_str + os.pathsep + os.environ.get("PATH", "")

        try:
            import ctypes
            ctypes.windll.user32.SendMessageTimeoutW(
                0xFFFF, 0x001A, 0, "Environment", 0, 1000, ctypes.byref(ctypes.c_long())
            )
        except Exception:
            pass
        return True, "added to User PATH"
    except PermissionError as e:
        return False, f"permission denied: {e}"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def _add_to_path_unix(scripts_dir: Path) -> tuple[bool, str]:
    """Append `export PATH=...` to the user's shell rc files."""
    home = Path.home()
    rc_files = [home / ".bashrc", home / ".zshrc", home / ".profile"]
    scripts_str = str(scripts_dir)
    line = f'export PATH="{scripts_str}:$PATH"  # added by reis-quality-toolkit qcheck doctor'

    modified = []
    skipped = []
    for rc in rc_files:
        if not rc.exists():
            continue
        try:
            content = rc.read_text(encoding="utf-8")
        except Exception:
            continue
        if scripts_str in content:
            skipped.append(rc.name)
            continue
        try:
            with rc.open("a", encoding="utf-8") as f:
                f.write(f"\n{line}\n")
            modified.append(rc.name)
        except Exception as e:
            return False, f"failed to update {rc.name}: {e}"

    os.environ["PATH"] = scripts_str + os.pathsep + os.environ.get("PATH", "")

    if modified:
        return True, f"appended to {', '.join(modified)}"
    if skipped:
        return True, f"already in {', '.join(skipped)}"
    return False, "no shell rc file found (~/.bashrc, ~/.zshrc, ~/.profile)"


def _try_fix_path(qcheck_path: str) -> None:
    """Offer to permanently add Scripts/ to PATH so `qcheck` works in new
    terminals. Falls back to printing manual instructions if the user declines
    or the auto-fix fails.
    """
    scripts_dir = Path(qcheck_path).parent

    print("  ⚠  `qcheck` was installed but its directory is NOT on your PATH:")
    print(f"     {qcheck_path}")
    print()
    print("  I can permanently add it to your User PATH (no admin needed) so")
    print("  plain `qcheck` works from any new terminal. Otherwise you'll have")
    print("  to invoke it as `python -m core` instead.")
    print()

    if not _ask_yn("Add Scripts/ to your User PATH now?", default=True):
        _print_path_help_manual(qcheck_path)
        return

    if IS_WIN:
        ok, msg = _add_to_path_windows(scripts_dir)
    else:
        ok, msg = _add_to_path_unix(scripts_dir)

    if ok:
        print(f"  ✓ {msg}")
        print()
        print("  ✓ Close and reopen your terminal — then `qcheck list` will work.")
        print("    (The current terminal won't see the new PATH ; only fresh ones will.)")
        print("    VS Code users: fully quit (File → Exit) and reopen — its terminal")
        print("    inherits PATH cached at launch.")
        print()
    else:
        print(f"  ✗ Could not modify PATH automatically: {msg}")
        _print_path_help_manual(qcheck_path)


def _print_path_help_manual(qcheck_path: str) -> None:
    """Manual instructions, used as fallback when auto-fix is declined or fails."""
    scripts_dir = Path(qcheck_path).parent
    print()
    print("  Two options to use the toolkit anyway:")
    print()
    print("  Option A — invoke via Python (works immediately, no PATH change):")
    print("     python -m core list")
    print("     python -m core run --tool <tool-id> ...")
    print("     python -m core report")
    print()
    print("  Option B — manually add Scripts/ to PATH:")
    if IS_WIN:
        print("     PowerShell, current user (then close & reopen the terminal):")
        print(f'        [Environment]::SetEnvironmentVariable("Path",')
        print(f'          "{scripts_dir};" + [Environment]::GetEnvironmentVariable("Path", "User"),')
        print(f'          "User")')
    else:
        print("     Add this line to ~/.bashrc (or ~/.zshrc), then `source` it:")
        print(f'        export PATH="{scripts_dir}:$PATH"')
    print()
