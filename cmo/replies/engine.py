"""Reply Engine — drafts X replies to target accounts' fresh posts.

Distribution assist, not automation: pulls recent posts from the handles in
data/reply_targets.txt, drafts one reply per post in the founder's voice, runs
the batch through the editor-in-chief, and writes everything to the X drafts
folder for manual posting. It never posts anything itself.
"""

import re
from datetime import date
from pathlib import Path

from cmo.config import Settings
from cmo.model.base import ModelProvider
from cmo.replies import fetcher
from cmo.review.engine import ReviewEngine

DRAFT_PROMPT = """\
You are drafting X replies in the founder's voice. They reply as a founder \
who has actually built the things being discussed, never as a brand account.

## Who the founder is (canonical facts, the only truth you may claim)
{facts}

## Style Guide
{style_guide}

## Hard rules for replies
- Two sentences maximum. Core take in the first sentence.
- No em dashes, no emojis, no hashtags.
- Add something the original post didn't say: a specific experience, a \
sharper frame, a respectful pushback. Never just agree.
- Pick the response style (sharp, supportive, clever, casual, contrarian, \
agreeable, relatable, hype, real) that fits each post.
- If a post gives you nothing to add (pure announcement, giveaway, \
out-of-lane topic), skip it.

## Posts from @{handle}
{posts}

## Output format
For each post, output exactly:

POST <number>
STYLE: <chosen style, or SKIP with a three-word reason>
REPLY: <the reply, or -->

Nothing else. No preamble, no commentary.
"""


class RepliesEngine:
    def __init__(self, provider: ModelProvider, settings: Settings):
        self.provider = provider
        self.settings = settings
        self.style_guide = settings.style_guide_path.read_text(encoding="utf-8")
        try:
            self.facts = settings.canonical_facts_path.read_text(encoding="utf-8")
        except OSError:
            self.facts = "No canonical facts file. Claim nothing about the founder."

    def run(
        self,
        handles: list[str] | None = None,
        limit: int | None = None,
        review: bool = True,
    ) -> str:
        handles = handles or self.load_targets()
        if not handles:
            return (
                f"No targets. Add X handles to {self.settings.reply_targets_path} "
                "(one per line) or pass --handles."
            )
        limit = limit or self.settings.replies_per_target

        fetched = fetcher.fetch_accounts(handles, max_posts=limit)
        sections = []
        all_replies = []
        for handle, posts in fetched.items():
            if not posts:
                sections.append(f"## @{handle}\n\nNo posts fetched (protected, empty, or blocked).")
                continue
            drafts = self._draft_for_handle(handle, posts)
            all_replies.extend(d["reply"] for d in drafts if d["reply"])
            sections.append(self._format_section(handle, posts, drafts))

        if not all_replies:
            return "No replies drafted. " + " ".join(
                f"@{h}: {len(p)} posts." for h, p in fetched.items()
            )

        out_path = self._write_drafts(sections)
        summary = f"{len(all_replies)} replies drafted -> {out_path}"

        if review:
            verdict = self._review_replies(all_replies)
            with out_path.open("a", encoding="utf-8") as f:
                f.write(f"\n\n## Editor verdict\n\n```\n{verdict}\n```\n")
            summary += "\n\n" + verdict
        return summary

    def _review_replies(self, replies: list[str]) -> str:
        """Run only the drafted replies through the editor, not the quoted posts.

        Quoted originals would trip blacklist/rhythm checks for words that
        aren't ours, so the editor judges a replies-only temp file.
        """
        tmp = self.settings.data_dir / "replies_review_tmp.md"
        tmp.write_text(
            "\n\n".join(f"Reply {i + 1}: {r}" for i, r in enumerate(replies)),
            encoding="utf-8",
        )
        try:
            engine = ReviewEngine(self.provider, self.settings)
            return engine.review_file(tmp, platform="x")
        finally:
            tmp.unlink(missing_ok=True)

    def load_targets(self) -> list[str]:
        path = self.settings.reply_targets_path
        if not path.exists():
            return []
        handles = []
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                handles.append(line.lstrip("@"))
        return handles

    def _draft_for_handle(self, handle: str, posts: list[dict]) -> list[dict]:
        numbered = "\n\n".join(
            f"POST {i + 1} ({p.get('date') or 'no date'}):\n{p['text']}"
            for i, p in enumerate(posts)
        )
        prompt = DRAFT_PROMPT.format(
            facts=self.facts, style_guide=self.style_guide,
            handle=handle, posts=numbered,
        )
        resp = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=self.settings.max_tokens,
        )
        return self._parse_drafts(resp.content or "", len(posts))

    @staticmethod
    def _parse_drafts(text: str, n_posts: int) -> list[dict]:
        drafts = [{"style": "", "reply": ""} for _ in range(n_posts)]
        blocks = re.split(r"^POST\s+(\d+)\s*$", text, flags=re.MULTILINE)
        # re.split yields [before, num, block, num, block, ...]
        for num, block in zip(blocks[1::2], blocks[2::2]):
            idx = int(num) - 1
            if not 0 <= idx < n_posts:
                continue
            style = re.search(r"^STYLE:\s*(.+)$", block, re.MULTILINE)
            reply = re.search(r"^REPLY:\s*(.+)$", block, re.MULTILINE | re.DOTALL)
            style_val = style.group(1).strip() if style else ""
            reply_val = reply.group(1).strip() if reply else ""
            if style_val.upper().startswith("SKIP") or reply_val in ("-", "--"):
                drafts[idx] = {"style": style_val, "reply": ""}
            else:
                drafts[idx] = {"style": style_val, "reply": reply_val}
        return drafts

    @staticmethod
    def _format_section(handle: str, posts: list[dict], drafts: list[dict]) -> str:
        lines = [f"## @{handle}"]
        for post, draft in zip(posts, drafts):
            quoted = "\n".join(f"> {ln}" for ln in post["text"].splitlines() if ln.strip())
            lines.append(f"\n{quoted}\n")
            if post.get("url"):
                lines.append(f"{post['url']}\n")
            if draft["reply"]:
                lines.append(f"**Style:** {draft['style']}\n\n**Reply:** {draft['reply']}")
            else:
                lines.append(f"**Skipped:** {draft['style'] or 'nothing to add'}")
        return "\n".join(lines)

    def _write_drafts(self, sections: list[str]) -> Path:
        drafts_dir = self.settings.x_drafts_dir.expanduser()
        drafts_dir.mkdir(parents=True, exist_ok=True)
        today = date.today().isoformat()
        out_path = drafts_dir / f"replies-{today}.md"
        n = 2
        while out_path.exists():
            out_path = drafts_dir / f"replies-{today}-{n}.md"
            n += 1
        body = f"# X reply drafts - {today}\n\n" + "\n\n---\n\n".join(sections) + "\n"
        out_path.write_text(body, encoding="utf-8")
        return out_path
