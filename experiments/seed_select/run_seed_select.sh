#!/usr/bin/env bash
# RUNTIME WORK STAGE WIDE_RECORD [--after-limit READING]. The plan owns each stage's caps.
set -euo pipefail
if [[ $# -lt 4 ]]; then
    echo "usage: run_seed_select.sh RUNTIME WORK STAGE WIDE_RECORD [--after-limit READING]" >&2
    exit 2
fi
runtime=$(realpath -e "$1")
work=$(realpath -m "$2")
stage=$3
wide_record=$(realpath -e "$4")
shift 4
if [[ $# -ne 0 && ( $# -ne 2 || $1 != "--after-limit" ) ]]; then exit 2; fi
kit=$(cd "$(dirname "$0")" && pwd -P)
[[ "$kit" == "$runtime/experiments/seed_select" ]] || { echo "use the runtime's own launcher" >&2; exit 3; }
python=$(command -v "${SEED_SELECT_PYTHON:-python}")
if [[ -n "${SEED_SELECT_REHEARSAL_PLAN:-}" ]]; then
    [[ -z "${SEED_SELECT_SPEND_AUTHORIZED:-}" ]] || { echo "conflicting rehearsal and live settings" >&2; exit 3; }
    bins=$(realpath -e "${SEED_SELECT_STANDINS:?missing rehearsal executables}")
    plan=$(realpath -e "$SEED_SELECT_REHEARSAL_PLAN")
    vars=("COMPARE_SANDBOX=${COMPARE_SANDBOX:?missing rehearsal declaration}" "SEED_SET_STUB_PLAN=${SEED_SET_STUB_PLAN:?missing scripted answers}")
    mode=(--mode rehearsal --plan "$plan")
else
    [[ "${SEED_SELECT_SPEND_AUTHORIZED:-}" == yes ]] || { echo "live stage needs explicit authorization" >&2; exit 3; }
    echo "live stage requires a host-only subscription transport; run the stand-in rehearsal" >&2
    exit 3
fi
cd "$runtime"
exec env -i "HOME=$HOME" "USER=${USER:-$(id -un)}" LANG=C.UTF-8 TERM=dumb DISABLE_AUTOUPDATER=1 \
    "PATH=$bins:$(dirname "$python"):/usr/bin:/bin" "PYTHONPATH=$runtime" "${vars[@]}" \
    "$python" -P -m experiments.seed_select.run run --runtime "$runtime" --work "$work" --stage "$stage" \
    --wide-record "$wide_record" "${mode[@]}" "$@"
