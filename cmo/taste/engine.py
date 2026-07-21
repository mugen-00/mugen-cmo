"""Taste Engine — simulates the founder's verdict on a draft before they review it.

Separate from the rubric review: the ReviewEngine judges editorial correctness,
this predicts the call the FOUNDER would make (KEEP / EDIT / KILL) from their
labeled verdict history in knowledge/mugen-taste.md. Every prediction is logged
to data/taste_ledger.jsonl; `taste record` fills in their actual verdict, scores
the prediction, and appends the labeled example back to the corpus so the sim
sharpens with every review they do.
"""

import hashlib
import json
import re
from datetime import date
from pathlib import Path

from cmo.config import Settings
from cmo.model.base import ModelProvider

MAX_DRAFT_CHARS = 20_000

VERDICTS = ("KEEP", "EDIT", "KILL")

PREDICT_PROMPT = """\
You are a simulation of the founder's content taste. You are NOT judging whether
the draft is editorially correct — you are predicting the verdict the FOUNDER
THEMSELVES would give it in review: KEEP (ships as-is), EDIT (they'd keep it but
change something), or KILL (they'd reject it).

## Their taste: rules and labeled verdict history
{corpus}

## Draft under review
Filename: {filename}

<draft>
{draft}
</draft>

## Instructions
Predict their call from the labeled history above, not from general content
advice. If the draft resembles something they killed, predict KILL even if the
draft is competent. If it ships but violates one of their edit patterns, predict
EDIT and say what they'd change. Output EXACTLY three lines:
VERDICT: KEEP or EDIT or KILL
CONFIDENCE: high or medium or low
REASON: <one line, in their blunt casual voice, naming the specific pattern>
"""


def draft_id(text: str) -> str:
    """Stable id for a draft body so predict/record match across paths."""
    normalized = " ".join(text.split()).lower()
    return hashlib.sha256(normalized.encode()).hexdigest()[:12]


class TasteEngine:
    def __init__(self, provider: ModelProvider | None, settings: Settings):
        self.provider = provider
        self.settings = settings
        self.corpus_path = settings.taste_corpus_path
        self.ledger_path = settings.taste_ledger_path

    # -- prediction ---------------------------------------------------------

    def predict(self, path: str | Path) -> str:
        p = Path(path).expanduser()
        if p.is_dir():
            files = sorted(p.glob("*.md"))
            if not files:
                return f"No markdown files found in {p}."
            return "\n\n".join(self.predict_file(f) for f in files)
        return self.predict_file(p)

    def predict_file(self, file_path: Path) -> str:
        draft = file_path.read_text(encoding="utf-8")
        if not draft.strip():
            return f"[{file_path.name}] draft is empty, skipping."
        return self.predict_text(draft, filename=file_path.name)

    def predict_text(self, draft: str, filename: str = "(inline)") -> str:
        if self.provider is None:
            raise RuntimeError("predict needs a model provider")
        draft = draft[:MAX_DRAFT_CHARS]
        did = draft_id(draft)

        pending = self._find_entry(did)
        if pending and pending.get("predicted") and not pending.get("actual"):
            v = pending["predicted"]
            return (
                f"[{filename}] {did} already predicted "
                f"{v['verdict']} ({v['confidence']}): {v['reason']}\n"
                f"Waiting on the founder's verdict — record it with:\n"
                f"  mugen-cmo taste record {did} --verdict <keep|edit|kill>"
            )

        corpus = self._read_corpus()
        resp = self.provider.chat(
            messages=[{"role": "user", "content": PREDICT_PROMPT.format(
                corpus=corpus, filename=filename, draft=draft,
            )}],
            max_tokens=self.settings.max_tokens,
        )
        parsed = self._parse_prediction(resp.content or "")
        if parsed is None:
            return f"[{filename}] prediction failed: no parseable verdict.\n{resp.content}"

        self._append_ledger({
            "id": did,
            "date": date.today().isoformat(),
            "file": filename,
            "excerpt": draft.strip()[:400],
            "predicted": parsed,
            "actual": None,
            "hit": None,
        })
        result = (
            f"[{filename}] {did} predicted {parsed['verdict']} "
            f"({parsed['confidence']}): {parsed['reason']}"
        )
        labels = sum(1 for e in self._read_ledger() if e.get("actual"))
        if labels == 0:
            result += (
                "\n(0 recorded verdicts — predicting from the base rules in "
                "knowledge/mugen-taste.md. Record ~10 of your real calls with "
                "`taste record` and this starts sounding like you.)"
            )
        return result

    # -- recording his actual call ------------------------------------------

    def record(
        self, target: str, verdict: str, reason: str = "", edit: str = "",
    ) -> str:
        """Record the founder's actual verdict. `target` is a ledger id or a
        draft file path. Scores the matching prediction if one is pending, and
        appends the labeled example to the corpus either way."""
        verdict = verdict.upper()
        if verdict not in VERDICTS:
            return f"Verdict must be one of {', '.join(VERDICTS).lower()}."

        p = Path(target).expanduser()
        if p.is_file():
            did = draft_id(p.read_text(encoding="utf-8")[:MAX_DRAFT_CHARS])
            excerpt = p.read_text(encoding="utf-8").strip()[:400]
        else:
            did, excerpt = target, ""

        entry = self._find_entry(did)
        lines = []
        if entry and entry.get("predicted") and not entry.get("actual"):
            entry["actual"] = {"verdict": verdict, "reason": reason}
            entry["hit"] = entry["predicted"]["verdict"] == verdict
            self._rewrite_entry(entry)
            excerpt = excerpt or entry.get("excerpt", "")
            outcome = "HIT" if entry["hit"] else "MISS"
            lines.append(
                f"{did}: predicted {entry['predicted']['verdict']}, "
                f"they said {verdict} — {outcome}"
            )
        elif entry and entry.get("actual"):
            return f"{did} already has a recorded verdict ({entry['actual']['verdict']})."
        else:
            if not excerpt:
                return (
                    f"No pending prediction for '{target}' and it isn't a file. "
                    "Pass the draft path to record a label without a prediction."
                )
            self._append_ledger({
                "id": did,
                "date": date.today().isoformat(),
                "file": p.name,
                "excerpt": excerpt,
                "predicted": None,
                "actual": {"verdict": verdict, "reason": reason},
                "hit": None,
            })
            lines.append(f"{did}: labeled {verdict} (no prediction to score)")

        self._append_corpus_example(verdict, excerpt, reason, edit)
        lines.append("Example appended to the taste corpus.")
        return "\n".join(lines)

    # -- scoring -------------------------------------------------------------

    def score(self) -> str:
        entries = self._read_ledger()
        scored = [e for e in entries if e.get("hit") is not None]
        pending = [e for e in entries if e.get("predicted") and not e.get("actual")]
        if not entries:
            return "Taste ledger is empty. Run `taste predict` on a draft first."

        lines = [f"[Taste sim scorecard | {date.today().isoformat()}]", "=" * 40]
        if scored:
            hits = sum(1 for e in scored if e["hit"])
            lines.append(f"Hit rate: {hits}/{len(scored)} ({100 * hits // len(scored)}%)")
            for level in ("high", "medium", "low"):
                sub = [e for e in scored if e["predicted"]["confidence"] == level]
                if sub:
                    h = sum(1 for e in sub if e["hit"])
                    lines.append(f"  {level} confidence: {h}/{len(sub)}")
            misses = [e for e in scored if not e["hit"]][-3:]
            if misses:
                lines.append("Recent misses:")
                for e in misses:
                    lines.append(
                        f"  {e['id']}: predicted {e['predicted']['verdict']}, "
                        f"actual {e['actual']['verdict']} — "
                        f"{e['actual'].get('reason') or 'no reason given'}"
                    )
        else:
            lines.append("No scored predictions yet.")
        lines.append(f"Pending the founder's verdict: {len(pending)}")
        labels = sum(1 for e in entries if e.get("actual"))
        lines.append(f"Labeled examples total: {labels}")
        return "\n".join(lines)

    # -- storage -------------------------------------------------------------

    def _read_corpus(self) -> str:
        try:
            return self.corpus_path.read_text(encoding="utf-8")
        except OSError:
            return "No taste corpus found. Predict conservatively: default to EDIT."

    def _append_corpus_example(
        self, verdict: str, excerpt: str, reason: str, edit: str,
    ) -> None:
        if not excerpt:
            return
        first_line = excerpt.strip().splitlines()[0][:160]
        parts = [f'- [{verdict} {date.today().isoformat()}] "{first_line}"']
        if reason:
            parts.append(f"the call: {reason}")
        if edit:
            parts.append(f"the edit: {edit}")
        try:
            existing = self.corpus_path.read_text(encoding="utf-8")
        except OSError:
            existing = "# Mugen Taste\n\n## Learned examples (auto-appended by `mugen-cmo taste record`)\n"
        self.corpus_path.parent.mkdir(parents=True, exist_ok=True)
        self.corpus_path.write_text(
            existing.rstrip("\n") + "\n" + " — ".join(parts) + "\n",
            encoding="utf-8",
        )

    def _read_ledger(self) -> list[dict]:
        try:
            text = self.ledger_path.read_text(encoding="utf-8")
        except OSError:
            return []
        return [json.loads(line) for line in text.splitlines() if line.strip()]

    def _append_ledger(self, entry: dict) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        with self.ledger_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    def _find_entry(self, did: str) -> dict | None:
        for entry in reversed(self._read_ledger()):
            if entry["id"] == did:
                return entry
        return None

    def _rewrite_entry(self, updated: dict) -> None:
        entries = self._read_ledger()
        for i in reversed(range(len(entries))):
            if entries[i]["id"] == updated["id"]:
                entries[i] = updated
                break
        text = "".join(json.dumps(e) + "\n" for e in entries)
        self.ledger_path.write_text(text, encoding="utf-8")

    def _parse_prediction(self, text: str) -> dict | None:
        m = re.search(r"^\s*VERDICT:\s*(KEEP|EDIT|KILL)\s*$", text, re.MULTILINE)
        c = re.search(r"^\s*CONFIDENCE:\s*(high|medium|low)\s*$", text, re.MULTILINE | re.IGNORECASE)
        r = re.search(r"^\s*REASON:\s*(.+)$", text, re.MULTILINE)
        if not m:
            return None
        return {
            "verdict": m.group(1),
            "confidence": c.group(1).lower() if c else "medium",
            "reason": r.group(1).strip() if r else "",
        }
