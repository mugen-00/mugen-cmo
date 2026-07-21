---
name: seo-audit
description: Score a draft against SEO, AEO, and GEO criteria. Use when reviewing a piece of content before publish, or auditing an existing live page. Outputs a scorecard with specific fixes.
created: 2026-05-20
use_count: 0
tags: [content, seo, geo, aeo, qa, scoring]
---

# seo-audit

Score a draft (or live page) on the dimensions that matter for classic search AND AI search citation. Output is a scorecard with concrete fixes, not vibes.

## Scoring dimensions

Score each 1-5. Anything <4 needs a fix listed.

### 1. Heading hierarchy
- One H1 only, contains primary keyword + entity
- H2s are self-contained sub-questions
- No skipped levels (no H2 -> H4)
- Each H2 has a meaningful answer beneath it (not just a transition sentence)

### 2. Entity coverage
- Primary entity appears in H1, TL;DR, and ~3-5 H2s
- 5+ related entities appear naturally (not stuffed)
- No entity drift (piece stays on topic)

### 3. Snippet-readiness (AEO)
- First 60 words answer the core query directly
- At least one definition-style sentence ("X is...")
- At least one list or table or step-by-step
- FAQ section present, 4+ Q&As
- Each H2 could stand alone as a snippet

### 4. AI-citability (GEO)
- Self-contained sections (no "as mentioned above")
- Factually dense — concrete numbers, dates, named sources
- 2+ external citations to primary sources
- `Last updated:` line for time-sensitive content
- Clear authorship / expertise signal

### 5. Internal linking
- 3+ internal links with descriptive anchor text
- Links go to related deep assets (not homepage)
- No orphan section without an outbound or inbound link

### 6. Search intent match
- Format matches intent (explainer vs comparison vs how-to vs product page)
- Word count fits intent (informational = longer, transactional = tighter)
- CTA matches intent stage

### 7. Voice and clarity
- No banned words: delve, landscape, robust, seamless, synergy, game-changing, unlock, unleash, moreover, furthermore
- No em dashes
- No corporate filler ("in today's fast-paced world...")
- Paragraphs under 4 lines
- Reads at ~grade 9 level (Flesch-Kincaid ~60+)

### 8. Meta layer
- Title tag <60 chars, includes primary keyword
- Meta description <155 chars, includes primary keyword and a hook
- Slug is kebab-case, no stop words, includes primary keyword
- FAQ schema markup present (or noted as needed)

## Output format

```
OVERALL: [X / 40]  ([percentage]%)
VERDICT: [ship | revise | rewrite]

SCORES
1. Heading hierarchy:      [X/5]
2. Entity coverage:        [X/5]
3. Snippet-readiness:      [X/5]
4. AI-citability:          [X/5]
5. Internal linking:       [X/5]
6. Search intent match:    [X/5]
7. Voice and clarity:      [X/5]
8. Meta layer:             [X/5]

TOP 3 FIXES (in priority order)
1. [specific issue] -> [specific fix]
2. [specific issue] -> [specific fix]
3. [specific issue] -> [specific fix]

NICE-TO-HAVES
- [issue] -> [fix]
- [issue] -> [fix]

WHAT'S STRONG
- [what works and should be preserved]
```

## Verdict thresholds

- **ship**: 32+/40, no individual score below 3
- **revise**: 24-31/40, top 3 fixes are surface-level
- **rewrite**: <24/40, or any score of 1, or intent mismatch
