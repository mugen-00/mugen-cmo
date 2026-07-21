from abc import ABC, abstractmethod


class Tool(ABC):
    @property
    @abstractmethod
    def name(self) -> str: ...

    @property
    @abstractmethod
    def description(self) -> str: ...

    @abstractmethod
    def parameters(self) -> dict:
        """Return JSON Schema for tool parameters."""

    @abstractmethod
    def execute(self, **kwargs) -> str:
        """Run the tool, return result as string."""
