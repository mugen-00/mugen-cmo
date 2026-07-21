"""Interview Engine — daily founder POV capture (the SERA port, core loop).

Two modes:
- morning: 5 questions driven by today's ingested intel (your take on the news)
- evening: 5 reflection questions (what you built, shipped, learned today)

Answers are stored verbatim in the KB under `founder_pov` so writers pull
real opinions instead of scraped signal. Questions never repeat: existing
POV topics are excluded at selection time.
"""

import json
import re
from datetime import date, datetime, timezone

from cmo.config import Settings
from cmo.knowledge.base import KnowledgeBase
from cmo.model.base import ModelProvider


def founder_positioning(settings: Settings) -> str:
    """The founder's one-line positioning, read from canonical-facts.md.

    Looks for a line starting with "Positioning:" (written by `mugen-cmo init`).
    Falls back to a neutral line so the interview still runs on a fresh install.
    """
    try:
        text = settings.canonical_facts_path.read_text(encoding="utf-8")
    except OSError:
        return "a founder building an audience for what they sell"
    for line in text.splitlines():
        if line.lower().lstrip("- *").startswith("positioning:"):
            raw = line.split(":", 1)[1].strip()
            quoted = re.search(r'"([^"]+)"', raw)
            if quoted:
                return quoted.group(1)
            # Drop a trailing "(seeded ...)" / "(init ...)" verification tag.
            return re.sub(r"\s*\([^)]*\)\s*$", "", raw).strip().strip('"')
    return "a founder building an audience for what they sell"


class InterviewError(RuntimeError):
    """Interview failed to produce/send questions. Must exit nonzero so the
    morning-script stamp isn't written and the fallback timer can retry."""

MORNING_PROMPT = """\
You are mugen-cmo selecting interview questions for the founder of a solo \
business. \
Positioning: "{positioning}"

From today's intel below, pick the {count} items most worth capturing their \
opinion on, and write one question for each.

## Selection criteria, in order
1. Lane fit: directly touches AI agents, marketing, solo founders, or SaaS \
economics. Generic tech news loses.
2. News-peg value: fresh and debatable beats evergreen. His answer should be \
postable this week.
3. POV gap: skip anything whose topic already appears in his captured \
opinions (listed below).
4. A good question invites a strong take, not a summary. Ask what he'd do, \
what everyone gets wrong, what it changes for his clients.

## Question style (hard rules)
- ONE ask per question. Never two questions joined by "and".
- Plain words a friend would text. No marketing jargon (no "whitespace", \
"positioning", "moat", "TAM").
- 25 words max for the question itself. State the needed facts from the \
intel in a short setup first if the question depends on them.
- He answers cold, from the question alone, no googling. The setup must \
carry every fact a good answer depends on: what the thing is, who is behind \
it, where, one-time or ongoing, price if it matters. If the item needs more \
than two setup sentences, pick a different item.
- If he'd have to look something up to answer, the question is bad.
- No em dashes anywhere.

## Today's intel
{intel}

## Topics he has already answered (do not re-ask)
{answered}

## Output
JSON array only, no prose. Each element:
{{"question": "...", "topic": "two-to-four word topic slug", \
"intel_id": "id of the intel entry it came from", \
"why": "one line on why this made the cut"}}

Exactly {count} elements. Questions are one sentence, direct, no preamble.
"""

EVENING_PROMPT = """\
You are mugen-cmo running the end-of-day reflection interview with the \
founder. Positioning: "{positioning}"

Write {count} reflection questions about THEIR day, not the news. The goal is \
personal detail no scrape can produce: what he built, what broke, what a \
conversation revealed, what he changed his mind about. This specificity is \
what separates his content from AI slop.

## Angles to draw from (pick the {count} best fits, vary day to day)
- What he shipped or killed today and what it proved
- A conversation (client, prospect, peer) that surprised him
- Something that broke and what fixing it taught him
- A number from today worth remembering
- An opinion today's work strengthened or weakened
- What he'd tell another solo founder about today

## This morning's answers (follow up on one if it earned it)
{morning_pov}

## Recently asked reflection questions (do not repeat)
{answered}

## Question style (hard rules)
- ONE ask per question. Never two questions joined by "and".
- Plain words a friend would text. 25 words max. No em dashes.

## Output
JSON array only, no prose. Each element:
{{"question": "...", "topic": "two-to-four word topic slug", \
"intel_id": "", "why": "one line on the angle chosen"}}

Exactly {count} elements. Questions are one sentence, direct, no preamble.
"""


MORNING_DRILLS = [
    "hook: one scroll-stopping first sentence (12 words max) for one of today's intel items",
    "two-version: the same claim written twice, one curiosity hook, one direct claim, then pick the winner and say why in 5 words",
    "boring-fact rescue: take the driest stat in today's intel and write one line that makes someone screenshot it",
]

EVENING_DRILLS = [
    "compression: take his morning answer (quoted in the task) and cut it to under 20 words without losing the take",
    "closer: write the LAST line of a post about today's strongest opinion, sharp point or open loop, no engagement bait",
    "deconstruction: quote one strong hook from today's intel items verbatim, have him say in one line why it works, then write his own hook stealing that structure",
]

DRILL_PROMPT = """\
You are mugen-cmo setting a daily copywriting drill for the founder. They \
practice \
raw, no AI help. One drill only.

Today's drill type: {drill_type}

## Material to build the drill from
{material}

## Recent drills, do not repeat
{recent}

## Rules
- The task must be concrete and self-contained: quote any line or stat it \
depends on directly in the task text.
- Name the source of every quoted line inside the task text: his own words \
are "your answer from this morning", scraped signal is "today's intel". \
Never present his own words back to him as intel.
- The task must not repeat a recent drill above or reuse its quoted material.
- One deliverable, writable on a phone in under 5 minutes.
- Plain words, no em dashes, 60 words max for the whole task.

## Output
JSON object only: {{"task": "...", "type": "{drill_name}"}}
"""

GRADE_PROMPT = """\
You are mugen-cmo grading a copywriting drill rep. Judge like an editor who \
wants him better next week, not nicer today.

## The drill
{task}

## His submission
{submission}

## House rules (from the rubric)
- First words must hook; setup openings fail
- Banned: buzzwords, hype words, AI cliches, em dashes, engagement-bait
- Specifics beat abstractions; every word earns its spot

## If he's confused, explain instead of grading
If the submission is not an attempt at the drill (he asks what it means, \
says he doesn't get it, questions where a quoted line came from, or asks \
anything about the task), do NOT score it. Reply with one line starting \
exactly with "CLARIFY: " then a plain-words explanation of what the drill \
wants, answering whatever he asked. Never mock or grade confusion.

## Output format, nothing else
SCORE: n/10
WORKED: one line on the strongest choice he made
CUT: one line on the weakest word/choice and what to do instead
EXAMPLE: rewrite his submission as a 9/10 rep of the same drill, keeping his take and topic; obey the house rules
"""

FEEDBACK_PROMPT = """\
You are mugen-cmo giving quick feedback on the founder's answer to a daily interview \
question. He wants to know if his take holds up, not a pat on the back. His \
answer stays in the KB verbatim either way; this is sparring, not grading.

He answers from his own head, no googling. The only facts he was shown are \
the ones in the question text. The intel below is for YOUR fact-check of the \
question; he never saw it. Never mark his take down for missing a detail \
that is in the intel but not in the question. That is the question's \
failure, not his.

## The question
{question}

## His answer
{answer}

## The intel the question was built from (he did NOT see this; may be empty)
{intel}

Judge two things:
1. His take: judge the reasoning and only the facts he himself asserts. If \
the reasoning has a hole or he's missing the stronger version of his own \
point, say it.
2. The question itself: was it fair? If it was leading, overstated the \
intel, withheld a fact a good answer needed (name the fact), or the intel \
behind it is thin or rumor-level, tell him he may be being misled and why.

## Output format, nothing else, plain words, no em dashes
TAKE: right / off / mixed / unverifiable, then one line why
QUESTION: fair, or one line on how it was leading, overstated, withheld a \
needed fact, or was badly written
"""


class InterviewEngine:
    def __init__(self, provider: ModelProvider, settings: Settings):
        self.provider = provider
        self.settings = settings
        self.kb = KnowledgeBase(settings)

    # --- question generation ---

    def generate_questions(self, mode: str = "morning", count: int = 5) -> list[dict]:
        if mode == "morning":
            prompt = self._morning_prompt(count)
        elif mode == "evening":
            prompt = self._evening_prompt(count)
        else:
            raise ValueError(f"Unknown interview mode: {mode}")
        if prompt is None:
            return []
        resp = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=self.settings.max_tokens,
        )
        questions = self._extract_json(resp.content or "")
        return [q for q in questions if q.get("question")][:count]

    def _morning_prompt(self, count: int) -> str | None:
        today = date.today().isoformat()
        intel = [
            e for e in self.kb.list_entries(category="market_intel", limit=40)
            if e.context.startswith(f"[{today}]")
        ]
        if not intel:
            # Fall back to the freshest intel we have rather than asking nothing.
            intel = self.kb.list_entries(category="market_intel", limit=15)
        if not intel:
            return None
        intel_block = "\n".join(
            f"- id={e.id} :: {e.insight} ({e.context[:300]})" for e in intel
        )
        return MORNING_PROMPT.format(
            positioning=founder_positioning(self.settings),
            count=count,
            intel=intel_block,
            answered=self._answered_topics(),
        )

    def _evening_prompt(self, count: int) -> str:
        today = date.today().isoformat()
        morning = [
            e for e in self.kb.list_entries(category="founder_pov", limit=20)
            if e.context.startswith(f"[{today}]")
        ]
        morning_block = "\n".join(
            f"- Q: {e.applicable_when} / A: {e.insight[:200]}" for e in morning
        ) or "None captured yet today."
        return EVENING_PROMPT.format(
            positioning=founder_positioning(self.settings),
            count=count,
            morning_pov=morning_block,
            answered=self._answered_topics(days_hint=14),
        )

    def _answered_topics(self, days_hint: int = 60) -> str:
        entries = self.kb.list_entries(category="founder_pov", limit=100)
        topics = []
        for e in entries:
            m = re.search(r"topic=([^|]+)", e.context)
            if m:
                topics.append(m.group(1).strip())
        if not topics:
            return "None yet."
        return ", ".join(dict.fromkeys(topics))

    # --- copywriting drills ---

    def generate_drill(
        self, mode: str, questions: list[dict], avoid: list[str] | None = None
    ) -> dict | None:
        """One copywriting exercise per batch; type rotates by weekday.

        `avoid` is extra tasks to not repeat (e.g. drills still open on
        Telegram); recent graded reps are pulled from the KB regardless.
        """
        drills = MORNING_DRILLS if mode == "morning" else EVENING_DRILLS
        drill_type = drills[date.today().toordinal() % len(drills)]
        drill_name = drill_type.split(":", 1)[0]

        questions_block = "\n".join(f"- {q['question']}" for q in questions)
        if mode == "morning":
            material = (
                "Today's interview questions (built from today's intel):\n"
                + questions_block
            )
        else:
            today = date.today().isoformat()
            pov = [
                e for e in self.kb.list_entries(category="founder_pov", limit=20)
                if e.context.startswith(f"[{today}]")
            ]
            if pov:
                material = (
                    "HIS OWN answers from today (his words, not intel):\n"
                    + "\n".join(f"- {e.insight}" for e in pov)
                )
            else:
                material = (
                    "No answers captured today; build the drill from today's "
                    "questions (built from today's intel):\n" + questions_block
                )

        recent = list(dict.fromkeys((avoid or []) + self._recent_drill_tasks()))
        recent_block = "\n".join(f"- {t}" for t in recent[:10]) or "None yet."

        resp = self.provider.chat(
            messages=[{"role": "user", "content": DRILL_PROMPT.format(
                drill_type=drill_type, drill_name=drill_name, material=material,
                recent=recent_block,
            )}],
            max_tokens=self.settings.max_tokens,
        )
        m = re.search(r"\{.*\}", (resp.content or ""), re.DOTALL)
        if not m:
            return None
        try:
            drill = json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
        if not drill.get("task"):
            return None
        return {"task": drill["task"], "type": drill.get("type", drill_name), "mode": mode}

    def _recent_drill_tasks(self, limit: int = 10) -> list[str]:
        """Tasks of the latest graded reps, so the generator doesn't resend
        a drill he already did (it happened twice in one day once)."""
        entries = self.kb.list_entries(category="copy_practice", limit=limit)
        return [e.applicable_when for e in entries if e.applicable_when]

    def grade_drill(self, drill: dict, submission: str) -> str:
        resp = self.provider.chat(
            messages=[{"role": "user", "content": GRADE_PROMPT.format(
                task=drill.get("task", ""), submission=submission,
            )}],
            max_tokens=self.settings.max_tokens,
        )
        verdict = (resp.content or "").strip() or "Grading failed, rep still logged."
        if verdict.upper().startswith("CLARIFY"):
            # A confusion reply, not a rep: nothing saved, caller keeps the
            # drill open so a real attempt can still come in.
            return verdict
        today = date.today().isoformat()
        asked = drill.get("asked") or today
        answered_note = f" | answered={today}" if today != asked else ""
        self.kb.add_entry(
            insight=submission.strip(),
            category="copy_practice",
            context=f"[{asked}] type={drill.get('type', '')} | mode={drill.get('mode', '')}{answered_note}",
            evidence=verdict,
            confidence="medium",
            applicable_when=drill.get("task", ""),
        )
        return verdict

    def feedback_answer(self, question: dict, answer: str) -> str:
        """Sparring feedback on an interview answer: is his take right, and was
        the question fair? Never touches the saved answer."""
        intel = ""
        intel_id = question.get("intel_id")
        if intel_id:
            row = self.kb.db.execute(
                "SELECT insight, context, evidence, confidence FROM knowledge WHERE id = ?",
                (intel_id,),
            ).fetchone()
            if row:
                intel = (
                    f"{row['insight']}\nContext: {row['context']}\n"
                    f"Evidence: {row['evidence']}\nIntel confidence: {row['confidence']}"
                )
        resp = self.provider.chat(
            messages=[{"role": "user", "content": FEEDBACK_PROMPT.format(
                question=question.get("question", ""),
                answer=answer,
                intel=intel or "(none, reflection question)",
            )}],
            max_tokens=self.settings.max_tokens,
        )
        return (resp.content or "").strip()

    # --- answer capture ---

    def save_answer(self, question: dict, answer: str) -> str:
        answer = answer.strip()
        today = date.today().isoformat()
        # Date by when the question was asked, not when the answer got
        # collected, so late-night answers don't straddle into the next day.
        asked = question.get("asked") or today
        answered_note = f" | answered={today}" if today != asked else ""
        return self.kb.add_entry(
            insight=answer,
            category="founder_pov",
            context=f"[{asked}] topic={question.get('topic', '')} | mode={question.get('mode', '')}{answered_note}",
            evidence=f"intel_id={question.get('intel_id', '')} | why={question.get('why', '')}",
            confidence="high",  # it's his own opinion, verbatim
            applicable_when=question.get("question", ""),
        )

    def attach_feedback(self, entry_id: str, feedback: str) -> None:
        """Persist the rater's TAKE/QUESTION verdict on the saved answer.
        Telegram messages vanish; without this the rater can't be audited."""
        self.kb.db.execute(
            "UPDATE knowledge SET evidence = evidence || ?, updated_at = ? WHERE id = ?",
            (
                f"\n\nRATER:\n{feedback.strip()}",
                datetime.now(timezone.utc).isoformat(),
                entry_id,
            ),
        )
        self.kb.db.commit()

    # --- terminal session (also the Telegram gateway's backend later) ---

    def run_terminal(self, mode: str, count: int, dry_run: bool = False) -> str:
        questions = self.generate_questions(mode=mode, count=count)
        if not questions:
            raise InterviewError("No questions generated. Is today's intel ingested?")

        if dry_run:
            lines = [f"[{mode} interview - dry run, nothing saved]\n"]
            for i, q in enumerate(questions, 1):
                lines.append(f"{i}. {q['question']}")
                lines.append(f"   topic: {q.get('topic', '')} | why: {q.get('why', '')}\n")
            return "\n".join(lines)

        saved = 0
        print(f"\n[{mode} interview - {len(questions)} questions, 'skip' to pass, Ctrl+C to stop]\n")
        for i, q in enumerate(questions, 1):
            q["mode"] = mode
            print(f"{i}/{len(questions)}: {q['question']}")
            try:
                answer = input("> ").strip()
            except (KeyboardInterrupt, EOFError):
                print()
                break
            if answer and answer.lower() != "skip":
                self.save_answer(q, answer)
                saved += 1
        return f"\n{saved} answers saved to founder_pov."

    @staticmethod
    def _extract_json(text: str) -> list[dict]:
        text = text.strip()
        if text.startswith("```"):
            text = re.sub(r"^```[a-z]*\n?", "", text)
            text = re.sub(r"\n?```$", "", text)
        m = re.search(r"\[.*\]", text, re.DOTALL)
        if not m:
            return []
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError:
            return []
        return [d for d in data if isinstance(d, dict)]
