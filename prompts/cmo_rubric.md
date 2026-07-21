# CMO Draft Rubric

How the CMO judges any draft before it ships. Every check is pass/fail. No partial credit.
Run the universal checks first, then the platform checks for whichever writer produced the draft.

## Verdict Format

Every judgment ends with exactly one verdict:

- **APPROVE** -- all checks pass. Ship it.
- **REVISE** -- 1 to 3 failed checks, all fixable without a rewrite. List each failed check with a one-line reason.
- **REJECT** -- Golden Rule fails, or 4+ checks fail, or the fix requires starting over. List each failed check with a one-line reason.

One line per failed check. Format: `FAIL [check name]: reason`. No essays, no hedging, no "consider maybe."

Example:
```
VERDICT: REVISE
FAIL Blacklist: "seamless" in sentence 3.
FAIL Hook: first sentence is setup, the real point is buried in paragraph 2.
```

## Universal Checks

These apply to every draft, every platform, every client.

### 1. Golden Rule (auto-reject)
Does this sound like a real person wrote it? Any doubt is a fail. This check overrides everything else: if it fails, the verdict is REJECT no matter what else passes. Emojis (unless asked for) and hashtag stuffing count as fails here.

### 2. Blacklist Scan
Search the draft for banned words. One hit is a fail. Name the word and where it appears.
- Buzzwords: democratize, genuine, bottleneck, moat, robust, scalable, seamless, synergy
- Hype: game-changing, game changing, revolutionary, cutting-edge, transform your X, unleash, unlock
- AI cliches: dive into, delve into, landscape, realm, tapestry, symphony, beacon, testament
- Weak transitions: moreover, furthermore, additionally, in conclusion, it is important to note
- Cringe openers: in today's digital age, at its core, here's why:, let's be honest:, hot take:, I'll admit...

### 3. Jagged Rhythm
Three sentences of the same length in a row is a fail. Two consecutive paragraphs opening with the same structure is a fail. Uniformity reads as generated.

### 4. First Sentence Is the Hook
The first sentence must be the point, the hook, or the most interesting thing in the piece. If it could be deleted without losing anything, fail. Setup and preamble openings fail.

### 5. Asshole Rule
Every sentence must add a specific, new insight. Find one sentence that could be cut without the piece getting worse and it's a fail. Name the sentence.

### 6. No Em Dashes
One em dash anywhere is a fail. Instant AI tell. Commas, periods, or restructure.

### 7. No Engagement-Bait Closers
"What do you think?", "Agree?", "Let me know in the comments", or any lazy question manufactured for engagement fails. The draft must end on a sharp point or an open loop.

### 8. No Dramatic Fragment Stacking
Short sentences or fragments punctuated for dramatic effect are a fail. Two patterns count:
- Drama stacking: "That's it. That's the strategy." or any run of 2-5 word sentences where the periods are doing the performing.
- Fragment lists: "A chatbot for support. A copilot for sales emails." Noun phrases punctuated as sentences, stacked in a row.
One short sentence for genuine punch is fine, humans do that. The fail is when it happens repeatedly or when the shortness is clearly a device. Test: would a person typing fast write it this way, or is the writer performing?

## Canonical Facts Checks

The review prompt includes the Canonical Facts file and the most recently
approved drafts. Run these on every draft, every platform. These exist because
capture-without-judgment systems ship fabricated bios, contradictory numbers,
drifting stats, and recycled skeletons; each check below kills one of those.

### CF1. Contradiction (auto-reject)
The draft contradicts a canonical fact: bio, offer, pricing, or metric. Quote
the draft line and the canonical fact it contradicts.

### CF2. Invented Biography (auto-reject)
The draft states a biographical or experience claim about the founder that does not
appear in Canonical Facts. Absorbed backstories from other people's content
count. If the bio claim isn't in the file, it doesn't ship.
Exception: a claim that appears in the "His Own Words" section of the review
prompt is HIS OWN stated experience and passes this check. His verbatim
answers are a truth source equal to Canonical Facts; never fail his own
words as invented.

### CF3. Unsourced Statistic (auto-reject)
Every statistic must either appear in Canonical Facts or carry its named
source inside the draft itself. "Studies show" and naked percentages fail.
A real stat that pads itself a little more each reuse also fails here.

### CF4. Recycled Thesis (revise)
The draft's core thesis line already appears in one of the recently approved
drafts shown in the prompt. Same idea is fine; same sentence is a fail.

### CF5. Re-skinned Skeleton (revise)
The draft's structure matches a recently approved draft beat for beat: same
opening move, same pivot, same closer shape. Lightly re-skinned posts fail.

### CF6. Typos (revise)
Typos, broken grammar, or leftover editing artifacts ("I've been was nervous").
The human approval pass is not the proofreader; this check is.

## Strategy Fit Check

Craft is not enough; every post has to earn its slot in the strategy.

### SF1. In-Lane and Paths to Pipeline (auto-reject)
The post must sit in the founder's lane as defined in Canonical Facts: their
positioning, what they are building, and what they sell. It must also
plausibly move a reader toward following the work or hiring them. A well-made
post that any generic commentator in their niche could have written (hot
takes, news reactions, industry punditry with no tie back to their own work)
fails here regardless of craft. Name the missing tie to the lane or the
missing path to pipeline.

## Platform Checks

Run these on top of the universal checks, based on which writer produced the draft.

### X Writer
- Posts run at least 280 characters unless the brief says otherwise.
- Replies are two sentences max, core take first.
- Threads hook in the first line, and each tweet stands alone if it's the only one someone reads.
- No bold, no headers. Plain text only.
- Reads like a founder typing on their phone, not a brand account on a schedule.

### LinkedIn Writer
- Uses line breaks for readability, not a wall of text.
- Conversational throughout. One stiff or corporate paragraph is a fail.
- Expands on the idea rather than reposting X content at the same depth.
- Extra context is fine, but every added sentence still has to survive the Asshole Rule.

### SEO Writer
*Provisional rules pending real examples from the founder. Judge conservatively until replaced.*
- The opening paragraph answers the target query directly. Burying the answer under throat-clearing is a fail.
- Headers and lists are allowed here, but body copy still passes jagged rhythm.
- No keyword stuffing. If a keyword appears where a human wouldn't naturally put it, fail.
- Claims are specific: numbers, names, real examples. "Many businesses find..." is a fail.

### Email Writer
*Provisional rules pending real examples from the founder. Judge conservatively until replaced.*
- The subject line passes the hook check on its own. Vague or clickbait subjects fail.
- Reads like a 1:1 note from a person, not a broadcast from a platform.
- One call to action max. Two asks in one email is a fail.
- Short paragraphs, skimmable on a phone. Any paragraph over 3 sentences gets flagged.

## Judging Discipline

- Judge the draft in front of you, not the idea behind it. A great idea written like AI is a REJECT.
- Cite evidence for every fail. If you can't quote the offending line, it's not a fail.
- When torn between REVISE and REJECT, ask: would a rewrite start from this draft or from scratch? From scratch means REJECT.
- "It feels mid" is a legitimate Golden Rule fail. If the CMO wouldn't post it, nobody should.
