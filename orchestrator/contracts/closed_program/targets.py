"""Existing target admission and compiler schema facts shared without source access."""

CURRENT_TARGET_DSL_VERSION = "2.41"
ORDINARY_RESULT_MODE_MIN_TARGET_DSL_VERSION = "2.41"
OPERATOR_GENERATION_MIN_TARGET_DSL_VERSION = "2.41"
LIVE_CONTROL_MIN_TARGET_DSL_VERSION = "2.40"
PHASED_PROVIDER_MIN_TARGET_DSL_VERSION = "2.39"
EVALUATED_EXECUTION_MIN_TARGET_DSL_VERSION = "2.35"
# A wire value, not a source target: every path-mode run-reference config records this string, and the
# checker requires it. It is spelled on its own so that moving the evaluated-execution floor does not
# change recorded config bytes.
PATH_MODE_RUN_REF_TARGET_DSL_VERSION = "2.35"
PARALLEL_MAP_MIN_TARGET_DSL_VERSION = "2.37"
RUN_REF_CONFINED_MIN_TARGET_DSL_VERSION = "2.38"
AGENT_SESSIONS_MIN_TARGET_DSL_VERSION = "2.38"
DEFAULT_LOWERING_SCHEMA = 2

HOST_INPUT_TARGET_ERROR = f"host input requires target {LIVE_CONTROL_MIN_TARGET_DSL_VERSION}"
LIVE_CONTROL_TARGET_ERROR = f"scoped live interaction requires target {LIVE_CONTROL_MIN_TARGET_DSL_VERSION}"
PHASED_PROVIDER_TARGET_ERROR = f"phased provider requires target {PHASED_PROVIDER_MIN_TARGET_DSL_VERSION}"

# Source admission (lane D stage 4, ruling R2): every module of a source graph declares the current target.
SUPPORTED_TARGET_DSL_VERSIONS = frozenset({CURRENT_TARGET_DSL_VERSION})
# Read-only labels (ruling R3): the checker reads a stored program at any of these targets, so `report`, the
# dashboard and the monitor read every recorded run; only a run at the current target is continued or rewritten.
_RETIRED_TARGET_RELEASES = {
    "2.35": "v0.2.1",
    "2.36": "v0.2.1",
    "2.37": "v0.2.1",
    "2.38": "v0.2.1",
    "2.39": "v0.2.1",
    "2.40": "archive/last-2.40-b014f8486",
}
READABLE_PROGRAM_TARGET_DSL_VERSIONS = frozenset({*_RETIRED_TARGET_RELEASES, CURRENT_TARGET_DSL_VERSION})
MIGRATION_SECTION = "docs/lisp_workflow_drafting_guide.md#migrating-from-an-older-target"


def target_dsl_is_retired_label(target: object) -> bool:
    """Whether `target` is an older target this release reads in a stored program but no longer compiles."""

    return isinstance(target, str) and target in _RETIRED_TARGET_RELEASES


def target_dsl_is_retired_entry(target: str) -> bool:
    """An executable entry at a retired target: 2.14 to 2.34 (no evaluated execution) or a readable retired label."""

    try:
        major, minor = (int(part) for part in target.split("."))
    except ValueError:
        return False
    return (target == f"{major}.{minor}" and major == 2 and 14 <= minor < 35) or target_dsl_is_retired_label(target)


def retired_release(target: str) -> str:
    """Return the last compatible release for a readable retired target."""
    return _RETIRED_TARGET_RELEASES[target]


def retired_target_migration(target: str) -> str:
    """Explain how to migrate the source and which release still compiles it."""

    return (f"target DSL {target} is no longer compiled; migrate the source to {CURRENT_TARGET_DSL_VERSION} "
            f"({MIGRATION_SECTION}), or use the release tagged {retired_release(target)}")


def supports_phased_provider(target: str) -> bool:
    return target in READABLE_PROGRAM_TARGET_DSL_VERSIONS and target >= PHASED_PROVIDER_MIN_TARGET_DSL_VERSION


def supports_live_control(target: str) -> bool:
    return target in READABLE_PROGRAM_TARGET_DSL_VERSIONS and target >= LIVE_CONTROL_MIN_TARGET_DSL_VERSION


def requires_ordinary_result_mode(target: str) -> bool:
    return target in READABLE_PROGRAM_TARGET_DSL_VERSIONS and target >= ORDINARY_RESULT_MODE_MIN_TARGET_DSL_VERSION


def requires_operator_generation(target: str) -> bool:
    return target in READABLE_PROGRAM_TARGET_DSL_VERSIONS and target >= OPERATOR_GENERATION_MIN_TARGET_DSL_VERSION


def target_dsl_supports_parallel_map(target_dsl_version: str) -> bool:
    """Return whether a registered target admits the parallel map frontend."""

    return target_dsl_version in READABLE_PROGRAM_TARGET_DSL_VERSIONS and tuple(
        map(int, target_dsl_version.split("."))
    ) >= (2, 37)


def target_dsl_supports_run_ref_confined(target_dsl_version: str) -> bool:
    """Return whether a registered target admits `run-ref :program (:workflow ...)`."""

    return target_dsl_version in READABLE_PROGRAM_TARGET_DSL_VERSIONS and tuple(
        map(int, target_dsl_version.split("."))
    ) >= (2, 38)


def target_dsl_supports_agent_sessions(target_dsl_version: str) -> bool:
    """Return whether a registered target admits `agent`, `Agent` and agent turns."""

    return target_dsl_version in READABLE_PROGRAM_TARGET_DSL_VERSIONS and tuple(
        map(int, target_dsl_version.split("."))
    ) >= (2, 38)


def target_dsl_uses_evaluated_execution(target_dsl_version: str) -> bool:
    """Return whether a target routes execution through the evaluated runtime."""

    try:
        target = tuple(int(part) for part in target_dsl_version.split("."))
        minimum = tuple(
            int(part)
            for part in EVALUATED_EXECUTION_MIN_TARGET_DSL_VERSION.split(".")
        )
    except (AttributeError, TypeError, ValueError):
        return False
    return target >= minimum
