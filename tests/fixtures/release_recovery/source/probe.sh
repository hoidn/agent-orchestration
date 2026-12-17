set -eu
site=$1
scenario=$2
attempt=${ORCHESTRATOR_OUTPUT_BUNDLE_PATH%/*}
attempt=${attempt##*/}
printf '%s %s\n' "$site" "$attempt" >> dispatches.txt

if [ "$site" = seed ]; then
    value=7
else
    if [ "$attempt" = attempt-1 ]; then
        case "$scenario" in
            failed) exit 17 ;;
            interrupted) sleep 60 ;;
        esac
    fi
    value=$(($3 + 5))
fi
printf '%s' "$value" > "$ORCHESTRATOR_OUTPUT_BUNDLE_PATH"
