# ORC idea backlog

The highest-priority ideas come first. See the [roadmap](docs/plans/2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md) for work selected for implementation.

- [ ] **Use model behavior in workflow creation and evolution.** Give an author or mutator [observations of dissent, thoroughness and research judgment](docs/design/model_behavior.md) from the [behavior ledger](docs/plans/2026-12-11-model-behavior-ledger.md). Compare its role choices, quality and cost on fresh tasks with an equally funded author working without those observations.
- [ ] **Research once and initialize several agents.** Compare [a shared brief and native session forks](docs/design/shared_research_context.md) with workers researching independently. Measure repeated work, total cost and mistakes inherited from a common premise.
- [ ] **Suggest the next action or stay quiet.** Extend the [review draft](experiments/consistency_decisions/README.md#check-a-change-without-supplying-a-question) into an [editable follow-up](docs/design/next_action_suggestions.md) that expires when the evidence changes. Compare time saved, interruptions and missed actions against a list of open items.
- [ ] **Build a reusable library of operator decisions in `.orc`.** Find a decision shared by two real workflows, such as when to retry or escalate. Express it once in the [ORC library](docs/lisp_library_reference.md) and use it in both workflows without bespoke Python helpers.

## Older notes

- recent changes might have conflated system architecture / spect - type designs with gap designs. the same design template shouldnt be used for both. review git history and fix if needed
- need a more systematic way of choosing between refactor and feature buiding. maybe a new top level router 
- review / improve the workflow launching skill
- enforce <2000 loc max
- consider posthoc reflection, asking model which files it attended to, which influenced decisions / behavior, etc.
