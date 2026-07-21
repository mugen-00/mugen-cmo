"""Telegram interview, batch mode: send all questions at once, collect later.

Send: fires the day's questions as separate messages and exits, no waiting.
Collect: sweeps getUpdates for swipe-replies to those messages, matches each
answer to its question via reply_to_message, and saves to founder_pov.

Pending questions and the update offset persist in data/interview_state.json,
so collection works across runs (Telegram retains updates ~24h; a collect
runs automatically before every send, and `mugen-cmo interview --collect`
can be cron'd or run by hand any time).
"""

import json
import os
import tempfile
from datetime import date
from pathlib import Path

import requests

from cmo.config import Settings
from cmo.interview.engine import InterviewEngine, InterviewError

API = "https://api.telegram.org/bot{token}/{method}"
FILE_API = "https://api.telegram.org/file/bot{token}/{path}"


class TelegramInterview:
    def __init__(self, engine: InterviewEngine, settings: Settings):
        self.engine = engine
        self.settings = settings
        self.token = settings.telegram_bot_token
        self.state_path = settings.data_dir / "interview_state.json"

    # --- send ---

    def send_text(self, text: str) -> None:
        """One-off message to his chat (scorecard etc.); no state touched."""
        if not self.token:
            raise InterviewError("TELEGRAM_BOT_TOKEN not set in .env.")
        chat_id = self.settings.telegram_chat_id or self._discover_chat_id()
        if not chat_id:
            raise InterviewError(
                "No TELEGRAM_CHAT_ID set and nobody has messaged the bot yet."
            )
        self._send(chat_id, text)

    def run_send(self, mode: str, count: int) -> str:
        if not self.token:
            raise InterviewError("TELEGRAM_BOT_TOKEN not set in .env.")
        chat_id = self.settings.telegram_chat_id or self._discover_chat_id()
        if not chat_id:
            raise InterviewError(
                "No TELEGRAM_CHAT_ID set and nobody has messaged the bot yet.\n"
                "Send the bot any message on Telegram, then rerun. To pin it "
                "permanently, add TELEGRAM_CHAT_ID=<id> to .env."
            )

        # Sweep any answers to previous questions before sending new ones.
        collected = self._collect(chat_id)

        questions = self.engine.generate_questions(mode=mode, count=count)
        if not questions:
            raise InterviewError("No questions generated. Is today's intel ingested?")

        streak_line = ""
        try:
            from cmo.interview.scorecard import Scorecard

            streak_line = Scorecard(self.settings).intro_line()
        except Exception:
            pass  # streaks are decoration; never block the send
        self._send(
            chat_id,
            f"{mode.capitalize()} interview, {len(questions)} questions. "
            "Swipe-reply to each one to answer, typed or voice memo "
            "(any order, any time). Reply 'skip' to pass on a question, "
            "or '?' on any question or drill to get its context without "
            "being graded." + (f"\n\n{streak_line}" if streak_line else ""),
        )
        state = self._load_state()
        asked = date.today().isoformat()
        for i, q in enumerate(questions, 1):
            q["mode"] = mode
            q["asked"] = asked
            q["num"] = i
            msg = self._send(chat_id, f"{i}/{len(questions)}: {q['question']}")
            state["pending"][str(msg["message_id"])] = q

        open_drills = [
            v.get("task", "") for v in state["pending"].values() if v.get("is_drill")
        ]
        drill = self.engine.generate_drill(mode, questions, avoid=open_drills)
        if drill:
            msg = self._send(
                chat_id,
                f"Bonus drill ({drill['type']}), no AI, phone-typed is fine:\n\n{drill['task']}",
            )
            state["pending"][str(msg["message_id"])] = {**drill, "is_drill": True, "asked": asked}
        self._save_state(state)

        note = f", {collected} earlier answers collected" if collected else ""
        return f"{len(questions)} {mode} questions sent{note}."

    # --- collect ---

    def run_collect(self) -> str:
        if not self.token:
            return "TELEGRAM_BOT_TOKEN not set in .env."
        chat_id = self.settings.telegram_chat_id or self._discover_chat_id()
        if not chat_id:
            return "No chat id known yet, nothing to collect."
        saved = self._collect(chat_id)
        files, drive_saved = self._collect_drive(chat_id)
        pending = len(self._load_state()["pending"])
        drive_note = f" ({drive_saved} from {files} inbox file(s))" if files else ""
        return (
            f"{saved + drive_saved} answers saved to founder_pov{drive_note}, "
            f"{pending} questions still open."
        )

    def _collect(self, chat_id: int) -> int:
        state = self._load_state()
        if not state["pending"]:
            # Still advance the offset so stale chatter doesn't pile up.
            updates = self._api("getUpdates", timeout=0, offset=state["offset"])
            if updates:
                state["offset"] = updates[-1]["update_id"] + 1
                self._save_state(state)
            return 0

        updates = self._api("getUpdates", timeout=0, offset=state["offset"])
        saved = 0
        for u in updates:
            state["offset"] = u["update_id"] + 1
            msg = u.get("message") or {}
            if msg.get("chat", {}).get("id") != chat_id:
                continue
            media = msg.get("voice") or msg.get("audio") or msg.get("video_note")
            if not msg.get("text") and not media:
                continue
            replied_to = (msg.get("reply_to_message") or {}).get("message_id")
            if not replied_to:
                self._send(
                    chat_id,
                    "Couldn't match that to a question. Swipe-reply on the "
                    "question you're answering.",
                )
                continue
            if msg.get("text"):
                answer = msg["text"].strip()
            else:
                answer = self._transcribe_media(media)
                if not answer:
                    self._send(
                        chat_id,
                        "Couldn't transcribe that voice memo; the question is "
                        "still open. Try again or type it.",
                    )
                    continue
                self._send(
                    chat_id,
                    f'Heard: "<i>{self._esc(self._clip(answer))}</i>"',
                    html=True,
                )
            # A reply to an explanation counts as a reply to its question.
            key = state["aliases"].get(str(replied_to), str(replied_to))
            if answer in ("?", "??"):
                q = state["pending"].get(key)
                if q:  # explain, keep the question open
                    explain_msg = self._send(chat_id, self._explain(q))
                    state["aliases"][str(explain_msg["message_id"])] = key
                continue
            q = state["pending"].get(key)
            if q is None:
                self._send(
                    chat_id,
                    "That message isn't an open question (already answered, "
                    "or not a question). Swipe-reply on an open one.",
                )
                continue
            if answer.lower() == "skip":
                state["pending"].pop(key, None)
                # Log the dodge so the weekly scorecard can name it.
                state.setdefault("skipped", []).append({
                    "date": date.today().isoformat(),
                    "topic": q.get("topic") or q.get("type", ""),
                })
                state["skipped"] = state["skipped"][-100:]
                continue
            if q.get("is_drill"):
                verdict = self.engine.grade_drill(q, answer)
                if verdict.upper().startswith("CLARIFY"):
                    # Confusion, not a rep: explain, keep the drill open,
                    # and let a reply to the explanation still count.
                    clarify_msg = self._send(
                        chat_id,
                        f"{self._esc(verdict)}\n\n"
                        "Still open, swipe-reply your rep or 'skip'.",
                    )
                    state["aliases"][str(clarify_msg["message_id"])] = key
                    continue
                state["pending"].pop(key, None)
                self._send(
                    chat_id,
                    f"{self._qa_block(q, answer)}\n\n{self._esc(verdict)}",
                    html=True,
                )
                saved += 1
            else:
                state["pending"].pop(key, None)
                entry_id = self.engine.save_answer(q, answer)
                saved += 1
                try:
                    feedback = self.engine.feedback_answer(q, answer)
                    if feedback:
                        self.engine.attach_feedback(entry_id, feedback)
                        self._send(
                            chat_id,
                            f"{self._qa_block(q, answer)}\n\n{self._esc(feedback)}",
                            html=True,
                        )
                except Exception:
                    pass  # answer is already saved; feedback is best-effort
        self._save_state(state)
        return saved

    def _collect_drive(self, chat_id: int) -> tuple[int, int]:
        """Process long-form audio/video dropped in the Drive inbox.

        Each file is transcribed locally, LLM-matched against the open
        (non-drill) questions, and archived. A file whose matching call
        failed stays in the inbox for the next sweep; Drive holds the
        original either way. Returns (files_processed, answers_saved).
        """
        from cmo.interview.drive_inbox import DriveInbox

        inbox = DriveInbox(self.engine, self.settings)
        files = inbox.ready_files()
        if not files:
            return 0, 0
        state = self._load_state()
        processed = saved = 0
        for path in files:
            transcript = inbox.transcribe(path)
            if not transcript:
                inbox.archive(path, failed=True)
                reason = "decode" if transcript is None else "hear anything in"
                self._send(chat_id, f'Couldn\'t {reason} "{path.name}"; moved to failed/.')
                processed += 1
                continue
            open_qs = {
                k: v for k, v in state["pending"].items() if not v.get("is_drill")
            }
            result = inbox.match(transcript, open_qs)
            if result is None:
                continue  # matching failed; retry on the next sweep
            for match in result["matches"]:
                q = state["pending"].pop(match["id"], None)
                if q is None:
                    continue
                entry_id = self.engine.save_answer(q, match["answer"])
                saved += 1
                feedback = None
                try:
                    feedback = self.engine.feedback_answer(q, match["answer"])
                    if feedback:
                        self.engine.attach_feedback(entry_id, feedback)
                except Exception:
                    pass  # answer already saved; feedback is best-effort
                # One receipt per match: question + answer appear once,
                # with the verdict attached when feedback succeeded.
                body = (
                    f'Heard in "{self._esc(path.name)}":\n\n'
                    f"{self._qa_block(q, match['answer'])}"
                )
                if feedback:
                    body += f"\n\n{self._esc(feedback)}"
                self._send(chat_id, body, html=True)
            leftover = result["leftover"]
            if leftover:
                self.engine.save_answer(
                    {
                        "question": "", "topic": "video drop", "mode": "drive",
                        "asked": date.today().isoformat(), "intel_id": "",
                        "why": f"unprompted take from {path.name}",
                    },
                    leftover,
                )
                saved += 1
                self._send(
                    chat_id,
                    f'Standalone take saved from "{path.name}": '
                    f'"{self._clip(leftover)}"',
                )
            inbox.archive(path)
            processed += 1
        self._save_state(state)
        return processed, saved

    @staticmethod
    def _clip(text: str, limit: int = 900) -> str:
        """Keep Telegram receipts under the message size cap; the KB entry
        holds the full text regardless."""
        return text if len(text) <= limit else text[:limit] + "..."

    @staticmethod
    def _esc(text: str) -> str:
        """Escape for Telegram HTML parse mode."""
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def _qa_block(self, q: dict, answer: str) -> str:
        """Header for rating receipts: numbered question in bold, his answer
        in italics, so the verdict below always shows what it's judging."""
        text = q.get("question") or q.get("task", "")
        if q.get("is_drill"):
            label = "Drill: "
        elif q.get("num"):
            label = f"Q{q['num']}: "
        else:
            label = ""
        return (
            f"<b>{self._esc(label + text)}</b>\n\n"
            f"<i>{self._esc(self._clip(answer))}</i>"
        )

    def _transcribe_media(self, media: dict) -> str:
        """Download a voice/audio/video-note reply and transcribe it locally.

        Returns "" on any failure; the caller keeps the question open and
        tells him to retry, so a bad download or decode never eats an answer.
        """
        tmp_path = None
        try:
            f = self._api("getFile", file_id=media["file_id"])
            url = FILE_API.format(token=self.token, path=f["file_path"])
            resp = requests.get(url, timeout=60)
            resp.raise_for_status()
            suffix = Path(f["file_path"]).suffix or ".oga"
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(resp.content)
                tmp_path = tmp.name
            from cmo.interview.transcribe import transcribe

            return transcribe(tmp_path, self.settings.whisper_model)
        except Exception:
            return ""
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    def _explain(self, q: dict) -> str:
        """Context behind a question or drill: what it wants and where it came from."""
        if q.get("is_drill"):
            return (
                f"Drill type: {q.get('type') or 'copywriting'} "
                f"({q.get('mode', '')} rotation).\n\n"
                f"The task again:\n{q.get('task', '')}\n\n"
                "One deliverable, raw, no AI, phone-typed is fine.\n\n"
                "Still open, swipe-reply your rep or 'skip'."
            )
        lines = [f"Why this question: {q.get('why') or 'no rationale recorded'}"]
        intel_id = q.get("intel_id")
        if intel_id:
            row = self.engine.kb.db.execute(
                "SELECT insight, context, evidence FROM knowledge WHERE id = ?", (intel_id,)
            ).fetchone()
            if row:
                lines.append(f"\nThe intel behind it:\n{row['insight']}")
                if row["context"]:
                    lines.append(f"\nContext: {row['context']}")
        lines.append("\nStill open, swipe-reply your answer or 'skip'.")
        return "\n".join(lines)

    # --- Bot API + state helpers ---

    def _api(self, method: str, **params):
        resp = requests.post(API.format(token=self.token, method=method), json=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method} failed: {data}")
        return data["result"]

    def _send(self, chat_id: int, text: str, html: bool = False) -> dict:
        params = {"chat_id": chat_id, "text": text}
        if html:
            params["parse_mode"] = "HTML"
        return self._api("sendMessage", **params)

    def _discover_chat_id(self) -> int | None:
        """Fall back to the most recent chat that messaged the bot.

        Deliberately ignores the stored offset: discovery must see the
        user's first message even if a prior run already advanced past it.
        """
        updates = self._api("getUpdates", timeout=0)
        for u in reversed(updates):
            msg = u.get("message") or {}
            chat = msg.get("chat", {})
            if chat.get("id"):
                return chat["id"]
        return None

    def _load_state(self) -> dict:
        if self.state_path.exists():
            try:
                state = json.loads(self.state_path.read_text(encoding="utf-8"))
                return {
                    "offset": state.get("offset", 0),
                    "pending": state.get("pending", {}),
                    "aliases": state.get("aliases", {}),
                    "skipped": state.get("skipped", []),
                }
            except (json.JSONDecodeError, OSError):
                pass
        return {"offset": 0, "pending": {}, "aliases": {}, "skipped": []}

    def _save_state(self, state: dict):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
