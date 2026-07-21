"""Onboarding — `mugen-cmo init` replaces the demo brain with the real founder.

Ten minutes of questions, no model call, no API key needed. Answers are
written straight into the knowledge files the writers and judges read:
canonical-facts.md, mugen-taste.md, and the LinkedIn style examples.
Everything can be edited by hand afterwards; this just gets a working brain
in place without anyone learning the file formats first.
"""

from datetime import date

import click

from cmo.config import Settings

FACTS_TEMPLATE = """\
# Canonical Facts

The single source of truth for every claim a draft makes about the founder:
bio, offer, numbers, story. The editor rejects any draft that contradicts this
file or states a biographical fact that is not in it. Small and curated on
purpose; if a fact is not worth maintaining here, drafts do not get to use it.

Every fact carries a last-verified date. Anything in the Numbers section is
volatile: re-verify before building a draft on it.

## Identity

- Name: {name}.{handle_line} ({stamp})
- Solo founder unless stated otherwise below. ({stamp})
{background_lines}

## Positioning and offer

- Positioning: "{positioning}" ({stamp})
- Offer: {offer} ({stamp})
- Audience: {audience} ({stamp})
{pricing_line}

## Numbers

{numbers_lines}

## Story beats drafts may use

{story_lines}
"""

STYLE_HEADER = """\
# Med-Long Form — LinkedIn Structure Templates

**Platform: LinkedIn ONLY.** X has its own format and its own voice.

The founder's own posts, used as voice + structure templates when drafting
LinkedIn content. Match the cadence and structure — do not copy text.
"""


def _ask(question: str, default: str = "") -> str:
    return click.prompt(
        question, default=default, show_default=bool(default)
    ).strip()


def run_init(settings: Settings) -> str:
    stamp = f"init {date.today().isoformat()}"
    click.echo(
        "Replacing the demo brain with yours. Ten questions; everything you "
        "answer lands in knowledge/ as plain markdown you can edit later.\n"
    )

    name = _ask("1/10 Your name")
    handle = _ask("2/10 Your X handle (enter to skip)", default="")
    positioning = _ask(
        '3/10 Your positioning in one sentence ("I build X for Y")'
    ).strip('"')
    offer = _ask("4/10 What you sell, in one line (product or service)")
    audience = _ask("5/10 Who buys it, in one line")
    pricing = _ask(
        "6/10 Public pricing, one line (enter if there is none)", default=""
    )
    background = _ask(
        "7/10 2-3 background facts worth using in content, separated by ';'"
    )
    numbers = _ask(
        "8/10 Numbers you are willing to state publicly (customers, MRR...), "
        "separated by ';' (enter for none)", default="",
    )
    story = _ask(
        "9/10 One true story from your work that explains why you built this "
        "(enter to skip)", default="",
    )
    kill_rules = _ask(
        "10/10 Content you would kill on sight, separated by ';' "
        "(enter to keep the default rules only)", default="",
    )

    handle_line = f" X handle @{handle.lstrip('@')}." if handle else ""
    background_lines = "\n".join(
        f"- {b.strip().rstrip('.')}. ({stamp})"
        for b in background.split(";") if b.strip()
    )
    pricing_line = (
        f"- Pricing: {pricing.rstrip('.')}. ({stamp})" if pricing
        else "- There is no public pricing. Drafts never name a price. "
             f"({stamp})"
    )
    numbers_lines = "\n".join(
        f"- {n.strip().rstrip('.')}. Volatile; re-verify. ({stamp})"
        for n in numbers.split(";") if n.strip()
    ) or ("- No public numbers yet. Drafts must not claim customer counts, "
          f"revenue, or growth figures. ({stamp})")
    story_lines = (
        f"- {story.rstrip('.')}. ({stamp})" if story
        else f"- None captured yet; add the good ones here as they happen. ({stamp})"
    )

    settings.canonical_facts_path.parent.mkdir(parents=True, exist_ok=True)
    settings.canonical_facts_path.write_text(FACTS_TEMPLATE.format(
        name=name, handle_line=handle_line, stamp=stamp,
        background_lines=background_lines, positioning=positioning,
        offer=offer, audience=audience, pricing_line=pricing_line,
        numbers_lines=numbers_lines, story_lines=story_lines,
    ), encoding="utf-8")
    written = [str(settings.canonical_facts_path)]

    if kill_rules:
        _append_taste_rules(settings, kill_rules)
        written.append(str(settings.taste_corpus_path))

    if click.confirm(
        "\nPaste 1-3 of your own best LinkedIn posts as style examples? "
        "(opens your editor; the demo examples are used otherwise)",
        default=False,
    ):
        posts = []
        for i in range(3):
            text = click.edit(
                "\n# Paste post text above this line. Save empty to stop.\n"
            )
            text = (text or "").split("\n# Paste post text")[0].strip()
            if not text:
                break
            posts.append(text)
        if posts:
            body = "\n\n---\n\n".join(
                f"## {i + 1}\n\n{p}" for i, p in enumerate(posts)
            )
            settings.linkedin_style_path.parent.mkdir(parents=True, exist_ok=True)
            settings.linkedin_style_path.write_text(
                STYLE_HEADER + "\n---\n\n" + body + "\n", encoding="utf-8",
            )
            written.append(str(settings.linkedin_style_path))

    lines = ["", "Brain installed. Wrote:"]
    lines += [f"  {w}" for w in written]
    lines += [
        "",
        "Next:",
        "  mugen-cmo chat                     talk strategy with your CMO",
        "  mugen-cmo review <draft.md>        judge a draft against the rubric",
        "  mugen-cmo taste predict <draft.md> predict your own verdict on it",
        "",
        "Edit knowledge/*.md any time; the files are the product.",
    ]
    return "\n".join(lines)


def _append_taste_rules(settings: Settings, kill_rules: str) -> None:
    """Add the founder's kill-on-sight rules under Hard rules, keeping the
    defaults and any learned examples already in the file."""
    marker = "## Verdict patterns"
    rules = "".join(
        f"- {r.strip().rstrip('.')}\n" for r in kill_rules.split(";") if r.strip()
    )
    try:
        text = settings.taste_corpus_path.read_text(encoding="utf-8")
    except OSError:
        text = (
            "# Taste — verdict simulation corpus\n\n## Hard rules "
            "(violations get killed on sight)\n\n"
            f"{marker} (labeled history)\n\n"
            "## Learned examples (auto-appended by `mugen-cmo taste record`)\n"
        )
    if marker in text:
        text = text.replace(marker, rules + "\n" + marker, 1)
    else:
        text = text.rstrip("\n") + "\n" + rules
    settings.taste_corpus_path.parent.mkdir(parents=True, exist_ok=True)
    settings.taste_corpus_path.write_text(text, encoding="utf-8")
