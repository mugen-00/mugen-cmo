"""Video generation backends — the "make pixels" layer of the pipeline.

Two kinds of backend feed the assembler:

- Seedance (ByteDance, via Volcano/BytePlus Ark or a fal.ai/Replicate gateway)
  generates short text/image-to-video clips. This is the b-roll and animated
  IP-scene engine. It produces 5-10s clips, not finished videos.
- An avatar backend (HeyGen / D-ID style) renders a talking-head host segment
  from a script line. This is the continuity/face of the channel.

Both implement the same `VideoBackend` interface so the engine can hand a shot
to whichever backend the shot is tagged for. In `dry_run` mode (the default
until API keys are set) a backend plans the job and returns a ClipJob with
status="planned" without calling anything external — so the whole pipeline runs
end to end today. Flip `video_mode` to "live" once the real calls below are
filled in.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ClipJob:
    """One requested clip. Carries everything the assembler needs later."""

    shot_id: str
    backend: str            # "seedance" | "avatar"
    prompt: str             # visual prompt (seedance) or spoken line (avatar)
    duration_s: float
    status: str = "planned"  # planned | rendered | failed
    asset_path: str | None = None  # filled once rendered
    meta: dict = field(default_factory=dict)


class VideoBackend(ABC):
    name: str = "backend"

    def __init__(self, settings, mode: str = "dry_run"):
        self.settings = settings
        self.mode = mode

    @abstractmethod
    def render(self, shot_id: str, prompt: str, duration_s: float, **meta) -> ClipJob:
        """Turn a single shot into a ClipJob (planned in dry_run, rendered in live)."""

    def _planned(self, shot_id: str, prompt: str, duration_s: float, meta: dict) -> ClipJob:
        return ClipJob(
            shot_id=shot_id,
            backend=self.name,
            prompt=prompt,
            duration_s=duration_s,
            status="planned",
            meta=meta,
        )


class SeedanceBackend(VideoBackend):
    """Short-clip generator for b-roll and animated IP scenes."""

    name = "seedance"

    def render(self, shot_id: str, prompt: str, duration_s: float, **meta) -> ClipJob:
        if self.mode != "live":
            return self._planned(shot_id, prompt, duration_s, meta)

        if not self.settings.seedance_api_key:
            raise RuntimeError(
                "SEEDANCE_API_KEY not set — add it to .env or run in dry_run mode."
            )
        # TODO(live): call Seedance text/image-to-video.
        #   POST {settings.seedance_base_url}/contents/generations/tasks
        #   model="seedance-1-0-pro", prompt=prompt, duration=round(duration_s)
        #   poll the task id until status == "succeeded", download the mp4 to
        #   settings.video_dir, then return a ClipJob(status="rendered",
        #   asset_path=<downloaded path>). Image-to-video: pass the IP reference
        #   frame as the first-frame image.
        raise NotImplementedError("Seedance live render not wired yet (dry_run only).")


class AvatarBackend(VideoBackend):
    """Talking-head host segment from a script line, using an owned avatar."""

    name = "avatar"

    def render(self, shot_id: str, prompt: str, duration_s: float, **meta) -> ClipJob:
        if self.mode != "live":
            return self._planned(shot_id, prompt, duration_s, meta)

        if not self.settings.avatar_api_key:
            raise RuntimeError(
                "AVATAR_API_KEY not set — add it to .env or run in dry_run mode."
            )
        # TODO(live): call the avatar provider (HeyGen/D-ID).
        #   avatar_id comes from meta["avatar_id"]; `prompt` is the spoken line.
        #   Submit the talking-head job, poll until done, download to
        #   settings.video_dir, return ClipJob(status="rendered", asset_path=...).
        raise NotImplementedError("Avatar live render not wired yet (dry_run only).")


BACKENDS = {
    "seedance": SeedanceBackend,
    "avatar": AvatarBackend,
}


def build_backends(settings, mode: str) -> dict[str, VideoBackend]:
    """Instantiate every backend in the chosen mode, keyed by name."""
    return {name: cls(settings, mode=mode) for name, cls in BACKENDS.items()}
