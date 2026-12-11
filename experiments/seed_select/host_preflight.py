"""Offline, synthetic host check for the reviewed Codex 0.171.0 profile.

This checks strict configuration parsing and one fixed local sandbox edit. It
does not inspect credentials, start a provider turn, or qualify a live stage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from experiments.seed_select import host_transport


FORMAT = "seed-select-host-preflight/v1"
_TIMEOUT_SECONDS = 45
_INPUT = "seed-select synthetic host preflight\n"
_COMMAND = "/bin/cat input.txt > edited.txt && /usr/bin/test -s edited.txt && /bin/cat edited.txt"
_REVIEWED_APP_SERVER_VERSION = host_transport.REVIEWED_BINARY_VERSION.rsplit(" ", 1)[-1]


def _quote_toml(value: str) -> str:
    """JSON basic strings are valid TOML basic strings and escape path text safely."""
    return json.dumps(value, ensure_ascii=True)


def _profile_configs(
    candidate: Path,
    scratch: Path,
    result_file: Path,
    codex_home: Path,
    records: Path,
    home: Path,
) -> list[str]:
    filesystem = ",".join(
        (
            '":root"="deny"',
            '":minimal"="read"',
            f"{_quote_toml(str(candidate))}=\"write\"",
            f"{_quote_toml(str(scratch))}=\"write\"",
            f"{_quote_toml(str(result_file))}=\"write\"",
            f"{_quote_toml(str(codex_home))}=\"deny\"",
            f"{_quote_toml(str(records))}=\"deny\"",
            f"{_quote_toml(str(home))}=\"deny\"",
        )
    )
    return [
        'default_permissions="seed"',
        f"permissions.seed.filesystem={{{filesystem}}}",
        "permissions.seed.network.enabled=false",
        'approval_policy="never"',
        "project_doc_max_bytes=0",
        'shell_environment_policy.inherit="none"',
        f"log_dir={_quote_toml(str(records / 'logs'))}",
        f"sqlite_home={_quote_toml(str(records / 'sqlite'))}",
        "features.multi_agent=false",
        "features.multi_agent_v2=false",
        "features.skip_host_skill_discovery=true",
        "features.apps=false",
        "features.plugins=false",
        "features.shell_snapshot=false",
    ]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _text(value: str | bytes | None, root: Path) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    return value.replace(str(root), "<private-temp>")[:8000]


def _run_check(argv: list[str], *, cwd: Path, env: dict[str, str], root: Path) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "exit_code": None,
            "timed_out": True,
            "stdout": _text(exc.stdout, root),
            "stderr": _text(exc.stderr, root),
        }
    except OSError as exc:
        return {"exit_code": None, "launch_error": _text(f"{type(exc).__name__}: {exc}", root)}
    return {
        "exit_code": completed.returncode,
        "timed_out": False,
        "stdout": _text(completed.stdout, root),
        "stderr": _text(completed.stderr, root),
    }


def _replace_paths(value: str, replacements: list[tuple[str, str]]) -> str:
    for path, label in replacements:
        value = value.replace(path, f"<{label}>")
    return value


def _report_profile(configs: list[str], paths: dict[str, Path]) -> dict[str, Any]:
    encoded = json.dumps(configs, ensure_ascii=True, separators=(",", ":")).encode()
    replacements = [
        (json.dumps(str(path), ensure_ascii=True)[1:-1], label)
        for label, path in paths.items()
    ]
    return {
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "hash_scope": "ordered exact -c argument values, including this run's private paths",
        "config_arguments_template": [
            _replace_paths(value, replacements) for value in configs
        ],
        "path_grants": [
            {"path": "<candidate>", "access": "write"},
            {"path": "<scratch>", "access": "write"},
            {"path": "<result-file>", "access": "write"},
            {"path": "<codex-home>", "access": "deny"},
            {"path": "<private-records>", "access": "deny"},
            {"path": "<home>", "access": "deny"},
        ],
        "temporary_paths_removed_from_artifact": True,
    }


def run_preflight(binary_path: str | Path) -> dict[str, Any]:
    """Run only the pinned binary's strict offline validator and fixed sandbox edit."""
    binary_input = Path(binary_path)
    report: dict[str, Any] = {
        "format": FORMAT,
        "scenario": "fixed-synthetic-s1-ordinary-edit",
        "status": "unsupported",
        "binary": {
            "requested_path": str(binary_input),
            "reviewed_version": host_transport.REVIEWED_BINARY_VERSION,
            "expected_sha256": host_transport.REVIEWED_BINARY_SHA256,
            "observed_sha256": None,
        },
        "checks": {},
        "scope": (
            "Synthetic setup and one ordinary local edit only; this is not proof of complete "
            "isolation, credential or session behavior, live provider operation, or stage approval."
        ),
    }

    if sys.platform != "linux":
        report["failure"] = "the reviewed native binary and sandbox scenario are Linux-specific"
        return report
    try:
        binary = binary_input.resolve(strict=True)
        if not binary.is_file():
            raise OSError("binary path is not a regular file")
        observed_digest = _sha256(binary)
    except OSError as exc:
        report["failure"] = f"cannot bind reviewed binary before execution: {type(exc).__name__}: {exc}"
        return report

    report["binary"].update({"path": str(binary), "observed_sha256": observed_digest})
    if observed_digest != host_transport.REVIEWED_BINARY_SHA256:
        report["failure"] = "binary digest does not match the reviewed Codex 0.171.0 pin"
        return report

    private_root: Path | None = None
    try:
        with tempfile.TemporaryDirectory(prefix="seed-select-host-preflight-") as temp_root:
            root = Path(temp_root).resolve()
            private_root = root
            candidate = root / "candidate"
            scratch = root / "scratch"
            output_dir = root / "output"
            result_file = output_dir / "result.txt"
            home = root / "home"
            codex_home = root / "codex-home"
            records = root / "records"
            for directory in (candidate, scratch, output_dir, home, codex_home, records):
                directory.mkdir()
            (records / "logs").mkdir()
            (records / "sqlite").mkdir()
            (candidate / "input.txt").write_text(_INPUT, encoding="utf-8")
            result_file.touch()

            env = {
                "HOME": str(home),
                "CODEX_HOME": str(codex_home),
                "TMPDIR": str(scratch),
                "PATH": "/usr/bin:/bin",
                "LANG": "C.UTF-8",
            }
            paths = {
                "candidate": candidate,
                "scratch": scratch,
                "result-file": result_file,
                "codex-home": codex_home,
                "private-records": records,
                "home": home,
            }
            configs = _profile_configs(candidate, scratch, result_file, codex_home, records, home)
            report["profile"] = _report_profile(configs, paths)
            report["environment"] = {
                "keys": sorted(env),
                "PATH": env["PATH"],
                "LANG": env["LANG"],
                "private_home_directories_empty_before_checks": True,
            }

            startup_argv = [str(binary), "app-server", "--strict-config", "--print-startup-config"]
            for config in configs:
                startup_argv.extend(("-c", config))
            startup = _run_check(startup_argv, cwd=candidate, env=env, root=root)
            try:
                startup_payload = json.loads(startup.get("stdout", ""))
            except (json.JSONDecodeError, TypeError):
                startup_payload = None
            app_server_version = (
                startup_payload.get("appServerVersion")
                if isinstance(startup_payload, dict)
                else None
            )
            startup["app_server_version"] = app_server_version
            startup["version_matches_reviewed_pin"] = (
                app_server_version == _REVIEWED_APP_SERVER_VERSION
            )
            report["checks"]["strict_startup_config"] = startup
            if startup.get("exit_code") != 0 or not startup["version_matches_reviewed_pin"]:
                report["failure"] = (
                    "strict startup-config validation failed or did not report the pinned appServerVersion"
                )
                return report

            sandbox_argv = [str(binary), "sandbox", "-P", "seed", "-C", str(candidate)]
            for config in configs:
                sandbox_argv.extend(("-c", config))
            sandbox_argv.extend(("--", "/bin/sh", "-c", _COMMAND))
            sandbox = _run_check(sandbox_argv, cwd=candidate, env=env, root=root)
            edited_path = candidate / "edited.txt"
            try:
                edited = edited_path.read_text(encoding="utf-8")
            except OSError:
                edited = None
            sandbox.update(
                {
                    "candidate_edit_matches_fixed_input": edited == _INPUT,
                    "candidate_edit_bytes": len(edited.encode("utf-8")) if edited is not None else None,
                    "stdout_matches_fixed_candidate": sandbox.get("stdout") == _INPUT,
                }
            )
            report["checks"]["sandbox_edit"] = sandbox
            if (
                sandbox.get("exit_code") != 0
                or edited != _INPUT
                or not sandbox["stdout_matches_fixed_candidate"]
            ):
                report["failure"] = "normal native sandbox did not complete the fixed candidate edit"
                return report

            report["status"] = "passed"
            return report
    except (OSError, RuntimeError) as exc:
        detail = f"{type(exc).__name__}: {exc}"
        if private_root is not None:
            detail = _text(detail, private_root)
        report["failure"] = f"preflight setup failed: {detail}"
        return report


def _write_new_json(path: Path, report: dict[str, Any]) -> None:
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    with path.open("x", encoding="utf-8") as stream:
        stream.write(payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="new JSON file for the non-secret receipt")
    parser.add_argument("--binary", type=Path, default=Path(host_transport.REVIEWED_BINARY))
    args = parser.parse_args(argv)
    report = run_preflight(args.binary)
    try:
        _write_new_json(args.out, report)
    except OSError as exc:
        parser.error(f"cannot create new output file {args.out}: {exc}")
    print(f"{report['status']}: {args.out}")
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
