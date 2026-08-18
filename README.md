# mugen-cmo

A fractional CMO that runs in your terminal and learns your taste.

It interviews you daily for real opinions, drafts X and LinkedIn posts in your
voice from things you actually said, judges every draft against a hard
editorial rubric, and predicts which drafts you'd kill before you even read
them. It never posts anything. You stay the editor; it does everything else.

The code is the same for everyone. What makes the output yours is the brain:
a folder of plain markdown files holding your facts, your voice, and your
recorded verdicts. The tool ships with a demo founder installed so it works
the minute you install it.

![mugen-cmo dashboard: knowledge base growth, replies per day vs target, impressions, taste sim verdicts and hit rate](https://raw.githubusercontent.com/mugen-00/mugen-cmo/master/assets/dashboard.png)

*`mugen-cmo dashboard` on the author's own brain after a month: 1,163 insights, 139 recorded verdicts, all generated locally from local data.*

## Install

```
pip install mugen-cmo        # or: uv tool install mugen-cmo / pipx install mugen-cmo
mugen-cmo home               # creates ~/.mugen-cmo with the demo founder, prints the path
```

Put your Anthropic API key in `~/.mugen-cmo/.env` (`ANTHROPIC_API_KEY=sk-ant-...`;
`.env.example` is already there). Get one at https://console.anthropic.com.
Every model call runs on your key, from your machine. A typical draft or
review costs a few cents; there is no server, no account, and no telemetry.

Want the brain somewhere else? Set `MUGEN_CMO_HOME=/path/to/dir`, or run the
commands from inside any directory that already holds a `knowledge/` folder.

Hacking on the engine itself:

```
git clone https://github.com/mugen-00/mugen-cmo.git
cd mugen-cmo
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
cp .env.example .env
```

From a checkout, the checkout is the workspace.

## First five minutes

```
cd "$(mugen-cmo home)"
mugen-cmo review knowledge/style-examples/linkedin/med-long.md   # watch the editor judge
mugen-cmo taste predict <any draft.md>                           # watch the taste sim call it
mugen-cmo chat                                                   # talk strategy with the CMO
mugen-cmo init                                                   # replace the demo brain with yours
```

Everything works out of the box on the demo founder (a fictional solo founder
named Alex Rivera). `init` asks you ten questions and rewrites the brain files
with your answers; no API key needed for that step.

## The taste engine

Most content tools optimize for "good". This one optimizes for *what you would
ship*. `taste predict` guesses the verdict you'd give a draft (KEEP / EDIT /
KILL); `taste record` logs the verdict you actually gave. Every recorded call
becomes a labeled example in your corpus, and `taste score` shows the hit rate
climbing as the sim converges on your taste.

```
mugen-cmo taste predict drafts/x/pov-2026-07-20.md
mugen-cmo taste record <id> --verdict kill --reason "guru-generic closer"
mugen-cmo taste score
```

With zero recorded verdicts it predicts from the base rules in
`knowledge/mugen-taste.md` and says so. Record about ten real calls and it
starts sounding like you. Your verdict history lives in
`data/taste_ledger.jsonl`, is gitignored, and never leaves your machine.

## What else is in the box

| Command | What it does |
|---|---|
| `chat` | Interactive strategy session with the CMO agent |
| `interview` | Daily founder POV capture; your answers become writer material |
| `pov-draft` | Turns your best answer of the day into an X post draft |
| `kill-draft` | Turns a logged build receipt into a LinkedIn post draft |
| `replies` | Drafts X replies to accounts your buyers read |
| `review` | Judges any draft against the editorial rubric (APPROVE/REVISE/REJECT) |
| `metrics` | Imports your X analytics CSVs and learns what works on YOUR account |
| `dashboard` | One-page local HTML dashboard: KB growth, reply volume vs target, top posts, taste hit rate. No API calls, nothing leaves your machine |
| `ingest` / `ingest-competitor` | Feeds market intel and competitor teardowns into the knowledge base |
| `digest` / `simulate` / `evaluate` | Weekly synthesis, strategic simulations, self-evaluation |
| `telegram` | Runs the whole loop through a Telegram bot instead of the terminal |

Drafts land in `drafts/`. Nothing is ever posted anywhere by the tool, by
design: it has no access to your accounts.

## The brain

```
knowledge/canonical-facts.md              the only facts drafts may claim about you
knowledge/mugen-taste.md                  your taste rules + learned verdicts
knowledge/style-examples/linkedin/        structure templates for the LinkedIn writer
prompts/cmo_rubric.md                     the editorial rubric every draft is judged by
prompts/style_guide.md                    the house style rules (the AI-tell blacklist)
```

All plain markdown. Edit freely; the files are the product. The editor treats
`canonical-facts.md` as a hard boundary, so the writers cannot invent
biography, clients, or numbers you don't have.

## Optional pieces

- **Telegram**: `pip install -e ".[telegram]"`, set `TELEGRAM_BOT_TOKEN`, run
  `mugen-cmo telegram`. The daily interview can then run over chat.
- **Voice memos**: `pip install -e ".[voice]"` for local whisper transcription
  of spoken interview answers.
- **Video**: `video plan` outputs full scripts and shot lists in dry-run mode
  with no extra keys.

Paths are configurable through environment variables (see `cmo/config.py`);
data lives in `data/`, which is gitignored apart from the demo seeds.

## FAQ

### What does mugen-cmo cost?

Nothing. It is MIT licensed and open source. You pay only your own Anthropic
API usage; a typical draft or review costs a few cents, and there is no
server, account, or subscription.

### Who is it for?

Solo founders and small teams who post on X and LinkedIn and want a marketing
team that learns their voice and taste instead of a generic content generator.

### Does it post for me?

No, by design. It has no access to your accounts. Every draft waits for your
verdict; you are always the editor.

### Is mugen-cmo related to other "Mugen" products?

No. It is an independent open-source project by
[@joseph_mugen](https://x.com/joseph_mugen). It is not related to Honda's
Mugen brand, the M.U.G.E.N game engine, Mugen Finance, or Dentsu's "∞AI
(Mugen AI)" platform.

### Can I pay someone to set it up with my taste?

Yes. The author installs it, runs the taste interview with you, and tunes the
rubric and canonical facts to your account, so the first drafts come out in
your voice instead of the demo founder's. Small number of slots at a time.
DM [@joseph_mugen](https://x.com/joseph_mugen) on X or open a GitHub issue
titled "setup" and you'll get a reply with scope and price.

### Can I try part of it without installing anything?

Yes. [killmydraft.com](https://killmydraft.com) is the editor agent running
live: paste a draft, get a ship-it-or-kill-it verdict. The project site is
[mugencmo.com](https://mugencmo.com).

## License

MIT
