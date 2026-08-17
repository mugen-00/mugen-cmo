from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings

from cmo.workspace import resolve_project_root

# See cmo/workspace.py for how this is chosen (env var, source checkout,
# current dir, or ~/.mugen-cmo).
PROJECT_ROOT = resolve_project_root()
load_dotenv(PROJECT_ROOT / ".env")


class Settings(BaseSettings):
    anthropic_api_key: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: int = 0  # your chat with the bot; discovered on first run if unset
    whisper_model: str = "base.en"  # local voice-memo transcription (faster-whisper)

    # Inbox for long-form audio/video answers (Telegram bot downloads cap at
    # 20MB). Point this at any synced folder (Drive, Dropbox) via DRIVE_INBOX_DIR.
    drive_inbox_dir: Path = PROJECT_ROOT / "data" / "inbox"
    drive_min_age_seconds: int = 120  # skip files newer than this; Drive may still be syncing them

    # Video provider secrets (optional until the real backends are wired)
    seedance_api_key: str = ""
    seedance_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    avatar_api_key: str = ""

    # Paths
    project_root: Path = PROJECT_ROOT
    skills_dir: Path = PROJECT_ROOT / "skills"
    data_dir: Path = PROJECT_ROOT / "data"
    db_path: Path = PROJECT_ROOT / "data" / "cmo.db"
    kb_dir: Path = PROJECT_ROOT / "knowledge"
    rubric_path: Path = PROJECT_ROOT / "prompts" / "cmo_rubric.md"
    canonical_facts_path: Path = PROJECT_ROOT / "knowledge" / "canonical-facts.md"
    style_guide_path: Path = PROJECT_ROOT / "prompts" / "style_guide.md"

    # Ingestion: drop daily intel files (intel_YYYY-MM-DD.md) and competitor
    # content here, or point these anywhere via INTEL_DIR / COMPETITOR_DIR.
    intel_dir: Path = PROJECT_ROOT / "data" / "intel"
    competitor_dir: Path = PROJECT_ROOT / "data" / "competitors"

    # Own-post analytics (metrics self-learning): drop X CSV exports here
    analytics_dir: Path = PROJECT_ROOT / "data" / "analytics"

    # Agent
    model_name: str = "claude-fable-5"
    max_tokens: int = 8192
    max_tool_iterations: int = 20

    # Video pipeline
    video_dir: Path = PROJECT_ROOT / "data" / "video"
    video_queue_dir: Path = PROJECT_ROOT / "data" / "video" / "queue"
    # Default platforms a single IP source gets repurposed into
    video_platforms: tuple[str, ...] = ("youtube", "tiktok", "x")
    # "dry_run" plans jobs without calling external APIs; flip to "live" once keys are set
    video_mode: str = "dry_run"
    # Whether finished videos auto-post or wait in the approval queue. Default: never auto-post.
    video_auto_post: bool = False

    # Reply engine (X distribution assist; drafts only, never posts)
    reply_targets_path: Path = PROJECT_ROOT / "data" / "reply_targets.txt"
    x_drafts_dir: Path = PROJECT_ROOT / "drafts" / "x"
    replies_per_target: int = 3

    # Taste sim (predicts the founder's verdict on drafts; learns from their reviews)
    taste_corpus_path: Path = PROJECT_ROOT / "knowledge" / "mugen-taste.md"
    taste_ledger_path: Path = PROJECT_ROOT / "data" / "taste_ledger.jsonl"

    # Kill-draft writer (LinkedIn lane; drafts only, never posts).
    # t100_dir holds build receipts: specs/<name>.md + logs/runs.jsonl.
    t100_dir: Path = PROJECT_ROOT / "data" / "kills"
    linkedin_drafts_dir: Path = PROJECT_ROOT / "drafts" / "linkedin"
    linkedin_style_path: Path = PROJECT_ROOT / "knowledge" / "style-examples" / "linkedin" / "med-long.md"

    model_config = {"env_prefix": "", "extra": "ignore"}


settings = Settings()
