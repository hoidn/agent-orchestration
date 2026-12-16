"""Reserve tests that need a delegated Bubblewrap host for qualification."""

import os
from pathlib import Path

import pytest


BACKEND = "tests/test_provider_isolation_backend.py"
IDENTITY = "tests/test_provider_isolation_backend_identity_negatives.py"
REAL_LAUNCHES = (
    "test_real_rootless_projection_denies_external_and_publishes_only_scratch",
    "test_real_controller_attempt_certified_check_denies_g0_without_bundle",
    "test_real_timeout_kills_exact_slot_and_proves_quiescence",
)
HOST_REQUIRED = {
    BACKEND: {
        *REAL_LAUNCHES,
        "test_fixed_backend_preflight_is_content_addressed_and_revalidates",
        "test_backend_identity_revalidation_rejects_any_bound_byte_change",
        "test_delegated_cgroup_slot_is_reloadable_kill_and_empty_authority",
        "test_launch_authorities_cross_bind_backend_gate_and_exact_slot",
    },
    IDENTITY: {
        "test_real_backend_accepts_recorded_safe_system_closure_symlinks",
        "test_revalidation_rejects_same_version_executable_path_replacement",
        "test_revalidation_rejects_same_inode_same_size_content_mutation",
        "test_revalidation_rejects_each_startup_closure_member_replacement",
        "test_revalidation_rejects_startup_configuration_appearance",
    },
}
HOST_REASON = "requires a separate qualified Bubblewrap host with delegated cgroup v2"


def delegated_scope_available() -> bool:
    try:
        relative = next(line[4:] for line in Path("/proc/self/cgroup").read_text().splitlines()
                        if line.startswith("0::/"))
        scope = Path("/sys/fs/cgroup") / relative
        return (scope.stat().st_uid == os.geteuid() and os.access(scope, os.W_OK | os.X_OK)
                and (scope / "cgroup.events").is_file())
    except (OSError, StopIteration):
        return False


def pytest_collection_modifyitems(items):
    if delegated_scope_available():
        return
    for item in items:
        module, _, name = item.nodeid.partition("::")
        name = name.partition("[")[0]
        if name in HOST_REQUIRED.get(module, ()):
            item.add_marker(pytest.mark.skip(reason=HOST_REASON))
