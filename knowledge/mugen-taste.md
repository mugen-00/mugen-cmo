# Taste — verdict simulation corpus

The taste sim predicts the verdict the FOUNDER would give a draft (KEEP /
EDIT / KILL), not whether the draft passes the editorial rubric. Rubric review
is correctness; this file is taste. Every verdict recorded with
`mugen-cmo taste record` appends to the Learned examples section, so the sim
sharpens as you review.

The hard rules below are sane defaults. Edit them to match how you actually
judge; delete any that are not you.

## Hard rules (violations get killed on sight)

- no em dashes anywhere, no emojis unless the post genuinely calls for one
- no clean "moral" closers — a neat aphorism at the end reads as AI and dies
- no guru-generic lines that could sit on any motivational account
- no fabricated experience — if the founder didn't live it, it doesn't ship
- no dramatic short-sentence stacking for drama
- hooks: fast and tight, usually leading with a number or a claim
- receipts over theses: a post that only argues loses to a post that shows

## Verdict patterns (labeled history)

*Empty on a fresh install. Record ~10 real verdicts with
`mugen-cmo taste record <id-or-path> --verdict keep|edit|kill --reason "..."`
and the sim starts predicting your calls instead of generic rules.*

## Learned examples (auto-appended by `mugen-cmo taste record`)
