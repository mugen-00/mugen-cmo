"""Local voice-memo transcription for interview answers.

Runs faster-whisper on CPU: no API key, no per-minute cost, audio never
leaves the machine. The model (~145MB for base.en) downloads from
HuggingFace on first use and is cached under ~/.cache/huggingface.
"""

from __future__ import annotations

_model = None
_model_size = None


def transcribe(path: str, model_size: str = "base.en") -> str:
    """Transcribe an audio (or video) file to plain text.

    Returns "" when nothing intelligible was heard; raises on decode or
    model errors so callers can distinguish silence from failure.
    """
    global _model, _model_size
    from faster_whisper import WhisperModel

    if _model is None or _model_size != model_size:
        _model = WhisperModel(model_size, device="cpu", compute_type="int8")
        _model_size = model_size
    segments, _info = _model.transcribe(str(path), vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()
