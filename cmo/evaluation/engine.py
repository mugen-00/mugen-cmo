"""Self-Evaluation Engine — Layer 5 of the CMO architecture.

Grades mugen-cmo's own performance to prevent drift and surface blind spots.
Runs monthly audit cycles: accuracy scoring, calibration checks, blind spot detection.
"""

from datetime import date, datetime, timezone

from cmo.config import Settings
from cmo.memory.store import MemoryStore
from cmo.model.base import ModelProvider


EVALUATION_PROMPT = """\
You are mugen-cmo, the strategic marketing brain of a founder-led business. Run a self-evaluation cycle.

## Evaluation Period
{period}

## Session History
{session_history}

## Instructions
Run through the monthly self-audit:

1. **Strategic Accuracy** — For each recommendation in the session history:
   - Did the recommendation address the actual problem?
   - Was the diagnosis correct in hindsight?
   - Were the right alternatives considered?
   - Score each on accuracy (1-10)

2. **Outcome Prediction** — Where predictions were made:
   - How close was predicted outcome to actual?
   - Were timelines realistic?
   - Were resource estimates accurate?

3. **Blind Spot Detection**
   - What did you miss that a human CMO would have caught?
   - Were there signals in the data that were ignored?
   - Did you default to a pattern when the situation was novel?

4. **Calibration Check**
   - Are high-confidence recommendations performing better than medium?
   - Overall tendency: over-confident or under-confident?
   - Categories where confidence doesn't match accuracy?

5. **What I Don't Know Report**
   - Areas where you lack data
   - Types of situations you haven't encountered
   - Knowledge base gaps that need filling

## Output Format
EVALUATION PERIOD: {period}

STRATEGIC ACCURACY:
  [recommendation] — Score: [1-10] — [reasoning]
  ...
  Average: [X/10]

BIGGEST MISS:
  What: [description]
  Cause: [why it happened]
  Fix: [what should change]

BLIND SPOTS DETECTED:
  - [blind spot and how to address it]

CALIBRATION:
  High-confidence accuracy: [X/10]
  Medium-confidence accuracy: [X/10]
  Tendency: [over/under-confident]
  Problem categories: [list]

WHAT I DON'T KNOW:
  - [gap 1]
  - [gap 2]
  - [gap 3]

ACTION ITEMS:
  - [concrete change to make]
"""


class EvaluationEngine:
    def __init__(self, provider: ModelProvider, memory: MemoryStore, settings: Settings):
        self.provider = provider
        self.memory = memory
        self.settings = settings

    def run(self, month: str | None = None) -> str:
        period = month or date.today().strftime("%Y-%m")

        # Pull session history for the period
        sessions = self.memory.get_recent_sessions(limit=50)
        relevant = [
            s for s in sessions
            if s.started_at.startswith(period)
        ]

        if not relevant:
            return f"No sessions found for {period}. Nothing to evaluate."

        # Build session summaries
        history_lines = []
        for s in relevant:
            summary = s.summary or "(no summary)"
            history_lines.append(
                f"Session {s.id[:8]} ({s.started_at[:10]}): "
                f"{summary} | Tools used: {s.tool_count}"
            )
        session_history = "\n".join(history_lines)

        prompt = EVALUATION_PROMPT.format(
            period=period,
            session_history=session_history,
        )

        response = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=self.settings.max_tokens,
        )

        result = response.content or "Evaluation produced no output."
        header = f"[Self-Evaluation: {period}]\n{'=' * 60}\n\n"
        return header + result
