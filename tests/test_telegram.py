import pytest

pytest.importorskip("telegram", reason="telegram extra not installed")

from cmo.gateway.telegram import TelegramGateway  # noqa: E402


class TestMessageSplitting:
    def _gateway(self):
        # Only testing _split_message, no agent needed
        gw = TelegramGateway.__new__(TelegramGateway)
        return gw

    def test_short_message_not_split(self):
        gw = self._gateway()
        chunks = gw._split_message("hello")
        assert chunks == ["hello"]

    def test_exact_limit(self):
        gw = self._gateway()
        msg = "x" * 4096
        chunks = gw._split_message(msg)
        assert len(chunks) == 1

    def test_long_message_split_at_newline(self):
        gw = self._gateway()
        # Build a message just over the limit with newlines
        line = "a" * 100 + "\n"
        msg = line * 50  # 5050 chars
        chunks = gw._split_message(msg)
        assert len(chunks) >= 2
        for chunk in chunks:
            assert len(chunk) <= 4096

    def test_long_message_no_newlines(self):
        gw = self._gateway()
        msg = "x" * 10000
        chunks = gw._split_message(msg)
        assert len(chunks) >= 3
        for chunk in chunks:
            assert len(chunk) <= 4096

    def test_empty_message(self):
        gw = self._gateway()
        chunks = gw._split_message("")
        assert chunks == [""]
