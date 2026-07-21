"""Video Engine — the repurposing arm of the CMO.

Takes a piece of IP (a web3 character, a lore drop, a brand concept) and produces
a full, queued production package for YouTube, TikTok, and X:

  1. Script        — the CMO brain writes per-platform scripts from the IP
  2. Shot list     — each shot tagged for the seedance or avatar backend
  3. Render plan   — backends turn shots into ClipJobs (planned in dry_run)
  4. Assembly plan — an ffmpeg recipe to stitch clips + avatar + captions
  5. Queue         — the package is written to the approval queue, NOT posted

Posting is deliberately out of scope for v1: nothing leaves the machine. The
package sits in data/video/queue/ for a human yes before anything publishes.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from datetime import date
from pathlib import Path

from cmo.config import Settings
from cmo.model.base import ModelProvider
from cmo.video.providers import build_backends


PLAN_PROMPT = """\
You are mugen-cmo, the strategic marketing brain of a founder-led business, running a short-form video channel built around \
a piece of IP. Turn the IP below into a cross-platform production plan.

## IP Source
{ip}

## Channel format
Default host format: {host_format}. The channel mixes an owned digital avatar \
(the recurring host) with AI-generated b-roll of the IP itself. Avatar segments \
carry narration and continuity; b-roll segments carry visual variety and the IP \
scenes.

## Your job
Produce ONE master concept, then adapt it to each platform: {platforms}.
For every shot, decide which backend renders it:
- "avatar": a talking-head line spoken by the host (use the spoken line as the prompt)
- "seedance": an AI-generated visual clip (use a vivid visual prompt, 5-10s of action)

Keep TikTok/X tight (20-40s, hook in the first 2s). YouTube can run longer (60-180s).

## Voice
Direct, no corporate speak, no filler. No em dashes. Banned words: delve, \
landscape, robust, seamless, synergy, game-changing, unlock, unleash, moreover, \
furthermore.

## Output
Return ONLY a JSON object, no prose around it, in exactly this shape:
{{
  "concept": "one-line master concept",
  "platforms": [
    {{
      "platform": "youtube|tiktok|x",
      "title": "platform-native title",
      "caption": "post caption with hashtags where appropriate",
      "target_seconds": 30,
      "shots": [
        {{"backend": "avatar|seedance", "prompt": "spoken line or visual prompt", "seconds": 5, "captions": "on-screen text"}}
      ]
    }}
  ]
}}
"""


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:60] or "untitled"


def _extract_json(text: str) -> dict:
    """Pull the first JSON object out of a model response, tolerant of fences."""
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    raw = fenced.group(1) if fenced else text
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object found in model output.")
    return json.loads(raw[start : end + 1])


class VideoEngine:
    def __init__(self, provider: ModelProvider, settings: Settings):
        self.provider = provider
        self.settings = settings
        self.mode = settings.video_mode
        self.backends = build_backends(settings, self.mode)

    def plan(self, ip: str, host_format: str = "avatar-fronted") -> str:
        if not ip:
            raise ValueError("Provide an IP source / topic to build from.")

        platforms = ", ".join(self.settings.video_platforms)
        prompt = PLAN_PROMPT.format(
            ip=ip,
            host_format=host_format,
            platforms=platforms,
        )

        response = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=self.settings.max_tokens,
        )
        plan = _extract_json(response.content or "")

        # Render each shot through its backend (planned jobs in dry_run).
        for platform in plan.get("platforms", []):
            for i, shot in enumerate(platform.get("shots", [])):
                backend_name = shot.get("backend", "seedance")
                backend = self.backends.get(backend_name) or self.backends["seedance"]
                shot_id = f"{platform.get('platform', 'x')}-{i:02d}"
                job = backend.render(
                    shot_id=shot_id,
                    prompt=shot.get("prompt", ""),
                    duration_s=float(shot.get("seconds", 5) or 5),
                    captions=shot.get("captions", ""),
                )
                shot["job"] = asdict(job)

        package = self._queue(ip, plan)
        return self._summary(ip, plan, package)

    def _queue(self, ip: str, plan: dict) -> Path:
        """Write the full package to the approval queue. Nothing is posted."""
        slug = _slugify(plan.get("concept") or ip)
        out_dir = Path(self.settings.video_queue_dir) / f"{date.today().isoformat()}_{slug}"
        out_dir.mkdir(parents=True, exist_ok=True)

        package = {
            "ip": ip,
            "created": date.today().isoformat(),
            "mode": self.mode,
            "auto_post": self.settings.video_auto_post,
            "status": "awaiting_approval",
            "plan": plan,
            "assembly": self._assembly_plan(plan),
        }
        (out_dir / "package.json").write_text(json.dumps(package, indent=2))
        return out_dir

    def _assembly_plan(self, plan: dict) -> list[dict]:
        """An ffmpeg recipe per platform: concat shots, burn captions, mux audio."""
        recipes = []
        for platform in plan.get("platforms", []):
            shots = platform.get("shots", [])
            recipes.append({
                "platform": platform.get("platform"),
                "steps": [
                    "render each shot via its backend -> data/video/<shot_id>.mp4",
                    f"concat {len(shots)} shot clips in order",
                    "burn on-screen captions per shot",
                    "mux narration/music track, normalize loudness",
                    "export platform aspect (9:16 tiktok/x, 16:9 youtube)",
                ],
                "total_seconds": sum(float(s.get("seconds", 5) or 5) for s in shots),
            })
        return recipes

    def _summary(self, ip: str, plan: dict, package: Path) -> str:
        lines = [
            f"[Video plan | {date.today().isoformat()} | mode={self.mode}]",
            "=" * 60,
            f"IP: {ip}",
            f"Concept: {plan.get('concept', '(none)')}",
            "",
        ]
        for platform in plan.get("platforms", []):
            shots = platform.get("shots", [])
            n_avatar = sum(1 for s in shots if s.get("backend") == "avatar")
            n_seedance = sum(1 for s in shots if s.get("backend") == "seedance")
            lines.append(f"• {platform.get('platform', '?').upper()}: {platform.get('title', '')}")
            lines.append(
                f"    {len(shots)} shots ({n_avatar} avatar / {n_seedance} seedance), "
                f"~{platform.get('target_seconds', '?')}s"
            )
        lines += [
            "",
            f"Queued for approval -> {package}",
            "Nothing posted. Review package.json, then run the (future) publish step.",
        ]
        return "\n".join(lines)
