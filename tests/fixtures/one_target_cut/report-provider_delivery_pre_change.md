# Workflow Status

## Run
- run_id: `20261013T200020Z-4ihtxh`
- status: `interrupted`
- workflow_file: `main.orc`
- started_at: `2026-10-13T20:00:20.649162+00:00`
- updated_at: `2026-10-13T20:00:20.681475+00:00`
- memo_offset: `2067`
- next_effect: `workflow:main::run / second`

## Inputs
```json
{
  "message": "typed input"
}
```

## Usage
- total: `unknown; attempts 1, 1 unknown`
- price_table: `https://platform.claude.com/docs/en/about-claude/pricing ; https://developers.openai.com/api/docs/pricing (2026-11-11)`

## Progress
- completed: `1`
- running: `0`
- failed: `0`
- pending: `0`
- skipped: `0`
- settling: `0`
- suspended: `0`
- invalidated: `0`
- total: `1`

## Steps

| # | step | status | time | produced |
| --- | --- | --- | --- | --- |
| 1 | first — codex · chosen-model · low | completed | 25 ms |  |

### 1. first — codex · chosen-model · low (completed)
- identity: `workflow:main::run / first`
- source: `/tmp/delivery-task0/interrupted/main.orc:5:19`
- kind: `provider`
- attempt: `1`
- result_path: `effects/e1695efa7c4db07a261f8cc92dca6333bf6f861662f3f910cc8495344fea998b/attempt-1/result.json`
- started_at: `2026-10-13T20:00:20.656016+00:00`
- completed_at: `2026-10-13T20:00:20.681475+00:00`
- usage: `unknown; attempts 1, 1 unknown`
```json
{
  "ok": true
}
```

