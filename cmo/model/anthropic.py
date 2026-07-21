import anthropic

from .base import ModelProvider, ModelResponse, ToolCall


class AnthropicProvider(ModelProvider):
    def __init__(self, api_key: str, model: str = "claude-fable-5"):
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model

    def name(self) -> str:
        return f"Anthropic ({self.model})"

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        system: str = "",
        max_tokens: int = 4096,
    ) -> ModelResponse:
        kwargs = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": messages,
        }
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = tools

        response = self.client.messages.create(**kwargs)

        content_text = None
        tool_calls = []

        for block in response.content:
            if block.type == "text":
                content_text = block.text
            elif block.type == "tool_use":
                tool_calls.append(
                    ToolCall(id=block.id, name=block.name, input=block.input)
                )

        # Fable 5 can return stop_reason "refusal" (HTTP 200, empty content) on
        # safety declines, including false positives on benign work. Surface it
        # instead of passing content=None down into the agent loop.
        if response.stop_reason == "refusal" and content_text is None:
            content_text = "[The model declined to respond to this request.]"

        return ModelResponse(
            content=content_text,
            tool_calls=tool_calls,
            stop_reason=response.stop_reason,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )
