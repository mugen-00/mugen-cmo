from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class IncomingMessage:
    text: str
    user_id: str
    channel: str
    session_id: str
    metadata: dict = field(default_factory=dict)


class ChannelAdapter(ABC):
    @abstractmethod
    def start(self, on_message: Callable[[IncomingMessage], str]):
        """Start listening. on_message returns the response text."""

    @abstractmethod
    def send(self, session_id: str, text: str):
        """Send response back to the user."""

    @abstractmethod
    def stop(self):
        """Graceful shutdown."""
