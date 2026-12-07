from __future__ import annotations

from pathlib import Path
from typing import Optional, TYPE_CHECKING

from core.dotnet import has_dotnet_project

if TYPE_CHECKING:
    from core.context import RepoContext


def detect_package_manager(ctx: "RepoContext") -> Optional[str]:
    """Package manager of the manifest directory this run is scoped to:
    the workspace containing cwd in subtree mode, else the repo root."""
    return detect_package_manager_at(ctx.manifest_root, ceiling=ctx.root)


def _js_lockfile_pm(root: Path) -> Optional[str]:
    """pm named by a JS lockfile (or pnpm-workspace.yaml) directly in ``root``."""
    if (root / "pnpm-lock.yaml").exists() or (root / "pnpm-workspace.yaml").exists():
        return "pnpm"
    if (root / "package-lock.json").exists():
        return "npm"
    if (root / "yarn.lock").exists():
        return "yarn"
    if (root / "bun.lock").exists() or (root / "bun.lockb").exists():
        return "bun"
    return None


def _inherited_js_pm(root: Path, ceiling: Path) -> Optional[str]:
    """pm from the nearest JS lockfile in an ancestor of ``root``, stopping
    at ``ceiling`` (inclusive). A pnpm / npm / yarn / bun workspace keeps its
    one lockfile at the workspace root, not in each package. Never looks
    above ``ceiling`` (the repo root)."""
    try:
        root.relative_to(ceiling)
    except ValueError:
        return None
    current = root
    while current != ceiling:
        current = current.parent
        found = _js_lockfile_pm(current)
        if found:
            return found
    return None


def detect_package_manager_at(root: Path, ceiling: Optional[Path] = None) -> Optional[str]:
    """pm of ``root``. With ``ceiling`` (the repo root), a directory that has
    a package.json but no pm of its own inherits the nearest ancestor JS
    lockfile up to ``ceiling``. Only JS lockfiles are inherited: uv.lock /
    poetry.lock live next to the Python project they belong to."""
    found = _detect_package_manager_here(root)
    if found is None and ceiling is not None and (root / "package.json").exists():
        return _inherited_js_pm(root, ceiling)
    return found


def _detect_package_manager_here(root: Path) -> Optional[str]:
    # JS/TS
    found_js = _js_lockfile_pm(root)
    if found_js:
        return found_js
    if (root / "deno.json").exists() or (root / "deno.jsonc").exists():
        return "deno"
    # Python — uv/poetry take precedence over plain python
    if (root / "uv.lock").exists() or (root / "uv.toml").exists():
        return "uv"
    if (root / "poetry.lock").exists():
        return "poetry"
    if (root / "pyproject.toml").exists():
        return "python"
    # JVM
    if (root / "gradlew").exists() or (root / "build.gradle").exists() or (root / "build.gradle.kts").exists():
        return "gradle"
    if (root / "pom.xml").exists():
        return "maven"
    if (root / "build.sbt").exists():
        return "sbt"
    # Other
    if (root / "go.mod").exists():
        return "go"
    if (root / "Cargo.toml").exists():
        return "cargo"
    if (root / "composer.json").exists():
        return "composer"
    if (root / "mix.exs").exists():
        return "mix"
    if (root / "Package.swift").exists():
        return "swift"
    # has_dotnet_project() is the single source of truth shared with
    # detectors/dotnet_stack.py (unlike the gradle exists() check just
    # above, which stays duplicated between this module and
    # detectors/java_stack.py -- that one is a single trivial exists() call
    # on each side, with no parsing logic worth protecting behind a shared
    # helper; the dotnet check now has to inspect solution file contents,
    # see core/dotnet.py, so a drift between two hand-rolled copies would
    # be much easier to introduce and much harder to notice).
    if has_dotnet_project(root):
        return "dotnet"
    return None
