"""The suite leaves its basetemp removable: a test that seals a folder inside another read-only folder (as a provider
environment snapshot's `rootfs` is) no longer leaves a tree pytest's own cleanup cannot delete (`garbage-*`)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from _pytest.pathlib import rm_rf

ROOT = Path(__file__).resolve().parents[1]
SEALS_A_TREE = """
def test_seals(tmp_path):
    (tmp_path / "rootfs" / "workspace" / "closed").mkdir(parents=True)
    (tmp_path / "rootfs" / "workspace" / "file").write_text("x")
    (tmp_path / "rootfs" / "workspace" / "closed").chmod(0o000)
    (tmp_path / "rootfs" / "workspace").chmod(0o555)
    (tmp_path / "rootfs").chmod(0o500)
"""


def test_pytest_can_delete_the_basetemp_after_a_test_seals_a_tree(tmp_path):
    (tmp_path / "test_seal.py").write_text(SEALS_A_TREE, encoding="utf-8")
    basetemp = tmp_path / "b"
    result = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "tests.conftest", "-p", "no:cacheprovider",
                             f"--basetemp={basetemp}", str(tmp_path / "test_seal.py")],
                            cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(ROOT)},
                            capture_output=True, text=True, check=False, timeout=120)
    assert result.returncode == 0, result.stdout
    rm_rf(basetemp)
    assert not basetemp.exists()
