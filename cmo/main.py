import click

from cmo.config import settings


def _build_agent():
    """Shared agent setup for all gateways."""
    from cmo.agent.context import ContextBuilder
    from cmo.agent.core import Agent
    from cmo.agent.tool_router import ToolRouter
    from cmo.memory.store import MemoryStore
    from cmo.model.anthropic import AnthropicProvider
    from cmo.skills.engine import SkillEngine
    from cmo.skills.generator import SkillGenerator
    from cmo.tools.file_ops import ListFilesTool, ReadFileTool, WriteFileTool
    from cmo.tools.memory_tool import MemorySearchTool
    from cmo.tools.python_exec import PythonExecTool
    from cmo.tools.shell import ShellTool
    from cmo.tools.skill_tool import LoadSkillTool
    from cmo.tools.web import WebFetchTool

    if not settings.anthropic_api_key:
        raise SystemExit(f"Error: ANTHROPIC_API_KEY not set. Add it to {settings.project_root / '.env'}")

    provider = AnthropicProvider(
        api_key=settings.anthropic_api_key,
        model=settings.model_name,
    )

    memory = MemoryStore(settings.db_path)
    skill_engine = SkillEngine(settings.skills_dir)
    skill_generator = SkillGenerator(settings.skills_dir, provider, skill_engine.registry)
    context_builder = ContextBuilder(skill_engine=skill_engine)

    tool_router = ToolRouter()
    for tool in [
        ShellTool(),
        ReadFileTool(),
        WriteFileTool(),
        ListFilesTool(),
        PythonExecTool(),
        WebFetchTool(),
        MemorySearchTool(memory),
        LoadSkillTool(skill_engine),
    ]:
        tool_router.register(tool)

    agent = Agent(
        provider=provider,
        settings=settings,
        tool_router=tool_router,
        context_builder=context_builder,
        memory_store=memory,
        skill_generator=skill_generator,
    )
    return agent, memory, provider


@click.group()
def cli():
    """mugen-cmo -- Fractional CMO strategic reasoning engine."""
    from cmo.workspace import ensure_workspace

    written = ensure_workspace(settings.project_root)
    if written:
        click.echo(
            f"Set up a fresh workspace at {settings.project_root} with the demo founder "
            f"({len(written)} files). Put ANTHROPIC_API_KEY in {settings.project_root / '.env'} "
            "and run `mugen-cmo init` to make the brain yours.",
            err=True,
        )


@cli.command()
def home():
    """Print the workspace path (brain, prompts, data, drafts live here)."""
    click.echo(str(settings.project_root))


@cli.command()
def init():
    """Replace the demo brain with yours: ten questions, no API key needed.

    Writes your answers into knowledge/canonical-facts.md (and optionally
    your taste rules and LinkedIn style examples). Run this once after
    installing; edit the files by hand any time after.
    """
    from cmo.onboarding import run_init

    click.echo(run_init(settings))


@cli.command()
def chat():
    """Start an interactive CMO strategy session."""
    from cmo.gateway.cli import CLIGateway

    agent, memory, _ = _build_agent()
    gateway = CLIGateway(agent=agent, settings=settings, memory=memory)
    gateway.run()


@cli.command()
def telegram():
    """Start the Telegram bot gateway."""
    from cmo.gateway.telegram import TelegramGateway

    agent, memory, _ = _build_agent()
    gateway = TelegramGateway(agent=agent, settings=settings, memory=memory)
    gateway.run()


@cli.command()
@click.argument("scenario", required=False)
@click.option("--type", "sim_type", type=click.Choice([
    "scenario", "adversarial", "icp", "replay", "market-shift", "content",
]), default="scenario", help="Type of simulation to run")
@click.option("--orchestrated", "-o", is_flag=True,
              help="Use the strategist panel (3 stances + synthesis; "
                   "scenario/adversarial/market-shift only)")
def simulate(scenario, sim_type, orchestrated):
    """Run a strategic simulation.

    Pass a scenario description or use --type to pick a simulation mode.
    """
    from cmo.simulation.engine import SimulationEngine

    _, _, provider = _build_agent()
    engine = SimulationEngine(provider, settings)
    if orchestrated:
        result = engine.run_orchestrated(sim_type=sim_type, scenario=scenario)
    else:
        result = engine.run(sim_type=sim_type, scenario=scenario)
    click.echo(result)


@cli.command()
@click.option("--month", default=None, help="Month to evaluate (YYYY-MM). Defaults to current.")
def evaluate(month):
    """Run a self-evaluation cycle."""
    from cmo.evaluation.engine import EvaluationEngine

    _, memory, provider = _build_agent()
    engine = EvaluationEngine(provider, memory, settings)
    result = engine.run(month=month)
    click.echo(result)


@cli.command()
@click.argument("action", type=click.Choice(["add", "search", "list", "audit"]))
@click.argument("query", required=False)
def kb(action, query):
    """Manage the knowledge base.

    Actions: add, search, list, audit
    """
    from cmo.knowledge.base import KnowledgeBase

    kb_store = KnowledgeBase(settings)
    if action == "add":
        click.echo("Enter knowledge entry (Ctrl+D to finish):")
        text = click.get_text_stream("stdin").read()
        kb_store.add_entry(text)
        click.echo("Entry added.")
    elif action == "search":
        results = kb_store.search(query or "")
        for r in results:
            click.echo(r)
    elif action == "list":
        entries = kb_store.list_entries(category=query)
        for e in entries:
            click.echo(e)
    elif action == "audit":
        report = kb_store.audit()
        click.echo(report)


@cli.command()
@click.option("--date", "target_date", default=None, help="Date to ingest (YYYY-MM-DD). Defaults to today.")
@click.option("--range", "days", default=None, type=int, help="Ingest last N days of intel.")
def ingest(target_date, days):
    """Ingest daily intel into the knowledge base.

    Reads from data/intel/intel_{date}.md and extracts strategic insights.
    """
    from cmo.ingestion.engine import IngestionEngine

    _, _, provider = _build_agent()
    engine = IngestionEngine(provider, settings)

    if days:
        result = engine.ingest_range(days=days)
    else:
        result = engine.ingest_date(target_date=target_date)
    click.echo(result)


@cli.command(name="ingest-competitor")
@click.option("--file", "file_path", default=None, help="Single competitor file to ingest. Defaults to scanning the whole folder.")
def ingest_competitor(file_path):
    """Reverse-engineer competitor content into the knowledge base.

    Reads from data/competitors/*.{md,txt} and extracts transferable
    content patterns under the `competitor_intel` category. Manual trigger only.
    """
    from pathlib import Path

    from cmo.ingestion.competitor import CompetitorIngestionEngine

    _, _, provider = _build_agent()
    engine = CompetitorIngestionEngine(provider, settings)

    if file_path:
        result = engine.ingest_file(Path(file_path).expanduser())
    else:
        result = engine.ingest_dir()
    click.echo(result)


@cli.command()
@click.argument("action", type=click.Choice(["plan"]))
@click.argument("ip", required=False)
@click.option("--host", "host_format", default="avatar-fronted",
              type=click.Choice(["avatar-fronted", "faceless"]),
              help="Channel format: avatar host carries the video, or faceless b-roll only")
def video(action, ip, host_format):
    """Turn a piece of IP into a queued cross-platform video package.

    `video plan "<ip / topic>"` generates per-platform scripts (YouTube, TikTok,
    X), a shot list tagged for the Seedance and avatar backends, and an assembly
    plan, then queues the package for approval. Nothing is posted.
    """
    from cmo.video.engine import VideoEngine

    _, _, provider = _build_agent()
    engine = VideoEngine(provider, settings)
    if action == "plan":
        result = engine.plan(ip=ip, host_format=host_format)
        click.echo(result)


@cli.command()
@click.option("--weeks", default=1, type=int, help="How many weeks back to cover (default: 1)")
@click.option("--orchestrated", "-o", is_flag=True,
              help="Use the nested orchestrator (3 parallel leaf analysts + synthesis)")
def digest(weeks, orchestrated):
    """Generate a weekly strategic digest.

    Synthesizes KB entries into signals, patterns, and action items.
    """
    from cmo.digest.engine import DigestEngine

    _, memory, provider = _build_agent()
    engine = DigestEngine(provider, memory, settings)
    if orchestrated:
        result = engine.run_orchestrated(weeks_back=weeks)
    else:
        result = engine.run(weeks_back=weeks)
    click.echo(result)


@cli.command()
@click.option("--mode", type=click.Choice(["morning", "evening"]), default="morning",
              help="morning: intel-driven questions; evening: reflection questions")
@click.option("--count", default=5, type=int, help="Number of questions (default 5)")
@click.option("--dry-run", is_flag=True, help="Print the questions without asking or saving")
@click.option("--telegram", "via_telegram", is_flag=True,
              help="Send the questions to Telegram (batch; answer by swipe-reply)")
@click.option("--collect", "collect_only", is_flag=True,
              help="Only sweep Telegram for answers to already-sent questions")
def interview(mode, count, dry_run, via_telegram, collect_only):
    """Daily founder POV capture: answer questions, build the founder_pov KB.

    Morning questions come from today's ingested intel, evening questions
    reflect on the day. Answers are stored verbatim under founder_pov and
    feed the writers real opinions instead of scraped signal.
    """
    from cmo.interview.engine import InterviewEngine, InterviewError

    _, _, provider = _build_agent()
    engine = InterviewEngine(provider, settings)
    try:
        if collect_only:
            from cmo.interview.telegram_session import TelegramInterview

            click.echo(TelegramInterview(engine, settings).run_collect())
        elif via_telegram and not dry_run:
            from cmo.interview.telegram_session import TelegramInterview

            click.echo(TelegramInterview(engine, settings).run_send(mode=mode, count=count))
        else:
            click.echo(engine.run_terminal(mode=mode, count=count, dry_run=dry_run))
    except InterviewError as exc:
        raise click.ClickException(str(exc))


@cli.command()
@click.option("--telegram", "via_telegram", is_flag=True,
              help="Send the scorecard to Telegram instead of printing it")
def scorecard(via_telegram):
    """Weekly IV scorecard: POV answers, drill scores + trend, streaks,
    skipped topics. Pure KB arithmetic, no model call."""
    from cmo.interview.scorecard import Scorecard

    card = Scorecard(settings).build()
    if via_telegram:
        from cmo.interview.engine import InterviewError
        from cmo.interview.telegram_session import TelegramInterview

        try:
            TelegramInterview(None, settings).send_text(card)
        except InterviewError as exc:
            raise click.ClickException(str(exc))
        click.echo("Scorecard sent.")
    else:
        click.echo(card)


@cli.command()
@click.argument("action", type=click.Choice(["import", "learn", "report"]))
@click.argument("path", required=False)
def metrics(action, path):
    """Own-post analytics self-learning.

    `metrics import [PATH]` loads X analytics CSV exports (a file or a
    folder; defaults to data/analytics/). `metrics learn` distills what his
    top posts do that his bottom posts don't, judged against his own
    baseline, and stores it where the writers read it. `metrics report`
    prints the numbers.
    """
    from cmo.metrics.engine import MetricsEngine

    if action == "learn":
        _, _, provider = _build_agent()
    else:
        provider = None
    engine = MetricsEngine(provider, settings)
    if action == "import":
        click.echo(engine.import_path(path))
    elif action == "learn":
        click.echo(engine.learn())
    else:
        click.echo(engine.report())


@cli.command("pov-draft")
@click.option("--hours", default=24, type=int,
              help="How far back to look for founder_pov answers (default 24)")
@click.option("--no-review", "pov_no_review", is_flag=True,
              help="Skip the editor-in-chief pass")
def pov_draft(hours, pov_no_review):
    """Turn the day's best interview answer into an X post draft.

    Picks the strongest founder_pov take from the last 24 hours, drafts one
    post in the founder's voice, runs it through the editor, and writes it to
    drafts/x/pov-<date>.md. Nothing is ever posted.
    """
    from cmo.povdraft.engine import PovDraftEngine

    _, _, provider = _build_agent()
    engine = PovDraftEngine(provider, settings)
    click.echo(engine.run(review=not pov_no_review, hours=hours))


@cli.command("kill-draft")
@click.argument("kill")
@click.option("--no-review", "kd_no_review", is_flag=True,
              help="Skip the editor-in-chief pass")
def kill_draft(kill, kd_no_review):
    """Turn a T100 kill into a LinkedIn post draft.

    KILL is the spec name in data/kills/specs (e.g. scheduler-social-clone).
    Seeds the writer with the kill's spec and logged build runs, drafts in
    the news-peg exec voice, runs the editor with canonical-facts checks,
    and writes to drafts/linkedin/kill-<date>-<name>.md. Nothing is
    ever posted.
    """
    from cmo.writer.engine import KillDraftEngine

    _, _, provider = _build_agent()
    engine = KillDraftEngine(provider, settings)
    click.echo(engine.run(kill, review=not kd_no_review))


@cli.command()
@click.option("--handles", default=None,
              help="Comma-separated X handles (overrides data/reply_targets.txt)")
@click.option("--limit", default=None, type=int,
              help="Posts per handle (default: settings.replies_per_target)")
@click.option("--no-review", is_flag=True, help="Skip the editor-in-chief pass")
def replies(handles, limit, no_review):
    """Draft X replies to target accounts' fresh posts.

    Fetches recent posts from the handles in data/reply_targets.txt, drafts
    one reply per post in the founder's voice, runs the batch through the editor,
    and writes everything to drafts/x. Nothing is ever posted.
    """
    from cmo.replies.engine import RepliesEngine

    _, _, provider = _build_agent()
    engine = RepliesEngine(provider, settings)
    handle_list = [h.strip() for h in handles.split(",") if h.strip()] if handles else None
    click.echo(engine.run(handles=handle_list, limit=limit, review=not no_review))


@cli.command()
@click.argument("action", type=click.Choice(["predict", "record", "score"]))
@click.argument("target", required=False)
@click.option("--verdict", type=click.Choice(["keep", "edit", "kill"]),
              help="record: the verdict you actually gave")
@click.option("--reason", default="", help="record: his reason, in his words")
@click.option("--edit", "edit_note", default="",
              help="record: what he changed, when the verdict is edit")
def taste(action, target, verdict, reason, edit_note):
    """Simulate the founder's verdict on drafts and learn from their reviews.

    `taste predict PATH` predicts KEEP/EDIT/KILL on a draft file or folder.
    `taste record TARGET --verdict keep|edit|kill [--reason ..] [--edit ..]`
    logs the actual call (TARGET is the prediction id or the draft path),
    scores the prediction, and appends the example to the taste corpus.
    `taste score` prints the hit rate. Predictions never gate anything;
    the founder's verdict is always the one that counts.
    """
    from cmo.taste.engine import TasteEngine

    if action == "predict":
        if not target:
            raise click.ClickException("predict needs a draft file or folder")
        _, _, provider = _build_agent()
        click.echo(TasteEngine(provider, settings).predict(target))
    elif action == "record":
        if not target or not verdict:
            raise click.ClickException(
                "record needs a target (id or path) and --verdict")
        click.echo(TasteEngine(None, settings).record(
            target, verdict, reason=reason, edit=edit_note))
    else:
        click.echo(TasteEngine(None, settings).score())


@cli.command()
@click.option("--output", "output_path", default=None,
              help="Where to write the HTML (default: data/dashboard.html)")
@click.option("--days", default=30, type=int,
              help="How many days of history to chart (default: 30)")
@click.option("--no-open", is_flag=True, help="Write the file without opening a browser")
def dashboard(output_path, days, no_open):
    """Generate a local HTML dashboard from the KB, post metrics, and ledgers.

    Reads only local data -- no API calls, nothing leaves the machine.
    """
    from cmo.dashboard.engine import DashboardEngine

    path = DashboardEngine(settings).run(output=output_path, days=days,
                                         open_browser=not no_open)
    click.echo(f"Dashboard -> {path}")


@cli.command()
@click.argument("path", type=click.Path(exists=True))
@click.option("--platform", type=click.Choice(["x", "linkedin", "seo", "email"]),
              default="x", help="Which platform checks to apply")
def review(path, platform):
    """Judge draft markdown files against the CMO rubric.

    PATH is a draft .md file or a directory of drafts. Verdicts are logged
    to the knowledge base under engagement_learnings.
    """
    from cmo.review.engine import ReviewEngine

    _, _, provider = _build_agent()
    engine = ReviewEngine(provider, settings)
    click.echo(engine.run(path, platform=platform))


if __name__ == "__main__":
    cli()
