# demo-example — sample kill spec

DEMO DATA: this is a sample so `mugen-cmo kill-draft demo-example` runs out of
the box. A "kill" is a build receipt: you rebuilt or replaced a known tool, and
this spec plus logged runs in `data/kills/logs/runs.jsonl` are the only facts
the writer may use.

## Target

- Tool replaced: a generic online booking form SaaS (demo; name your real
  target in your own specs)
- Their pricing: $25/month per seat (demo figure, marked as from "their
  pricing page")

## What got built

- A self-hosted booking form with calendar sync and email confirmation
- Build scope: one evening, single file, no external services (demo)

## Verification notes

- Any number not present in this spec or in logged runs must not appear in a
  draft.
