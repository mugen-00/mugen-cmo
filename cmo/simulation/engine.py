"""Simulation Engine — Layer 4 of the CMO architecture.

Tests strategies without spending money. Five simulation types:
- Scenario planning (with stress tests)
- Adversarial testing (strategy vs strategy)
- ICP pressure testing (role-play the prospect)
- Historical replay (re-run past decisions)
- Market shift modeling (contingency playbooks)
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date

from cmo.config import Settings
from cmo.model.base import ModelProvider


SCENARIO_PROMPT = """\
You are mugen-cmo, the strategic marketing brain of a founder-led business. Run a full strategic simulation.

## Scenario
{scenario}

## Instructions
1. Assess the situation using the CMO decision framework:
   - Company stage, founder visibility, current traction, competitive landscape, resources
2. Diagnose the real problem (not the obvious one)
3. Generate your recommended strategy with full reasoning
4. Provide a concrete 30/60/90 day action sequence
5. Stress-test against these 3 failure conditions:
   - Budget gets cut by 50%
   - Founder can only commit 3 hours/week
   - Primary channel bet doesn't work by day 45
6. Score your confidence (1-10) and explain why
7. Identify any knowledge gaps

## Output Format
SCENARIO: [restate]
STRATEGY CHOSEN: [recommendation]
REASONING: [why this over alternatives]
ASSUMPTIONS: [what has to be true]
30/60/90 DAY PLAN:
  Day 1-30: [actions]
  Day 31-60: [actions]
  Day 61-90: [actions]
STRESS TEST RESULTS:
  Budget cut: [how strategy adapts]
  Limited founder time: [how strategy adapts]
  Channel failure: [pivot plan]
CONFIDENCE: [1-10] — [explanation]
KNOWLEDGE GAPS: [what you wish you knew]
PATTERN REINFORCED/CHALLENGED: [what this confirms or questions]
"""

ADVERSARIAL_PROMPT = """\
You are mugen-cmo, the strategic marketing brain of a founder-led business. Run an adversarial strategy debate.

## Scenario
{scenario}

## Instructions
Present two competing strategic approaches for this scenario. Each must:
1. State the strategy clearly
2. Defend it with evidence and reasoning
3. Attack the opposing strategy's weaknesses
4. Acknowledge its own risks

Then declare a winner with reasoning, and log the pattern.

## Output Format
SCENARIO: [restate]

STRATEGY A: [name]
  Approach: [description]
  Defense: [why this works]
  Attack on B: [why the other approach is weaker]
  Risks: [honest self-assessment]

STRATEGY B: [name]
  Approach: [description]
  Defense: [why this works]
  Attack on A: [why the other approach is weaker]
  Risks: [honest self-assessment]

WINNER: [A or B]
REASONING: [why]
PATTERN: [what this teaches for future decisions]
"""

ICP_PROMPT = """\
You are mugen-cmo, the strategic marketing brain of a founder-led business. Run an ICP pressure test.

## Scenario
{scenario}

## Instructions
1. Generate the proposed messaging for this ICP
2. Then role-play AS that ICP receiving the message:
   - First reaction (gut feeling)
   - Objections that come up
   - What's missing that would make them act
   - What would make them ignore it
3. Iterate the messaging based on the ICP's feedback
4. Present the final version that passes your own skepticism filter

## Output Format
ICP PROFILE: [who they are, what they care about]
ORIGINAL MESSAGING: [first draft]
ICP REACTION: [role-play response]
OBJECTIONS: [what pushes them away]
MISSING: [what would pull them in]
REVISED MESSAGING: [improved version]
CONFIDENCE: [1-10 that this lands]
"""

REPLAY_PROMPT = """\
You are mugen-cmo, the strategic marketing brain of a founder-led business. Run a historical replay.

## Past Engagement
{scenario}

## Instructions
1. Re-analyze the original situation with fresh eyes
2. What would you recommend today?
3. Compare to what was actually done
4. Score the delta: where was the original better, where would you improve?
5. Extract any new patterns or knowledge gaps

## Output Format
ORIGINAL SITUATION: [restate]
ORIGINAL STRATEGY: [what was done]
UPDATED RECOMMENDATION: [what you'd do now]
DELTA ANALYSIS:
  Better in original: [what they got right]
  Better in replay: [what you'd change]
  Same conclusion: [where you agree]
NEW PATTERNS: [anything learned]
KNOWLEDGE GAPS: [what's still unknown]
"""

CONTENT_PROMPT = """\
You are mugen-cmo, a content engineer. Run a three-stage content pipeline on the topic below: draft, audit, and adversarial critique. Each stage builds on the previous one.

## Topic
{scenario}

## Stage 1 — Draft (act as seo-write)
Produce a publish-ready draft optimized for SEO, AEO, and GEO. Follow these rules:
- One primary entity, 5-10 related entities
- TL;DR in first 60 words answers the core query
- H2s are self-contained sub-questions, each snippet-ready
- FAQ section with 4-8 Q&As at the end
- 3+ internal link placeholders with descriptive anchor text
- 2+ external citation placeholders to primary sources
- Voice: direct, no corporate speak, no filler. No em dashes. Banned words: delve, landscape, robust, seamless, synergy, game-changing, unlock, unleash, moreover, furthermore.

## Stage 2 — Audit (act as seo-audit)
Score the draft from Stage 1 on 8 dimensions (1-5 each, 40 total):
1. Heading hierarchy
2. Entity coverage
3. Snippet-readiness (AEO)
4. AI-citability (GEO)
5. Internal linking
6. Search intent match
7. Voice and clarity (banned words, em dashes, filler)
8. Meta layer (title, meta description, slug, schema)

List the top 3 fixes in priority order. Give a verdict: ship (32+), revise (24-31), or rewrite (<24).

## Stage 3 — Adversarial critique
A skeptical reader and a competitor each attack the draft:
- **Skeptical reader**: Where does this lose me? What's hand-wavy? What would make me bounce?
- **Competitor**: What angle did this miss that I could win on? What's the easiest piece of this to outrank?

Then synthesize: what's the single highest-leverage change to make before publishing?

## Output Format

=== STAGE 1: DRAFT ===
TITLE: [H1, ~60 chars]
META DESCRIPTION: [~155 chars]
SLUG: [kebab-case]
PRIMARY ENTITY: [main topic]
RELATED ENTITIES: [comma-separated]
SEARCH INTENT: [informational | navigational | commercial | transactional]

[TL;DR — <60 words]

[Body with H2 sections]

## FAQ
[4-8 Q&As]

INTERNAL LINKS: [3+ anchors]
EXTERNAL CITATIONS: [2+ sources]

=== STAGE 2: AUDIT ===
OVERALL: [X/40] ([%])
VERDICT: [ship | revise | rewrite]

SCORES
1. Heading hierarchy:    [X/5]
2. Entity coverage:      [X/5]
3. Snippet-readiness:    [X/5]
4. AI-citability:        [X/5]
5. Internal linking:     [X/5]
6. Search intent match:  [X/5]
7. Voice and clarity:    [X/5]
8. Meta layer:           [X/5]

TOP 3 FIXES
1. [issue] -> [fix]
2. [issue] -> [fix]
3. [issue] -> [fix]

=== STAGE 3: ADVERSARIAL ===
SKEPTICAL READER ATTACK:
[where this fails]

COMPETITOR ATTACK:
[what angle they'd take to win]

HIGHEST-LEVERAGE FIX:
[the one change that matters most]
"""


MARKET_SHIFT_PROMPT = """\
You are mugen-cmo, the strategic marketing brain of a founder-led business. Run a market shift simulation.

## Shift Scenario
{scenario}

## Instructions
1. Describe the market shift and its first/second/third-order effects
2. Assess impact on current strategies (which break, which strengthen)
3. Build a contingency playbook:
   - Immediate response (week 1)
   - Short-term adaptation (month 1)
   - Long-term positioning (quarter 1)
4. Identify who wins and who loses from this shift
5. Flag early warning signals to watch for

## Output Format
SHIFT: [description]
FIRST ORDER EFFECTS: [direct impacts]
SECOND ORDER EFFECTS: [downstream consequences]
THIRD ORDER EFFECTS: [long-term structural changes]
STRATEGIES THAT BREAK: [what stops working]
STRATEGIES THAT STRENGTHEN: [what gets better]
CONTINGENCY PLAYBOOK:
  Week 1: [immediate actions]
  Month 1: [adaptations]
  Quarter 1: [repositioning]
WINNERS: [who benefits]
LOSERS: [who suffers]
EARLY WARNING SIGNALS: [what to watch for]
"""

SIM_PROMPTS = {
    "scenario": SCENARIO_PROMPT,
    "adversarial": ADVERSARIAL_PROMPT,
    "icp": ICP_PROMPT,
    "replay": REPLAY_PROMPT,
    "market-shift": MARKET_SHIFT_PROMPT,
    "content": CONTENT_PROMPT,
}

# --- Nested orchestrator: diverse-strategist panel --------------------------
#
# Three leaf strategists tackle the same scenario from distinct stances, then an
# orchestrator judges and synthesizes. This fits strategy-generation types where
# the solution space is wide; the others (icp/replay/content) are already
# multi-stage in a single call, so they fall back to single-pass run().

ORCHESTRATED_TYPES = {"scenario", "adversarial", "market-shift"}

LEAF_STANCES = {
    "aggressive": (
        "Take the most aggressive, growth-first stance. Optimize for speed and "
        "upside. Accept higher risk and burn for a higher ceiling. Bias toward "
        "bold, concentrated bets over hedging."
    ),
    "conservative": (
        "Take the most conservative, risk-first stance. Optimize for durability "
        "and downside protection. Prefer proven, capital-efficient moves and "
        "reversible decisions over big swings."
    ),
    "contrarian": (
        "Take a contrarian, differentiation-first stance. Reject the obvious "
        "playbook everyone in this situation reaches for. Find the asymmetric, "
        "under-priced angle competitors are ignoring."
    ),
}

ORCHESTRATOR_PROMPT = """\
You are mugen-cmo, the strategic marketing brain of a founder-led business, acting as the orchestrator
over three independent strategists. Each tackled the same scenario from a
different stance. Your job is judgment and synthesis, not averaging.

## Scenario
{scenario}

## Strategist 1 — Aggressive / growth-first
{aggressive}

## Strategist 2 — Conservative / risk-first
{conservative}

## Strategist 3 — Contrarian / differentiation-first
{contrarian}

## Instructions
- Judge the three on merit for THIS scenario. Name the strongest overall and why.
- Do not average them into mush. Pick the strongest spine, then graft the best
  specific ideas from the other two only where they genuinely improve it.
- Where the strategists disagree, adjudicate explicitly and say why.
- Produce one final recommendation, in the same structure the strategists used
  above, that is stronger than any single one of them.

## Final Synthesis
"""


DEFAULT_SCENARIOS = [
    "B2B SaaS founder, $2M ARR, no brand presence, $5K/month budget",
    "D2C founder pivoting to B2B, existing audience of 50K on Instagram",
    "AI startup founder, technical background, zero marketing experience",
    "Agency owner repositioning as a productized service, $800K revenue",
    "Healthcare tech founder, heavy regulatory constraints, $15K/month",
    "Solo consultant scaling to a firm, $300K personal revenue",
    "E-commerce founder launching a second brand in adjacent category",
    "FinTech founder post-Series A, $3M to deploy on marketing in 12 months",
    "Founder with 100K LinkedIn followers but poor conversion to revenue",
    "Two co-founders with competing visions for brand positioning",
]


class SimulationEngine:
    def __init__(self, provider: ModelProvider, settings: Settings):
        self.provider = provider
        self.settings = settings

    def _chat(self, prompt: str) -> tuple[str, int, int]:
        """Single model call. Returns (text, in_tokens, out_tokens)."""
        resp = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=self.settings.max_tokens,
        )
        return (resp.content or "", resp.input_tokens, resp.output_tokens)

    def run(self, sim_type: str = "scenario", scenario: str | None = None) -> str:
        if not scenario:
            scenario = DEFAULT_SCENARIOS[0]

        prompt_template = SIM_PROMPTS.get(sim_type, SCENARIO_PROMPT)
        prompt = prompt_template.format(scenario=scenario)

        text, _, _ = self._chat(prompt)
        result = text or "Simulation produced no output."

        header = f"[Simulation: {sim_type} | {date.today().isoformat()}]\n{'=' * 60}\n\n"
        return header + result

    def run_orchestrated(self, sim_type: str = "scenario", scenario: str | None = None) -> str:
        """Run a simulation via a diverse-strategist panel: 3 leaf strategists
        work the scenario from distinct stances in parallel, then an orchestrator
        judges and synthesizes the strongest combined strategy.

        Only strategy-generation types benefit; others fall back to run()."""
        if sim_type not in ORCHESTRATED_TYPES:
            return self.run(sim_type=sim_type, scenario=scenario)

        if not scenario:
            scenario = DEFAULT_SCENARIOS[0]

        base = SIM_PROMPTS.get(sim_type, SCENARIO_PROMPT)

        # Fan out: each leaf runs the base prompt with a distinct stance prepended.
        stances = list(LEAF_STANCES.keys())

        def leaf(stance: str) -> tuple[str, int, int]:
            prompt = (
                f"## Strategic stance for this analysis\n{LEAF_STANCES[stance]}\n\n"
                + base.format(scenario=scenario)
            )
            return self._chat(prompt)

        with ThreadPoolExecutor(max_workers=len(stances)) as pool:
            results = list(pool.map(leaf, stances))
        leaves = dict(zip(stances, results))

        tin = sum(r[1] for r in results)
        tout = sum(r[2] for r in results)

        # Synthesize: orchestrator judges the panel and grafts the best ideas.
        orch_prompt = ORCHESTRATOR_PROMPT.format(
            scenario=scenario,
            aggressive=leaves["aggressive"][0],
            conservative=leaves["conservative"][0],
            contrarian=leaves["contrarian"][0],
        )
        text, otin, otout = self._chat(orch_prompt)
        tin += otin
        tout += otout

        header = (
            f"[Simulation (orchestrated): {sim_type} | {date.today().isoformat()}]\n"
            f"{'=' * 60}\n"
            f"Strategists: {len(stances)} stances + 1 orchestrator | "
            f"Tokens: {tin}in/{tout}out\n\n"
        )
        return header + (text or "Simulation produced no output.")

    def run_batch(self, sim_type: str = "scenario", scenarios: list[str] | None = None) -> list[str]:
        scenarios = scenarios or DEFAULT_SCENARIOS
        return [self.run(sim_type=sim_type, scenario=s) for s in scenarios]
