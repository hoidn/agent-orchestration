"""Build and validate the full distribution and the core/Pi pilot from one source."""

from __future__ import annotations

import argparse
import ast
from email.parser import BytesParser
from fnmatch import fnmatchcase
from importlib.util import resolve_name
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import tomllib
from zipfile import ZipFile


FULL = "orchestrator"
CORE = "orchestrator-core"
PI = "orchestrator-pi"
FLAVORS = (FULL, CORE, PI)
PI_PACKAGE = "orchestrator.providers.pi"
PI_PATH = "orchestrator/providers/pi/"
FULL_ONLY_PREFIXES = (
    "orchestrator/omp_assets/",
    "orchestrator/providers/bundled/",
    "orchestrator/providers/inference_assets/",
)
FULL_ONLY_FILES = (
    "orchestrator/prompt_resume*.py",
    "orchestrator/prompt_scaffold*.py",
    "orchestrator/prompt_session*.py",
    "orchestrator/providers/agy_fork.py",
    "orchestrator/providers/inference_gateway.py",
    "orchestrator/providers/native_store_*.py",
    "orchestrator/providers/omp_*",
    "orchestrator/providers/session_transport_*.py",
    "orchestrator/workflow/run_ref/provider_transport.py",
    "orchestrator/workflow/run_ref/provider_worker.py",
)
REQUIRED_CORE_ASSETS = {
    "orchestrator/providers/price_table.json",
    "orchestrator/providers/schemas/provider-environment-manifest-v1.schema.json",
    "orchestrator/providers/schemas/provider-isolation-bundle-transfer-v1.schema.json",
    "orchestrator/providers/schemas/provider-isolation-network-inventory-v1.schema.json",
    "orchestrator/providers/schemas/provider-phase-isolation-v1.schema.json",
    "orchestrator/planning_assets/planner.orc",
    "orchestrator/review_assets/review_panel.orc",
    "orchestrator/workflow_lisp/stdlib_modules/std/improve.orc",
}
REQUIRED_PI_ASSETS = {f"{PI_PATH}{name}" for name in (
    "__init__.py", "pi_interactive_extension.mjs", "pi_steer_extension.mjs",
)}
FORBIDDEN_IMPORTS = {
    "artifacts", "demo", "docs", "editors", "examples", "experiments",
    "prompts", "reports", "scripts", "tests", "workflows",
}
SOURCE_METADATA = {"LICENSE.md", "MANIFEST.in", "PKG-INFO", "README.md", "pyproject.toml", "setup.cfg"}


def owner(path: str) -> str:
    """Return the distribution responsible for a file in the component layout."""
    if path.startswith(PI_PATH):
        return PI
    if path.startswith(FULL_ONLY_PREFIXES) or any(fnmatchcase(path, pattern) for pattern in FULL_ONLY_FILES):
        return FULL
    return CORE


def _reject_non_release_content(path: str) -> None:
    if path.startswith("orchestrator/demo/") or path.endswith((".pyc", ".pt")):
        raise ValueError(f"Unexpected release content: {path}")


def source_files(sdist: Path) -> dict[str, bytes]:
    files = {}
    with tarfile.open(sdist, "r:gz") as archive:
        for member in archive:
            if member.isdir():
                continue
            top, _, path = member.name.partition("/")
            path_parts = PurePosixPath(path).parts
            if not member.isfile() or not path or ".." in path_parts or top != sdist.name.removesuffix(".tar.gz"):
                raise ValueError(f"Unexpected source archive member: {member.name}")
            _reject_non_release_content(path)
            if path not in SOURCE_METADATA and not path.startswith("orchestrator/") and not path_parts[0].endswith(".egg-info"):
                raise ValueError(f"Unexpected source archive member: {path}")
            if path in files:
                raise ValueError(f"Duplicate source archive member: {path}")
            with archive.extractfile(member) as stream:
                files[path] = stream.read()
    return files


def wheel_files(wheel: Path) -> dict[str, bytes]:
    files = {}
    with ZipFile(wheel) as archive:
        for item in archive.infolist():
            if item.is_dir():
                continue
            path = item.filename
            _reject_non_release_content(path)
            if not path.startswith("orchestrator/") and not path.split("/", 1)[0].endswith(".dist-info"):
                raise ValueError(f"Unexpected wheel member: {path}")
            if path in files:
                raise ValueError(f"Duplicate wheel member: {path}")
            files[path] = archive.read(item)
    return files


def package_files(files: dict[str, bytes]) -> dict[str, bytes]:
    return {path: data for path, data in files.items() if path.startswith("orchestrator/")}


def _imports(node: ast.AST, package: str) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom):
        module = node.module or ""
        if node.level:
            module = resolve_name("." * node.level + module, package)
        return [module, *(f"{module}.{alias.name}" for alias in node.names)]
    return []


def check_core_imports(files: dict[str, bytes]) -> None:
    """Reject Python imports from shipped core into the repository's non-release trees."""
    for path, data in files.items():
        if not path.endswith(".py"):
            continue
        package = path.rpartition("/")[0].replace("/", ".")
        for node in ast.walk(ast.parse(data, path)):
            for imported in _imports(node, package):
                root = imported.removeprefix("orchestrator.").split(".")[0]
                if root in FORBIDDEN_IMPORTS:
                    raise ValueError(f"Core import of {imported} in {path}:{node.lineno}")


def _stage(source: dict[str, bytes], flavor: str, project: Path) -> None:
    import tomli_w

    metadata = tomllib.loads(source["pyproject.toml"].decode())
    config = metadata["project"]
    config["name"] = flavor
    setuptools = metadata["tool"]["setuptools"]
    if flavor == PI:
        config["dependencies"] = [f"{CORE}=={config['version']}"]
        config.pop("scripts")
        config.pop("optional-dependencies")
        setuptools["packages"] = [PI_PACKAGE]
    setuptools["package-data"] = {
        package: rules for package, rules in setuptools["package-data"].items()
        if owner(package.replace(".", "/") + "/") == flavor
    }
    selected = {path: data for path, data in package_files(source).items() if owner(path) == flavor}
    license_file = config["license"]["file"]
    for relative, data in {**selected, license_file: source[license_file]}.items():
        path = project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (project / "pyproject.toml").write_text(
        tomli_w.dumps({"project": config, "build-system": metadata["build-system"], "tool": {"setuptools": setuptools}}),
        encoding="utf-8",
    )


def artifacts(output: Path, name: str) -> tuple[Path, Path]:
    normalized = name.replace("-", "_")
    wheel, = output.glob(f"{normalized}-*.whl")
    sdist, = output.glob(f"{normalized}-*.tar.gz")
    return wheel, sdist


def _check_build(output: Path, flavor: str, expected: dict[str, bytes], version: str, python_floor: str) -> None:
    wheel, sdist = artifacts(output, flavor)
    wheel_contents = wheel_files(wheel)
    source_contents = source_files(sdist)
    if package_files(wheel_contents) != expected or package_files(source_contents) != expected:
        raise ValueError(f"{flavor} source and wheel package contents differ from the source ownership rules")
    wheel_meta, = (data for name, data in wheel_contents.items() if name.endswith(".dist-info/METADATA"))
    for contents in (wheel_meta, source_contents["PKG-INFO"]):
        metadata = BytesParser().parsebytes(contents)
        if (metadata["Name"], metadata["Version"], metadata["Requires-Python"]) != (flavor, version, python_floor):
            raise ValueError(f"Incorrect {flavor} archive metadata")
        if flavor == PI and metadata.get_all("Requires-Dist") != [f"{CORE}=={version}"]:
            raise ValueError("The Pi distribution must depend on the exact matching core")
    has_script = any(name.endswith(".dist-info/entry_points.txt") for name in wheel_contents)
    if has_script != (flavor != PI):
        raise ValueError(f"Unexpected entry point ownership in {flavor}")


def _build(project: Path, output: Path, *, isolation: bool) -> None:
    # The default PEP 517 build creates the sdist and then rebuilds the wheel from it.
    command = [sys.executable, "-m", "build", "--outdir", str(output)]
    if not isolation:
        command.append("--no-isolation")
    subprocess.run(command, cwd=project, check=True)


def build(source: Path, output: Path, *, isolation: bool = True) -> None:
    output.mkdir(parents=True, exist_ok=True)
    if any(output.glob("*.whl")) or any(output.glob("*.tar.gz")):
        raise ValueError(f"Distribution output already contains archives: {output}")
    _build(source, output, isolation=isolation)
    _, full_sdist = artifacts(output, FULL)
    contents = source_files(full_sdist)
    full = package_files(contents)
    config = tomllib.loads(contents["pyproject.toml"].decode())["project"]
    version, python_floor = config["version"], config["requires-python"]
    _check_build(output, FULL, full, version, python_floor)
    core, pi = ({path: data for path, data in full.items() if owner(path) == flavor} for flavor in (CORE, PI))
    if REQUIRED_CORE_ASSETS - core.keys() or REQUIRED_PI_ASSETS - pi.keys():
        raise ValueError("Required core or Pi assets are absent from the full source archive")
    check_core_imports(core)
    with TemporaryDirectory(prefix="orc-components-") as directory:
        for flavor, expected in ((CORE, core), (PI, pi)):
            project = Path(directory) / flavor
            _stage(contents, flavor, project)
            _build(project, output, isolation=isolation)
            _check_build(output, flavor, expected, version, python_floor)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--no-isolation", action="store_true")
    args = parser.parse_args()
    build(args.source.resolve(), args.output.resolve(), isolation=not args.no_isolation)


if __name__ == "__main__":
    main()
