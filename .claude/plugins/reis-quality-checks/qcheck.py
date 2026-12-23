#!/usr/bin/env python3
"""Repo-local `qcheck` launcher — runs the vendored toolkit with no pip install.

The toolkit code lives beside this file (`core/`, `tools/`, `reference/`) inside
the `reis-quality-checks` plugin, so we put this directory on sys.path and hand
over to `core.cli:main` — the same entry point the wheel's `qcheck` console
script uses.

CWD is deliberately left untouched: `core.loader.find_config_dir()` discovers the
project by walking up from the current directory looking for `quality-checks/`
(or `<dir>/reis-quality-toolkit/quality-checks/`). The client data deliberately
stays at `<repo>/reis-quality-toolkit/` for exactly that reason — only the code
moved into the plugin. Changing directory here would break discovery, so run it
from anywhere inside the repo.

THE WALK-UP HAS NO CEILING — SO THIS LAUNCHER GIVES IT ONE
----------------------------------------------------------
`find_config_dir()` climbs until it finds a `quality-checks/` or runs out of
parents, and "out of parents" is the filesystem root, not the repo. Since the
client workspace is now created on first use rather than shipped, a fresh clone
has nothing to stop that climb.

Observed, not theorised: on a clone with no `reis-quality-toolkit/`, a run
resolved to `C:\\Users\\<user>\\reis-quality-toolkit\\quality-checks\\<name>\\`
— an unrelated workspace left in the home directory months earlier — and wrote a
client's report into it. No warning; the run looked entirely successful, and the
report simply was not where anyone would look for it. On a shared machine that is
one client's data landing in another's folder.

So: before handing over, if the command needs a workspace and this repo has none,
say so and stop. Better a clear message naming the one command that fixes it than
a silent success somewhere off-repo. `--config-dir` and `QCHECK_CONFIG_DIR` are
honoured untouched — an explicit path is a deliberate choice, and the point here
is only to stop an ACCIDENTAL escape.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

# Commands that resolve a client workspace. `list`, `doctor`, `init` and the
# help paths must keep working on a clone that has no workspace yet — `init` in
# particular is one of the ways you CREATE one.
NEEDS_WORKSPACE = {"run", "report", "coverage", "diagnose"}


def _repo_root():
    """The directory holding the `qcheck` launcher, i.e. the repo root."""
    for cand in [HERE, *HERE.parents]:
        if (cand / "qcheck").is_file() or (cand / "qcheck.cmd").is_file():
            return cand
    return None


def _guard(argv):
    """Stop an accidental escape to an off-repo workspace. Returns None or exit code."""
    cmd = next((a for a in argv if not a.startswith("-")), None)
    if cmd not in NEEDS_WORKSPACE:
        return None
    if "--config-dir" in argv or os.environ.get("QCHECK_CONFIG_DIR"):
        return None                      # explicit target: the caller means it
    repo = _repo_root()
    if repo is None:
        return None                      # not a repo checkout; leave it alone
    if (repo / "reis-quality-toolkit" / "quality-checks").is_dir():
        return None                      # the workspace is here; walk-up stops in-repo

    sys.stderr.write(
        f"\n  This repo has no quality-checks workspace yet.\n"
        f"      expected: {repo / 'reis-quality-toolkit' / 'quality-checks'}\n\n"
        f"  Refusing to run, because the resolver would climb ABOVE the repo and\n"
        f"  could silently use — and write into — an unrelated workspace elsewhere\n"
        f"  on this machine.\n\n"
        f"  Create it with either:\n"
        f"      /to-sfd-template          the normal route; scaffolds it for the client\n"
        f"      ./qcheck init <CLIENT>    the interactive wizard\n\n"
        f"  Or point at one deliberately with --config-dir / QCHECK_CONFIG_DIR.\n\n")
    return 2


if __name__ == "__main__":
    rc = _guard(sys.argv[1:])
    if rc is not None:
        sys.exit(rc)
    from core.cli import main  # noqa: E402  (import after the guard: it is cheap, but
    sys.exit(main())           #             the guard must not depend on the engine)
