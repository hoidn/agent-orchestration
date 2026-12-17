"""Reserve tests that need a delegated Bubblewrap host for qualification."""

import os
from pathlib import Path

import pytest


BACKEND = "tests/test_provider_isolation_backend.py"
IDENTITY = "tests/test_provider_isolation_backend_identity_negatives.py"
PROMPT_RESUME_CHILD = "tests/test_prompt_resume_child.py"
PROMPT_RESUME_CLI = "tests/test_executor_retirement_cutoff.py"
PROMPT_RESUME_CLI_TEST = "test_native_prompt_resume_real_cli_dispatch_under_compiler_blocker"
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
    PROMPT_RESUME_CHILD: {
        "test_fork_child_inherits_pty_stdio_and_closes_other_fds",
        "test_child_cannot_unlink_controller_lock",
        "test_four_lane_argv_env_cwd_matrix",
        "test_ambient_inherits_caller_env_without_broker",
        "test_fork_keeps_source_and_creates_one_direct_primary",
        "test_fork_accepts_result_sidecar_artifacts",
        "test_fork_record_is_exact_closed_continuation",
        "test_in_place_keeps_primary_and_extends_prefix",
        "test_in_place_valid_title_update_is_allowed",
        "test_in_place_misbehavior_publishes_one_failed_record",
        "test_fork_misbehavior_publishes_one_failed_record",
        "test_swap_failure_leaves_post_manifest_null",
        "test_failed_continuation_blocks_later_orchestrator_lookup",
        "test_profile_confinement_mutation_boundaries",
        "test_profile_record_binds_the_executed_policy_not_the_link",
        "test_cli_pty_subprocess_fork_end_to_end",
        "test_child_input_mutation_publishes_failed_record",
        "test_child_cannot_mutate_frozen_conf_authority",
        "test_profile_child_cannot_mutate_caller_runtime_roots",
        "test_malformed_live_tree_publishes_failed_record",
        "test_child_cannot_hardlink_result_outside_live_tree",
        "test_ambient_binary_swap_after_probe_never_executes_payload",
        "test_post_snapshot_live_drift_cannot_publish_success",
        "test_descendant_cannot_mutate_after_child_exit",
        "test_unsettled_child_skips_postconditions_and_publication",
        "test_wait_error_publishes_exactly_one_failed_record",
        "test_keyboard_interrupt_publishes_record_then_re_raises",
        "test_publication_collision_surfaces_record_error_and_adds_nothing",
        "test_two_successful_resumes_extend_one_valid_chain",
        "test_existing_chain_swap_at_publication_is_rejected",
        "test_post_start_commits_exactly_one_record_on_success",
        "test_post_start_commits_exactly_one_record_on_failure",
    },
    PROMPT_RESUME_CLI: {PROMPT_RESUME_CLI_TEST},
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
