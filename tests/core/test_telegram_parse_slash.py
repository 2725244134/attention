from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from kimi_cli.channels.telegram.parse import parse_message


@dataclass
class _FakeChat:
    type: str


@dataclass
class _FakeBot:
    id: int
    username: str


class _FakeMessage:
    def __init__(
        self,
        *,
        text: str,
        chat_type: str,
        chat_id: int,
        bot: _FakeBot,
        entity_type: str | None = None,
        entity_text: str | None = None,
    ) -> None:
        self.text = text
        self.caption = None
        self.chat = _FakeChat(type=chat_type)
        self.chat_id = chat_id
        self.entities = (
            [SimpleNamespace(type=entity_type)]
            if entity_type is not None and entity_text is not None
            else None
        )
        self.caption_entities = None
        self.reply_to_message = None
        self._bot = bot
        self._entity_text = entity_text

    def get_bot(self) -> _FakeBot:
        return self._bot

    def parse_entity(self, entity: Any) -> str:
        _ = entity
        assert self._entity_text is not None
        return self._entity_text

    def parse_caption_entity(self, entity: Any) -> str:
        _ = entity
        raise AssertionError("caption entity parser should not be called in these tests")


def _make_update(message: _FakeMessage) -> Any:
    return SimpleNamespace(message=message, effective_user=SimpleNamespace(id=42))


def test_group_bot_command_is_mentioned_and_normalized() -> None:
    bot = _FakeBot(id=100, username="KimiBot")
    message = _FakeMessage(
        text="/clear@KimiBot",
        chat_type="group",
        chat_id=123,
        bot=bot,
        entity_type="bot_command",
        entity_text="/clear@KimiBot",
    )
    parsed = parse_message(_make_update(message))

    assert parsed is not None
    assert parsed.session_key == "telegram--123"
    assert parsed.is_mentioned is True
    assert parsed.text == "/clear"


def test_group_command_for_other_bot_is_not_marked_mentioned() -> None:
    bot = _FakeBot(id=100, username="KimiBot")
    message = _FakeMessage(
        text="/clear@OtherBot",
        chat_type="group",
        chat_id=456,
        bot=bot,
        entity_type="bot_command",
        entity_text="/clear@OtherBot",
    )
    parsed = parse_message(_make_update(message))

    assert parsed is not None
    assert parsed.is_mentioned is False
    assert parsed.text == "/clear@OtherBot"


def test_private_command_with_target_is_normalized() -> None:
    bot = _FakeBot(id=100, username="KimiBot")
    message = _FakeMessage(
        text="/compact@KimiBot",
        chat_type="private",
        chat_id=789,
        bot=bot,
    )
    parsed = parse_message(_make_update(message))

    assert parsed is not None
    assert parsed.session_key == "telegram--789"
    assert parsed.is_mentioned is True
    assert parsed.text == "/compact"
