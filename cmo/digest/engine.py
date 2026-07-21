"""Weekly Digest Engine — synthesizes KB entries into strategic recommendations.

Reads the past week's knowledge base entries and session history,
generates a strategic summary with pattern detection and action items.

Two synthesis modes:
  - run()              single-pass: one model call does the whole digest
  - run_orchestrated() nested orchestrator: 3 leaf analysts work a distinct
                       lens in parallel, an orchestrator cross-pollinates and
                       synthesizes the final briefing.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from cmo.config import Settings
from cmo.knowledge.base import KnowledgeBase
from cmo.memory.store import MemoryStore
from cmo.model.base import ModelProvider


# Shared output contract — identical across single-pass and orchestrated modes
# so the two can be compared apples-to-apples.
OUTPUT_FORMAT = """\
WEEKLY STRATEGIC DIGEST: {start_date} → {end_date}
==================================================

TOP SIGNALS:
  1. [signal] — Why it matters: [reason]
  2. ...

PATTERNS DETECTED:
  - [pattern and what it implies]

COMPETITIVE MOVES:
  - [what's happening and suggested response]

CONTENT PLAYS:
  - [topic] — Format: [post/thread/article] — Angle: [specific angle]

RECOMMENDED ACTIONS:
  1. [HIGH] [action] — Expected impact: [what changes]
  2. [MED] [action] — Expected impact: [what changes]
  3. [LOW] [action] — Expected impact: [what changes]

IMPROVE NEXT WEEK:
  - KB gaps: [what's missing]
  - Sources to add: [specific sources]
  - Blind spots: [areas with no coverage]

CONFIDENCE: [overall confidence in this digest, with reasoning]
"""


DIGEST_PROMPT = """\
You are mugen-cmo, the strategic marketing brain of a founder-led business. Generate a weekly strategic digest.

## This Week's Intelligence ({start_date} to {end_date})
{kb_entries}

## Session Activity
{session_summary}

## Knowledge Base State
{kb_audit}

## Instructions

Synthesize everything above into a strategic briefing. Think like a CMO reviewing the week:

1. **Signal vs Noise** — What 3-5 signals actually matter this week? Filter out hype.
2. **Pattern Detection** — Any recurring themes across sources? Contradictions? Emerging shifts?
3. **Competitive Landscape** — What are competitors/market doing that demands a response?
4. **Content Opportunities** — Based on trending topics, what should we create or comment on?
5. **Strategic Recommendations** — 2-3 specific actions for this week, ranked by impact.
6. **What to Improve** — Where is the KB thin? What sources are missing? What blind spots exist?

## Output Format

""" + OUTPUT_FORMAT


# --- Nested orchestrator prompts ---------------------------------------------

# Each leaf sees the full intelligence but works one lens, so it can go deep
# without the "too many jobs in one call" degradation a single pass suffers.
_LEAF_INTEL = """\
## This Week's Intelligence ({start_date} to {end_date})
{kb_entries}

## Session Activity
{session_summary}
"""

LEAF_PROMPTS = {
    "signals": _LEAF_INTEL + """
## Your Job — Signal Analyst
You are one of three leaf analysts feeding a CMO digest. Separate signal from
noise. Identify the 3-5 signals that genuinely matter this week and exactly why,
grounding each in the evidence it rests on. Ignore hype. Output tight bullets,
no preamble, no formatting beyond a list.
""",
    "patterns": _LEAF_INTEL + """
## Your Job — Pattern & Competitive Analyst
You are one of three leaf analysts feeding a CMO digest. Detect recurring themes
across sources, contradictions, and emerging shifts. Call out any competitor or
market move that demands a response, and name the response. Output tight bullets,
no preamble.
""",
    "content": _LEAF_INTEL + """
## Your Job — Content & Action Strategist
You are one of three leaf analysts feeding a CMO digest. Surface content plays
(topic + format + angle), candidate strategic actions for this week, and where
the KB is thin (gaps, missing sources, blind spots). Output tight bullets,
no preamble.
""",
}

# Adversarial pass: reads the three lens reports and the KB, and attacks the
# emerging consensus before synthesis. Counters the echo chamber a fan-out of
# leaves over one KB is prone to (they all read the same inputs and converge).
DISCONFIRM_PROMPT = """\
You are the disconfirming analyst on a CMO digest team. Three colleagues each
analyzed this week's intelligence and produced the reports below. Your job is the
opposite of theirs: do not summarize, attack. Break the consensus before it
hardens into a briefing.

## This Week's Intelligence ({start_date} to {end_date})
{kb_entries}

## Knowledge Base State
{kb_audit}

## Colleague Report 1 — Signals
{signals}

## Colleague Report 2 — Patterns & Competitive
{patterns}

## Colleague Report 3 — Content & Actions
{content}

## Your Job — Disconfirm
Be specific and ground every point in the evidence above. Cover:
- CONSENSUS: In one or two lines, what are all three converging on?
- ECHO CHAMBER: Where is that consensus an artifact of what we happened to ingest
  rather than a real market signal? Name the entries or sources doing the heavy
  lifting, and whether the same source or name keeps recurring.
- ONE-SIDED: Where is the KB single-sourced, thin, or missing the other side of
  the trade? What would a smart skeptic say we have no evidence for?
- BLIND SPOTS: What is nobody talking about this week that should be on the radar?
- KILL SHOT: What counter-signal, if true, would make the top recommendation
  wrong, and how would we check it cheaply?
Output tight bullets under those headers. No hedging, no preamble.
"""

ORCHESTRATOR_PROMPT = """\
You are mugen-cmo, the strategic marketing brain of a founder-led business, acting as the orchestrator
over three leaf analysts and a disconfirming analyst. The three studied this
week's intelligence through one lens each; the fourth tried to break their
consensus. Your job is synthesis, not concatenation: cross-pollinate the
findings, drop duplication, reconcile contradictions (and say how), and rank the
recommended actions by real impact.

Take the disconfirming analyst seriously. Address its strongest challenges head
on: drop or downgrade any signal or action it convincingly undercuts, keep only
what survives its scrutiny, and let any unresolved doubt show up honestly in the
CONFIDENCE line rather than being smoothed over.

## Leaf Report 1 — Signals
{signals}

## Leaf Report 2 — Patterns & Competitive
{patterns}

## Leaf Report 3 — Content & Actions
{content}

## Disconfirming Analyst — Challenges to the Consensus
{disconfirm}

## Knowledge Base State
{kb_audit}

## Output Format

""" + OUTPUT_FORMAT


class DigestEngine:
    def __init__(self, provider: ModelProvider, memory: MemoryStore, settings: Settings):
        self.provider = provider
        self.memory = memory
        self.kb = KnowledgeBase(settings)
        self.settings = settings

    def _gather(self, weeks_back: int) -> dict | None:
        """Collect the week's intelligence. Returns the formatted context blocks,
        or None if the KB has nothing for the period."""
        end_date = date.today()
        start_date = end_date - timedelta(days=7 * weeks_back)

        all_entries = self.kb.list_entries(limit=500)
        period_entries = [
            e for e in all_entries
            if e.created_at >= start_date.isoformat()
        ]

        if not period_entries:
            return None

        kb_lines = []
        for e in period_entries:
            kb_lines.append(
                f"- [{e.confidence}] [{e.category}] {e.insight}\n"
                f"  Context: {e.context}\n"
                f"  Evidence: {e.evidence[:200]}"
            )
        kb_entries = "\n".join(kb_lines)

        sessions = self.memory.get_recent_sessions(limit=20)
        period_sessions = [
            s for s in sessions
            if s.started_at >= start_date.isoformat()
        ]
        if period_sessions:
            session_lines = [
                f"- [{s.started_at[:10]}] {s.summary or '(no summary)'}"
                for s in period_sessions
            ]
            session_summary = "\n".join(session_lines)
        else:
            session_summary = "No CMO sessions this period."

        return {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "kb_entries": kb_entries,
            "session_summary": session_summary,
            "kb_audit": self.kb.audit(),
            "n_entries": len(period_entries),
            "n_sessions": len(period_sessions),
        }

    @staticmethod
    def _empty_msg(weeks_back: int) -> str:
        start = (date.today() - timedelta(days=7 * weeks_back)).isoformat()
        return (
            f"No knowledge base entries found for {start} → {date.today()}.\n"
            f"Run 'mugen-cmo ingest' first to populate the KB from intel reports."
        )

    def _chat(self, prompt: str) -> tuple[str, int, int]:
        """Single model call. Returns (text, in_tokens, out_tokens)."""
        resp = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=self.settings.max_tokens,
        )
        return (resp.content or "", resp.input_tokens, resp.output_tokens)

    def run(self, weeks_back: int = 1) -> str:
        """Generate a weekly strategic digest (single-pass)."""
        ctx = self._gather(weeks_back)
        if ctx is None:
            return self._empty_msg(weeks_back)

        prompt = DIGEST_PROMPT.format(**ctx)
        text, tin, tout = self._chat(prompt)

        header = (
            f"[Weekly Digest: {ctx['start_date']} → {ctx['end_date']}]\n"
            f"{'=' * 60}\n"
            f"Entries analyzed: {ctx['n_entries']} | "
            f"Sessions: {ctx['n_sessions']} | "
            f"Tokens: {tin}in/{tout}out\n\n"
        )
        return header + (text or "Digest produced no output.")

    def run_orchestrated(self, weeks_back: int = 1) -> str:
        """Generate a weekly strategic digest via nested orchestrator:
        3 leaf analysts work distinct lenses in parallel, then an orchestrator
        cross-pollinates and synthesizes the final briefing."""
        ctx = self._gather(weeks_back)
        if ctx is None:
            return self._empty_msg(weeks_back)

        intel = {
            "start_date": ctx["start_date"],
            "end_date": ctx["end_date"],
            "kb_entries": ctx["kb_entries"],
            "session_summary": ctx["session_summary"],
        }

        # Fan out: each leaf is an independent network-bound call, so threads
        # give real wall-clock parallelism here.
        leaf_keys = list(LEAF_PROMPTS.keys())
        with ThreadPoolExecutor(max_workers=len(leaf_keys)) as pool:
            results = list(pool.map(
                lambda k: self._chat(LEAF_PROMPTS[k].format(**intel)),
                leaf_keys,
            ))
        leaves = dict(zip(leaf_keys, results))

        tin = sum(r[1] for r in results)
        tout = sum(r[2] for r in results)

        # Adversarial pass: a disconfirming analyst reads the three reports and
        # the KB, then argues against the emerging consensus before synthesis.
        disc_prompt = DISCONFIRM_PROMPT.format(
            start_date=ctx["start_date"],
            end_date=ctx["end_date"],
            kb_entries=ctx["kb_entries"],
            kb_audit=ctx["kb_audit"],
            signals=leaves["signals"][0],
            patterns=leaves["patterns"][0],
            content=leaves["content"][0],
        )
        disc_text, dtin, dtout = self._chat(disc_prompt)
        tin += dtin
        tout += dtout

        # Synthesize: orchestrator cross-pollinates the leaf reports and must
        # answer the disconfirming analyst's challenges.
        orch_prompt = ORCHESTRATOR_PROMPT.format(
            signals=leaves["signals"][0],
            patterns=leaves["patterns"][0],
            content=leaves["content"][0],
            disconfirm=disc_text,
            kb_audit=ctx["kb_audit"],
            start_date=ctx["start_date"],
            end_date=ctx["end_date"],
        )
        text, otin, otout = self._chat(orch_prompt)
        tin += otin
        tout += otout

        header = (
            f"[Weekly Digest (orchestrated): {ctx['start_date']} → {ctx['end_date']}]\n"
            f"{'=' * 60}\n"
            f"Entries analyzed: {ctx['n_entries']} | "
            f"Sessions: {ctx['n_sessions']} | "
            f"Leaves: {len(leaf_keys)} + 1 disconfirm + 1 orchestrator | "
            f"Tokens: {tin}in/{tout}out\n\n"
        )
        return header + (text or "Digest produced no output.")
