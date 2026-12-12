"""Commands for reproducing the paper's accepted cross-model split figures."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

PAPER = Path("/home/ollie/Documents/ptycho-2026")
SCIENCE = Path("/home/ollie/Documents/PtychoPINN")
SOURCE = Path("scripts/studies/paper_figures/cross_model_split_figure.py")
MODULE = ".".join(SOURCE.with_suffix("").parts)
FORMATS = (".png", ".pdf", ".caption.md", ".provenance.json")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def active_figures(paper, supported):
    """Follow the manuscript's literal TeX includes and image references."""
    pending = [paper / "manuscript.tex"]
    visited, selected = set(), set()
    while pending:
        source = pending.pop()
        if source in visited:
            continue
        visited.add(source)
        tex = re.sub(r"(?<!\\)%[^\n]*", "", source.read_text(encoding="utf-8"))
        for included in re.findall(r"\\(?:input|include)\s*\{([^{}]+)\}", tex):
            pending.append((paper / included).with_suffix(".tex"))
        drawings = re.findall(r"\\includegraphics\*?\s*(?:\[[^\]]*\]\s*)?\{figures/([^/{}]+)\}", tex)
        selected.update(Path(name).stem for name in drawings if Path(name).suffix in ("", ".pdf", ".png"))
    result = sorted(selected.intersection(supported))
    if not result:
        raise ValueError("manuscript includes no supported split figures")
    return result


def discover():
    from scripts.studies.paper_figures.cross_model_split_figure import FIGURES
    figures = active_figures(PAPER, FIGURES)
    stage = Path(tempfile.mkdtemp(prefix="figure-batch-", dir="."))
    return {"figures": figures, "stage": str(stage)}


def provenance_inputs(document, caption, generator):
    """Identify each declared input. Only the output caption and loaded module move."""
    rows = document["inputs"]
    if not isinstance(rows, list) or len(rows) < 3:
        raise ValueError("incomplete input manifest")
    result = {}
    for row in rows:
        path = Path(row["path"])
        if not path.is_absolute() or path.name != row["filename"]:
            raise ValueError(f"inconsistent input path {path}")
        key = str(path)
        if path == generator:
            key = "@generator"
        if path.name == caption.name:
            key = "@caption"
        checksum = row["sha256"]
        if key in result or not re.fullmatch("[0-9a-f]{64}", checksum):
            raise ValueError(f"duplicate input or invalid checksum for {key}")
        result[key] = checksum
    if not {"@generator", "@caption"} <= result.keys():
        raise ValueError("generator or caption absent from input manifest")
    return result


def documented_source(provenance, expected_sha, directory):
    """Prefer the working source when its bytes match the documented input."""
    current = SCIENCE / SOURCE
    if digest(current) == expected_sha:
        return current
    commit = provenance["commit"]
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("expected a full Git commit in the accepted provenance")
    blob = subprocess.check_output(["git", "-C", str(SCIENCE), "show", f"{commit}:{SOURCE}"])
    if hashlib.sha256(blob).hexdigest() != expected_sha:
        raise ValueError("Git generator differs from accepted source digest")
    recovered = directory / SOURCE.name
    recovered.write_bytes(blob)
    return recovered


def image_identity(path):
    from PIL import Image
    with Image.open(path) as image:
        rgba = image.convert("RGBA")
        return {"size": rgba.size, "rgba_sha256": hashlib.sha256(rgba.tobytes()).hexdigest()}


def pdf_identity(path):
    """Hash every decoded PPM page, including its dimensions, with one rasterizer."""
    with tempfile.TemporaryDirectory(dir=".") as tmp:
        prefix = Path(tmp) / "page"
        subprocess.run(["pdftoppm", "-r", "150", str(path), str(prefix)], check=True)
        pages = sorted(prefix.parent.glob("page-*.ppm"), key=lambda p: int(p.stem.rsplit("-", 1)[1]))
        if not pages:
            raise ValueError(f"PDF has no rendered pages: {path}")
        return [digest(page) for page in pages]


def compare(accepted, rendered, source):
    original = read(accepted.with_suffix(".provenance.json"))
    fresh = read(rendered.with_suffix(".provenance.json"))
    original_inputs = provenance_inputs(original, accepted.with_suffix(".caption.md"), SCIENCE / SOURCE)
    fresh_inputs = provenance_inputs(fresh, rendered.with_suffix(".caption.md"), source)
    checks = {}

    def check(label, expected, actual):
        checks[label] = {"expected": expected, "actual": actual, "matches": expected == actual}

    for key in sorted(original_inputs.keys() | fresh_inputs.keys()):
        check("input " + key, original_inputs.get(key), fresh_inputs.get(key))
    # Mirror manifests describe the score and mask files used instead of direct inputs.
    for key in sorted(original.keys() | fresh.keys()):
        if key not in {"inputs", "commit"}:
            def identity(doc):
                value = doc.get(key)
                if key.endswith("_manifest") and value is not None:
                    return [value["path"], value["sha256"]]
                return value
            check(key, identity(original), identity(fresh))
    caption = accepted.with_suffix(".caption.md")
    check("paper caption provenance", original_inputs["@caption"], digest(caption))
    check("caption bytes", digest(caption), digest(rendered.with_suffix(".caption.md")))
    for ext, identify in ((".png", image_identity), (".pdf", pdf_identity)):
        check(ext, identify(accepted.with_suffix(ext)), identify(rendered.with_suffix(ext)))
    return checks


def attempt(stage, name, mode):
    accepted = PAPER / "figures" / name
    parent = stage / name / mode
    parent.mkdir(parents=True, exist_ok=True)
    # Each retry gets a clean output directory even after an interrupted render.
    directory = Path(tempfile.mkdtemp(prefix="render-", dir=parent)).resolve()
    receipt = directory / "receipt.json"
    evidence = {"figure": name, "recipe": mode, "matches": False}
    try:
        reference = read(accepted.with_suffix(".provenance.json"))
        os.environ["PAPER_VARIANT"] = reference["paper_variant"]
        source = SCIENCE / SOURCE
        if mode == "documented":
            inputs = provenance_inputs(reference, accepted.with_suffix(".caption.md"), source)
            source = documented_source(reference, inputs["@generator"], directory)
            from scripts.studies.paper_figures.common import FIGURE_STYLE
            FIGURE_STYLE["font.sans-serif"] = ["Liberation Sans"]
        spec = importlib.util.spec_from_file_location(MODULE, source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.render(directory, (name,))
        rendered = directory / name
        checks = compare(accepted, rendered, source)
        evidence.update(source=str(source), checks=checks,
                        matches=all(check["matches"] for check in checks.values()),
                        exports={ext: digest(rendered.with_suffix(ext)) for ext in FORMATS})
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.CalledProcessError) as error:
        evidence["error"] = f"{type(error).__name__}: {error}"
    write(receipt, evidence)
    return {"matches": evidence["matches"], "receipt": str(receipt)}


def accept(stage, name, mode, receipt):
    evidence = read(receipt)
    directory = receipt.parent
    if not evidence["matches"] or (evidence["figure"], evidence["recipe"]) != (name, mode):
        raise ValueError("attempt has no matching receipt")
    target = stage / "accepted" / name
    target.parent.mkdir(exist_ok=True)
    # Publish all four files as a single directory, safe across interruption/resume.
    with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
        bundle = Path(scratch) / name
        bundle.mkdir()
        for ext in FORMATS:
            export = name + ext
            shutil.copyfile(directory / export, bundle / export)
            if digest(bundle / export) != evidence["exports"][ext]:
                raise ValueError(f"{export} changed after verification")
        if target.exists():
            if any(digest(target / (name + ext)) != evidence["exports"][ext] for ext in FORMATS):
                raise ValueError(f"accepted output conflict in {target}")
        else:
            bundle.rename(target)
    return {"figure": name, "status": "accepted-" + mode, "receipt": str(receipt)}


def main(argv):
    global PAPER, SCIENCE
    if Path("binding.json").exists():
        binding = read(Path("binding.json"))
        PAPER = Path(binding["paper"]).resolve(strict=True)
        SCIENCE = Path(binding["science"]).resolve(strict=True)
    if any(Path.cwd().is_relative_to(repo) for repo in (SCIENCE, PAPER)):
        raise ValueError("stage the workflow in a private workspace outside both research repositories")
    os.environ.update(CUDA_VISIBLE_DEVICES="", MPLBACKEND="Agg", MPLCONFIGDIR=str(Path.cwd() / ".mplconfig"))
    sys.path.insert(0, str(SCIENCE))
    if argv == ["discover"]:
        return discover()
    action, stage, name, mode, *extra = argv
    if not re.fullmatch(r"figure-batch-[\w-]+", stage) or not re.fullmatch(r"[\w-]+", name):
        raise ValueError("invalid batch or figure name")
    if mode not in {"default", "documented"}:
        raise ValueError("unknown render recipe")
    if action == "attempt" and not extra:
        return attempt(Path(stage), name, mode)
    if action == "accept" and len(extra) == 1:
        return accept(Path(stage), name, mode, Path(extra[0]))
    raise ValueError("unknown operation")


if __name__ == "__main__":
    write(Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]), main(sys.argv[1:]))
