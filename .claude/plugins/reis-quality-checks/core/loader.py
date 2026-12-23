"""core.loader — discovers the consumer's quality-checks/ folder and reads
project.yaml + expected-values.yaml into a frozen ProjectContext.

The toolkit is shipped as a wheel: consumers `pip install` it and create a
`quality-checks/` folder at their project root. They never see toolkit source.

Path resolution:
  - `package_root()` — the installed package root (parent of core/). Used to
    locate shipped reference data and tool runner_hooks.
  - `find_config_dir()` — locates the consumer's project config dir. The
    `quality-checks/` folder is an *umbrella* that can hold multiple
    sub-projects (one per client/delivery); the `--project` CLI flag or an
    explicit `--config-dir` selects which one. The legacy flat layout
    (`quality-checks/project.yaml` at the umbrella root) is still
    recognised for backward compatibility.

Secrets (DB password, ANTHROPIC_API_KEY) live in each project's
`<config-dir>/.env`, auto-loaded via python-dotenv. Never in yaml.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml


CONFIG_DIR_NAME = "quality-checks"
INPUTS_DIR_NAME = "inputs"   # default sibling of `quality-checks/` for per-project inputs
# `qcheck init` wraps `inputs/` + `quality-checks/` under this folder so the
# consultant's project root only gains one top-level toolkit folder. The
# walk-up resolver below probes both `<cur>/quality-checks/` (legacy / flat)
# and `<cur>/<wrapper>/quality-checks/` (current scaffold).
TOOLKIT_WRAPPER_NAME = "reis-quality-toolkit"


def read_project_inputs(config_dir: Path) -> dict[str, Optional[Path]]:
    """Read `project.yaml:inputs` standalone and resolve to absolute paths.

    Returns a dict with the three well-known keys (`kyc_sfd`, `aml_sfd`,
    `csv_dir`) — values are absolute Paths if declared & resolvable, else None.

    Callable before `load_project()` so the CLI prompt chain and the
    engine's extractor pass can both consult it cheaply.
    """
    out: dict[str, Optional[Path]] = {"kyc_sfd": None, "aml_sfd": None, "csv_dir": None}
    pyaml = Path(config_dir) / "project.yaml"
    if not pyaml.is_file():
        return out
    try:
        raw = yaml.safe_load(pyaml.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return out
    inputs = raw.get("inputs") or {}
    if not isinstance(inputs, dict):
        return out
    base = resolve_inputs_dir(Path(config_dir))
    for key in out:
        val = inputs.get(key) or inputs.get(key.replace("_", "-"))
        if not val:
            continue
        p = Path(str(val)).expanduser()
        if not p.is_absolute():
            p = (base / p).resolve()
        out[key] = p
    return out


def resolve_inputs_dir(config_dir: Path) -> Path:
    """Resolve where the project-level `inputs/<client>/` folder lives.

    Default: sibling of the umbrella `quality-checks/` (so for a leaf at
    `<root>/quality-checks/<client>/`, this returns `<root>/inputs/<client>/`).
    Override with `INPUTS_DIR` env var (absolute path → used verbatim;
    relative → resolved against the umbrella's parent).

    The path is returned even if the directory doesn't exist yet; callers
    decide whether to create it on demand.
    """
    # The leaf config dir is `<umbrella>/<client>` (new layout) or
    # `<umbrella>` directly (legacy flat layout — back-compat).
    flat = (config_dir / "project.yaml").exists() and config_dir.name == CONFIG_DIR_NAME
    if flat:
        umbrella = config_dir
        client = None
    else:
        umbrella = config_dir.parent
        client = config_dir.name

    env_val = os.environ.get("INPUTS_DIR", "").strip()
    if env_val:
        base = Path(env_val).expanduser()
        if not base.is_absolute():
            base = (umbrella.parent / base).resolve()
    else:
        base = (umbrella.parent / INPUTS_DIR_NAME).resolve()

    return base / client if client else base




def package_root() -> Path:
    """Resolve the installed package root (parent of core/).

    Works whether the toolkit is installed as a wheel (site-packages/) or in
    editable mode (`pip install -e .`). Used to locate shipped reference data
    (`reference/process-model.json`) and tool packages (`tools/<id>/runner_hook.py`).
    """
    return Path(__file__).resolve().parent.parent


def _list_subprojects(umbrella: Path) -> list[str]:
    """Names of sub-projects under `umbrella/` (sorted). A sub-project is
    any directory directly under the umbrella that contains a `project.yaml`."""
    if not umbrella.is_dir():
        return []
    return sorted(
        p.name for p in umbrella.iterdir()
        if p.is_dir() and (p / "project.yaml").exists()
    )


def _resolve_within_umbrella(umbrella: Path, project: Optional[str]) -> Path:
    """Given a known umbrella `quality-checks/` dir, pick the right leaf
    config dir based on the optional `project` selector and what exists
    on disk. See find_config_dir() docstring for the full resolution table."""
    flat_yaml = umbrella / "project.yaml"

    if project is not None:
        leaf = umbrella / project
        if (leaf / "project.yaml").exists():
            return leaf
        available = _list_subprojects(umbrella)
        bullets = "\n".join(f"    - {n}" for n in available) if available else "    (none)"
        raise FileNotFoundError(
            f"--project {project}: no project.yaml at {leaf / 'project.yaml'}.\n"
            f"  Available projects under {umbrella}:\n{bullets}"
        )

    # No --project given.
    if flat_yaml.exists():
        # Legacy flat layout — keep working.
        return umbrella

    subs = _list_subprojects(umbrella)
    if len(subs) == 1:
        return umbrella / subs[0]
    if not subs:
        raise FileNotFoundError(
            f"No project found under {umbrella}. "
            f"Run `qcheck init <name>` to create one."
        )
    bullets = "\n".join(f"    - {n}" for n in subs)
    raise FileNotFoundError(
        f"Multiple projects exist under {umbrella}; pass --project <name>.\n"
        f"  Available:\n{bullets}"
    )


def find_config_dir(
    explicit: Optional[Path] = None,
    start: Optional[Path] = None,
    project: Optional[str] = None,
) -> Path:
    """Locate the consumer's project config dir (the leaf containing project.yaml).

    Layout (current):
        <root>/quality-checks/<project>/project.yaml
    Legacy flat layout (still supported for back-compat):
        <root>/quality-checks/project.yaml

    Resolution order:
      1. `explicit` — typically from `--config-dir`. May point at the leaf
         (a dir containing project.yaml), the umbrella (a `quality-checks/`
         dir), or a dir containing a `quality-checks/` umbrella.
         If it resolves to an umbrella and `project` is given, descend into
         the named sub-project. If it resolves to a leaf and `project` is
         given, raise — the two are mutually exclusive at that point.
      2. `QCHECK_CONFIG_DIR` env var — same logic as `explicit`.
      3. Walk up from `start` (default CWD) looking for `quality-checks/`,
         then apply the project-vs-flat resolution.

    Raises FileNotFoundError with an actionable message if nothing is found.
    """
    if explicit is not None:
        explicit = Path(explicit).expanduser().resolve()
        # Case A: explicit IS a leaf config dir.
        if (explicit / "project.yaml").exists():
            if project is not None:
                raise FileNotFoundError(
                    f"--config-dir {explicit} already points at a project config dir; "
                    f"--project {project} is redundant or conflicting. Drop one."
                )
            return explicit
        # Case B: explicit IS an umbrella `quality-checks/`.
        if explicit.name == CONFIG_DIR_NAME and explicit.is_dir():
            return _resolve_within_umbrella(explicit, project)
        # Case C: explicit CONTAINS a `quality-checks/` umbrella, either
        # directly or one level deep under the `reis-quality-toolkit/` wrapper
        # produced by `qcheck init`.
        for umbrella in (explicit / CONFIG_DIR_NAME,
                         explicit / TOOLKIT_WRAPPER_NAME / CONFIG_DIR_NAME):
            if umbrella.is_dir():
                return _resolve_within_umbrella(umbrella, project)
        raise FileNotFoundError(
            f"--config-dir {explicit}: no project.yaml found "
            f"(neither at {explicit / 'project.yaml'} "
            f"nor under {explicit / CONFIG_DIR_NAME} "
            f"nor under {explicit / TOOLKIT_WRAPPER_NAME / CONFIG_DIR_NAME})."
        )

    env_override = os.environ.get("QCHECK_CONFIG_DIR")
    if env_override:
        return find_config_dir(explicit=Path(env_override), project=project)

    start = (start or Path.cwd()).resolve()
    cur = start
    while True:
        # Probe both layouts at this level: the flat/legacy
        # `<cur>/quality-checks/` and the wrapped `<cur>/reis-quality-toolkit/
        # quality-checks/` that `qcheck init` creates. The wrapped form is
        # checked second so legacy layouts still resolve as before.
        for umbrella in (cur / CONFIG_DIR_NAME,
                         cur / TOOLKIT_WRAPPER_NAME / CONFIG_DIR_NAME):
            if umbrella.is_dir():
                return _resolve_within_umbrella(umbrella, project)
        if cur.parent == cur:
            break
        cur = cur.parent

    raise FileNotFoundError(
        f"No '{CONFIG_DIR_NAME}/' folder found above {start} "
        f"(checked both `<dir>/{CONFIG_DIR_NAME}/` and "
        f"`<dir>/{TOOLKIT_WRAPPER_NAME}/{CONFIG_DIR_NAME}/`).\n"
        f"Run `qcheck init <name>` from your project root to create one."
    )


@dataclass(frozen=True)
class DBConfig:
    host: str
    port: int
    name: str
    user: str
    password: str = ""
    schema: str = ""

    @classmethod
    def from_dict(cls, raw: Optional[dict]) -> Optional["DBConfig"]:
        if not raw:
            return None
        return cls(
            host=raw["host"],
            port=int(raw.get("port", 5432)),
            name=raw["name"],
            user=raw["user"],
            password=os.environ.get("DATABASE_PASSWORD", raw.get("password", "")),
            schema=str(raw.get("schema", "") or ""),
        )

    def url(self) -> str:
        base = f"postgresql://{self.user}:{self.password}@{self.host}:{self.port}/{self.name}"
        if self.schema:
            from urllib.parse import quote_plus
            return f"{base}?options={quote_plus(f'-csearch_path={self.schema}')}"
        return base


@dataclass(frozen=True)
class ProjectContext:
    project: str
    db: Optional[DBConfig]
    project_path: Path
    llm: bool
    config_dir: Path
    modules: list[str] = field(default_factory=lambda: ["KYC", "AML", "TFS"])
    expected_values: dict[str, dict[str, Any]] = field(default_factory=dict)
    args: dict[str, Any] = field(default_factory=dict)
    # Project-level shared inputs (declared in project.yaml:inputs). Keys are
    # well-known: `kyc_sfd`, `aml_sfd`, `csv_dir`. Values are absolute paths
    # (resolved against `inputs_dir`) or None when the project hasn't
    # declared that input. Tools whose manifest declares
    # `module_input: <key>` auto-pick from this map.
    project_inputs: dict[str, Optional[Path]] = field(default_factory=dict)
    # Per-project inputs root (`<inputs-root>/<client>/`). Always populated,
    # even if the directory doesn't exist yet.
    inputs_dir: Optional[Path] = None

    def outputs_dir_for(self, tool_id: str) -> Path:
        """Per-tool output dir: <config_dir>/outputs/<tool_id>/."""
        d = self.config_dir / "outputs" / tool_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def inputs_dir_for(self, tool_id: str) -> Path:
        """Per-tool inputs dir: <config_dir>/inputs/<tool_id>/ (LEGACY).
        Used as the fallback / interactive-prompt default when the project
        hasn't declared a shared `inputs:` block in project.yaml."""
        return self.config_dir / "inputs" / tool_id

    def project_input(self, key: str) -> Optional[Path]:
        """Resolved absolute path for a well-known project-level input
        (`kyc_sfd`, `aml_sfd`, `csv_dir`), or None if not declared / missing
        on disk. The path is verified — callers can `if ctx.project_input("kyc_sfd"):`."""
        p = self.project_inputs.get(key)
        if p is None:
            return None
        return p if p.exists() else None

    def expected_for(self, tool_id: str, check_id: str, default: Any = None) -> Any:
        """Look up an expected value: expected_values[tool_id][check_id] or default."""
        return self.expected_values.get(tool_id, {}).get(check_id, default)


def load_project(config_dir: Path, args: Optional[dict] = None) -> ProjectContext:
    """Read `<config_dir>/project.yaml` + `expected-values.yaml` into a ProjectContext.

    Auto-loads `<config_dir>/.env` if present (DATABASE_PASSWORD,
    ANTHROPIC_API_KEY) so the consultant doesn't have to export them manually.
    """
    config_dir = Path(config_dir).resolve()
    if not config_dir.is_dir():
        raise FileNotFoundError(
            f"Config dir not found: {config_dir}. Run `qcheck init` first."
        )

    env_file = config_dir / ".env"
    if env_file.exists():
        try:
            from dotenv import load_dotenv  # type: ignore[import-not-found]
            load_dotenv(env_file, override=False)
        except ImportError:
            pass

    project_yaml = config_dir / "project.yaml"
    if not project_yaml.exists():
        raise FileNotFoundError(f"Missing {project_yaml}")
    raw = yaml.safe_load(project_yaml.read_text(encoding="utf-8")) or {}

    if "project" not in raw:
        raise ValueError(f"{project_yaml} must declare `project: <name>`")

    expected_values: dict[str, dict[str, Any]] = {}
    expected_yaml = config_dir / "expected-values.yaml"
    if expected_yaml.exists():
        evraw = yaml.safe_load(expected_yaml.read_text(encoding="utf-8")) or {}
        expected_values = evraw.get("checks_by_tool") or {
            k: v for k, v in evraw.items() if isinstance(v, dict)
        }

    project_path = Path(raw.get("project_path", "./docs/"))
    if not project_path.is_absolute():
        project_path = (config_dir / project_path).resolve()

    raw_modules = raw.get("modules") or ["KYC", "AML", "TFS"]
    if isinstance(raw_modules, str):
        raw_modules = [raw_modules]
    modules = [m.upper() for m in raw_modules]

    # Resolve per-project inputs root + declared `inputs:` block.
    inputs_dir = resolve_inputs_dir(config_dir)
    project_inputs = read_project_inputs(config_dir)

    return ProjectContext(
        project=raw["project"],
        db=DBConfig.from_dict(raw.get("db")),
        project_path=project_path,
        llm=bool(raw.get("llm", False)),
        config_dir=config_dir,
        modules=modules,
        expected_values=expected_values,
        args=args or {},
        project_inputs=project_inputs,
        inputs_dir=inputs_dir,
    )
