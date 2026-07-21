---
name: seo-write
description: Draft content optimized for SEO, AEO (answer engines / featured snippets), and GEO (AI search engines like Perplexity, ChatGPT Search, Gemini). Use when generating any new content asset — blog post, landing page, product page, FAQ.
created: 2026-05-20
use_count: 0
tags: [content, seo, geo, aeo, drafting]
---

# seo-write

Draft content that ranks in classic search AND gets cited by AI search engines.

## Core principles

**Search intent first.** Identify whether the query is informational, navigational, commercial, or transactional. Match the format to intent — informational queries want explainers and lists; commercial queries want comparisons and proof.

**One primary entity per piece.** Pick the main topic, then map 5-10 related entities that should appear naturally. Entity coverage is how AI engines decide a page is authoritative.

**Snippet-ready structure.** Every section should answer one question and could stand alone as a featured snippet:
- Lead with the answer in the first 1-2 sentences
- Use definition-style openers ("X is...") for AEO
- Keep paragraphs under 4 lines
- Lists, tables, and step-by-steps get cited more often than prose

**AI-citability signals.** AI engines cite pages that are:
- Explicit and self-contained per section (no "as mentioned above")
- Factually dense — concrete numbers, dates, names
- Sourced — link to primary references
- Recently updated (include a `Last updated:` line for time-sensitive topics)

## Required structure

1. **H1** — contains the primary keyword + the entity, written for a human
2. **TL;DR / answer block** — first 60 words answer the core question outright
3. **H2 sections** — each is a self-contained answer to a sub-question (think: "People also ask")
4. **FAQ section** — 4-8 short Q&As at the bottom, schema-markup ready
5. **Internal links** — at least 3 to related assets, with descriptive anchor text (not "click here")
6. **External citations** — at least 2 to primary sources (data, original research, official docs)

## Voice rules (CMO project)

- Direct, no corporate speak, no filler
- Confident but not arrogant
- Specific over abstract
- Never use em dashes (use commas, parentheses, or sentence breaks instead)
- Banned words: delve, landscape, robust, seamless, synergy, game-changing, unlock, unleash, moreover, furthermore

## Output format

```
TITLE: [H1, ~60 chars]
META DESCRIPTION: [~155 chars, includes primary keyword]
SLUG: [kebab-case]
PRIMARY ENTITY: [main topic]
RELATED ENTITIES: [comma-separated, 5-10]
SEARCH INTENT: [informational | navigational | commercial | transactional]

---

[TL;DR — answers the core question in <60 words]

## [H2 sub-question 1]
[Answer, snippet-ready]

## [H2 sub-question 2]
[Answer, snippet-ready]

...

## FAQ
**Q: [question]**
A: [1-3 sentence answer]

(repeat 4-8 times)

---

INTERNAL LINKS: [list of 3+ with anchor text]
EXTERNAL CITATIONS: [list of 2+ primary sources]
```

## Anti-patterns

- Burying the answer below 200 words of preamble
- One giant H2 that covers multiple questions (split it)
- Linking to your homepage as an "internal link" (it should be a related deep asset)
- Skipping the FAQ because "the body already covers it" — the FAQ is what gets snippeted
