from __future__ import annotations

from dataclasses import dataclass, field

from cmo.agent.context import ContextBuilder
from cmo.agent.tool_router import ToolRouter
from cmo.config import Settings
from cmo.memory.store import MemoryStore
from cmo.model.base import ModelProvider, ModelResponse
from cmo.skills.generator import SkillGenerator


SUMMARY_PROMPT = """\
Summarize this CMO session in 1-2 sentences for a strategic memory log. \
State what the user asked about and the key takeaway, decision, or output. \
Be concrete and factual. No preamble, no "the user".

## Transcript
{transcript}
"""


@dataclass
class Session:
    id: str
    channel: str
    user_id: str
    messages: list[dict] = field(default_factory=list)
    tool_call_count: int = 0


class Agent:
    def __init__(
        self,
        provider: ModelProvider,
        settings: Settings,
        tool_router: ToolRouter | None = None,
        context_builder: ContextBuilder | None = None,
        memory_store: MemoryStore | None = None,
        skill_generator: SkillGenerator | None = None,
    ):
        self.provider = provider
        self.settings = settings
        self.tool_router = tool_router or ToolRouter()
        self.context_builder = context_builder or ContextBuilder()
        self.memory = memory_store
        self.skill_generator = skill_generator

    def handle_message(self, session: Session, user_text: str) -> str:
        """Process a user message and return the assistant's response."""
        session.messages.append({"role": "user", "content": user_text})

        # Save to memory
        if self.memory:
            self.memory.save_message(session.id, "user", user_text)

        # Build context with memory recall
        memory_context = "No relevant past context."
        if self.memory:
            hits = self.memory.recall(user_text, limit=3)
            if hits:
                lines = [f"[{h.session_date}] {h.role}: {h.content[:200]}" for h in hits]
                memory_context = "\n".join(lines)

        system = self.context_builder.build_system_prompt(memory_context=memory_context)
        tools = self.tool_router.get_tool_schemas() or None

        for _ in range(self.settings.max_tool_iterations):
            response = self.provider.chat(
                messages=session.messages,
                tools=tools,
                system=system,
                max_tokens=self.settings.max_tokens,
            )

            if response.stop_reason == "tool_use" and response.tool_calls:
                assistant_content = self._build_assistant_content(response)
                session.messages.append(
                    {"role": "assistant", "content": assistant_content}
                )

                tool_results = []
                for tc in response.tool_calls:
                    result = self.tool_router.execute(tc.name, tc.input)
                    session.tool_call_count += 1
                    tool_results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": tc.id,
                            "content": result,
                        }
                    )
                session.messages.append({"role": "user", "content": tool_results})
            else:
                # Final text response
                text = response.content or ""
                session.messages.append({"role": "assistant", "content": text})
                if self.memory:
                    self.memory.save_message(session.id, "assistant", text)
                return text

        return "I've reached my tool iteration limit. Here's what I have so far."

    def try_generate_skill(self, session: Session):
        """Post-session: attempt to auto-generate a skill if the session was complex enough."""
        if not self.skill_generator:
            return
        if not self.skill_generator.should_generate(session.tool_call_count):
            return

        transcript = self._session_transcript(session)
        self.skill_generator.generate(transcript, session.tool_call_count)

    def _session_transcript(self, session: Session) -> str:
        """Flatten a session's messages into a readable transcript."""
        transcript_lines = []
        for msg in session.messages:
            role = msg.get("role", "?")
            content = msg.get("content", "")
            if isinstance(content, str):
                transcript_lines.append(f"{role}: {content[:500]}")
            elif isinstance(content, list):
                for block in content:
                    if isinstance(block, dict):
                        if block.get("type") == "text":
                            transcript_lines.append(f"{role}: {block['text'][:500]}")
                        elif block.get("type") == "tool_use":
                            transcript_lines.append(f"{role} [tool_use]: {block['name']}({block.get('input', {})})")
                        elif block.get("type") == "tool_result":
                            transcript_lines.append(f"{role} [tool_result]: {str(block.get('content', ''))[:300]}")
        return "\n".join(transcript_lines)

    def summarize_session(self, session: Session) -> str | None:
        """One- or two-sentence recap for the memory log. None for trivial sessions."""
        transcript = self._session_transcript(session)
        if len(transcript.strip()) < 40:
            return None
        try:
            response = self.provider.chat(
                messages=[
                    {"role": "user", "content": SUMMARY_PROMPT.format(transcript=transcript[:6000])}
                ],
                max_tokens=160,
            )
        except Exception:
            return None
        text = (response.content or "").strip()
        return text or None

    def _build_assistant_content(self, response: ModelResponse) -> list[dict]:
        """Build the assistant content blocks for a tool_use response."""
        content = []
        if response.content:
            content.append({"type": "text", "text": response.content})
        for tc in response.tool_calls:
            content.append(
                {
                    "type": "tool_use",
                    "id": tc.id,
                    "name": tc.name,
                    "input": tc.input,
                }
            )
        return content
