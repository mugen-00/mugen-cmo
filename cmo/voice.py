"""Voice samples — the founder's most recent captured answers, used as register reference.

The interview loop stores everything the founder says verbatim in founder_pov.
Writers get a block of those lines with every prompt so the connective
prose around their quoted takes reads like them typing, not a model writing.
No distillation: raw samples, refreshed automatically as they keep answering.
"""

from cmo.knowledge.base import KnowledgeBase

# Below this, an answer shows no register ("My distribution", "None").
MIN_WORDS = 4
# Long video-split answers get capped; register lives in the first lines.
MAX_CHARS = 240

VOICE_INSTRUCTION = (
    "Write the ENTIRE draft in this register: their rhythm, their word choices, "
    "contractions and all. These lines are register reference, not content; "
    "do not quote or reuse them unless they also appear in your material "
    "above. Platform structure still applies, but every sentence should "
    "read like the person above typed it."
)


def voice_block(kb: KnowledgeBase, limit: int = 10) -> str:
    """Recent founder_pov answers, verbatim, newest first."""
    entries = kb.list_entries(category="founder_pov", limit=40)
    samples = []
    for e in entries:
        text = " ".join(e.insight.split())
        if len(text.split()) < MIN_WORDS:
            continue
        if len(text) > MAX_CHARS:
            text = text[:MAX_CHARS].rsplit(" ", 1)[0] + "..."
        samples.append(text)
        if len(samples) >= limit:
            break
    if not samples:
        return (
            "No captured samples yet. Default to plain, casual, "
            "contraction-heavy phrasing; a founder typing fast."
        )
    return "\n".join(f'- "{s}"' for s in samples)
