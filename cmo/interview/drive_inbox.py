"""Drive inbox: long-form audio/video answers dropped into a watched folder.

Telegram caps bot downloads at 20MB (roughly a 1-2 minute phone video), so
longer recordings come in through Google Drive instead: record on the phone,
drop the file into the shared CMO-drafts/inbox folder, and the next collect
sweep transcribes it locally, matches the transcript against the open
interview questions (one rambling video can answer several), and archives
the footage as future clip material. Nothing is deleted: processed files
move to archived/<date>/, undecodable ones to failed/.
"""

import json
import re
import shutil
import time
from datetime import date
from pathlib import Path

from cmo.config import Settings
from cmo.interview.engine import InterviewEngine

MEDIA_SUFFIXES = {
    ".mp4", ".mov", ".m4v", ".webm", ".mkv", ".3gp",
    ".m4a", ".mp3", ".wav", ".ogg", ".oga", ".aac", ".flac",
}

MATCH_PROMPT = """\
You are mugen-cmo processing a spoken answer file from the founder.
The transcript below may answer one, several, or none of their open interview
questions.

## Open questions
{questions}

## Transcript
{transcript}

## Rules
- Match a question ONLY when the transcript clearly addresses it. Never
  force a match.
- "answer" is the relevant words lifted from the transcript verbatim
  (filler like "um" may be dropped). Never paraphrase, never add words.
- Each part of the transcript goes to at most one question.
- "leftover" is any remaining standalone opinion worth keeping, verbatim.
  Use "" when the rest is filler, greetings, or already matched.

## Output
JSON object only, no prose:
{{"matches": [{{"id": "<question id>", "answer": "..."}}], "leftover": ""}}
"""


class DriveInbox:
    def __init__(self, engine: InterviewEngine, settings: Settings):
        self.engine = engine
        self.settings = settings
        self.inbox = settings.drive_inbox_dir

    # --- scanning ---

    def ready_files(self) -> list[Path]:
        """Media files old enough that Drive has finished syncing them."""
        if not self.inbox.is_dir():
            return []
        cutoff = time.time() - self.settings.drive_min_age_seconds
        files = []
        for p in sorted(self.inbox.iterdir()):
            if not p.is_file() or p.name.startswith("."):
                continue
            if p.suffix.lower() not in MEDIA_SUFFIXES:
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_size == 0 or st.st_mtime > cutoff:
                continue
            files.append(p)
        return files

    # --- processing steps ---

    def transcribe(self, path: Path) -> str | None:
        """Local whisper transcript; "" means silence, None means failure."""
        try:
            from cmo.interview.transcribe import transcribe

            return transcribe(str(path), self.settings.whisper_model)
        except Exception:
            return None

    def match(self, transcript: str, open_questions: dict) -> dict | None:
        """Split a transcript into per-question verbatim answers.

        Returns {"matches": [{"id", "answer"}], "leftover": str}, or None
        when the model call or parse failed (caller leaves the file for the
        next sweep). With no open questions the whole transcript is leftover.
        """
        if not open_questions:
            return {"matches": [], "leftover": transcript}
        qblock = "\n".join(
            f"- id={mid} :: {q.get('question', '')}"
            for mid, q in open_questions.items()
        )
        try:
            resp = self.engine.provider.chat(
                messages=[{"role": "user", "content": MATCH_PROMPT.format(
                    questions=qblock, transcript=transcript,
                )}],
                max_tokens=self.settings.max_tokens,
            )
        except Exception:
            return None
        m = re.search(r"\{.*\}", resp.content or "", re.DOTALL)
        if not m:
            return None
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
        matches = [
            {"id": str(x.get("id", "")), "answer": (x.get("answer") or "").strip()}
            for x in data.get("matches", [])
            if isinstance(x, dict)
            and str(x.get("id", "")) in open_questions
            and (x.get("answer") or "").strip()
        ]
        return {"matches": matches, "leftover": (data.get("leftover") or "").strip()}

    def archive(self, path: Path, failed: bool = False) -> Path:
        """Move a processed file out of the inbox; the footage is kept as
        future clip material, so nothing is ever deleted here."""
        sub = "failed" if failed else f"archived/{date.today().isoformat()}"
        dest_dir = self.inbox / sub
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / path.name
        n = 1
        while dest.exists():
            dest = dest_dir / f"{path.stem}-{n}{path.suffix}"
            n += 1
        shutil.move(str(path), str(dest))
        return dest
