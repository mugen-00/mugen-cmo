import uuid

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from cmo.agent.core import Agent, Session
from cmo.config import Settings
from cmo.memory.store import MemoryStore


class CLIGateway:
    def __init__(self, agent: Agent, settings: Settings, memory: MemoryStore | None = None):
        self.agent = agent
        self.settings = settings
        self.memory = memory
        self.console = Console()

        # Create a memory-backed session if available
        if memory:
            session_info = memory.create_session("cli", "default")
            self.session = Session(
                id=session_info.id,
                channel="cli",
                user_id="default",
            )
        else:
            self.session = Session(
                id=str(uuid.uuid4()),
                channel="cli",
                user_id="default",
            )

    def run(self):
        self.console.print(
            Panel(
                f"[bold cyan]mugen-cmo[/] v0.1.0\n"
                f"Model: {self.agent.provider.name()}\n"
                f"Type [bold]/quit[/] to exit",
                title="mugen-cmo",
                border_style="cyan",
            )
        )

        try:
            self._loop()
        finally:
            self._end_session()

    def _loop(self):
        while True:
            try:
                user_input = self.console.input("\n[bold green]you>[/] ").strip()
            except (KeyboardInterrupt, EOFError):
                self.console.print("\n[dim]Goodbye![/]")
                break

            if not user_input:
                continue
            if user_input in ("/quit", "/exit", "/q"):
                self.console.print("[dim]Goodbye![/]")
                break
            if user_input == "/skills":
                self._show_skills()
                continue
            if user_input.startswith("/memory"):
                query = user_input[7:].strip()
                self._search_memory(query)
                continue
            if user_input == "/help":
                self._show_help()
                continue
            if user_input == "/clear":
                self._clear_session()
                continue

            with self.console.status("[cyan]thinking...", spinner="dots"):
                response = self.agent.handle_message(self.session, user_input)

            self.console.print()
            self.console.print(
                Panel(Markdown(response), title="mugen-cmo", border_style="cyan")
            )

    def _show_skills(self):
        if self.agent.context_builder.skill_engine:
            index = self.agent.context_builder.skill_engine.get_l0_index()
        else:
            index = "No skill engine configured."
        self.console.print(Panel(Markdown(index), title="skills", border_style="yellow"))

    def _search_memory(self, query: str):
        if not self.memory:
            self.console.print("[dim]Memory not available.[/]")
            return
        if not query:
            sessions = self.memory.get_recent_sessions(5)
            if sessions:
                lines = [f"- {s.started_at[:10]} ({s.channel}) {s.summary or 'no summary'} [{s.tool_count} tools]" for s in sessions]
                self.console.print(Panel("\n".join(lines), title="recent sessions", border_style="yellow"))
            else:
                self.console.print("[dim]No past sessions.[/]")
            return
        hits = self.memory.recall(query, limit=5)
        if hits:
            lines = [f"[{h.session_date[:10]}] {h.role}: {h.content[:200]}" for h in hits]
            self.console.print(Panel("\n".join(lines), title=f"memory: {query}", border_style="yellow"))
        else:
            self.console.print(f"[dim]No results for '{query}'[/]")

    def _show_help(self):
        help_text = (
            "/skills  — list learned skills\n"
            "/memory  — show recent sessions\n"
            "/memory <query> — search past conversations\n"
            "/clear   — reset current session\n"
            "/quit    — exit"
        )
        self.console.print(Panel(help_text, title="help", border_style="green"))

    def _clear_session(self):
        self._end_session()
        if self.memory:
            info = self.memory.create_session("cli", "default")
            self.session = Session(id=info.id, channel="cli", user_id="default")
        else:
            self.session = Session(id=str(uuid.uuid4()), channel="cli", user_id="default")
        self.console.print("[dim]Session cleared.[/]")

    def _end_session(self):
        if self.memory:
            self.memory.end_session(
                self.session.id,
                summary=self.agent.summarize_session(self.session),
                tool_count=self.session.tool_call_count,
            )
        # Try to generate a skill from this session
        if self.session.tool_call_count >= 5:
            self.console.print("[dim]Checking if a new skill can be learned...[/]")
            self.agent.try_generate_skill(self.session)
            self.console.print("[dim]Done.[/]")
