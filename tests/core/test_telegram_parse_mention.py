"""Tests for @mention detection and bare-mention handling in group chats."""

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


class _FakeEntity:
    """Entity that carries its own text for parse_entity lookup."""

    def __init__(self, entity_type: str, text: str) -> None:
        self.type = entity_type
        self._text = text


class _FakeUser:
    def __init__(self, user_id: int) -> None:
        self.id = user_id


class _FakeMessage:
    """Enhanced fake supporting multiple entities with per-entity text."""

    # Attributes checked by _message_type / has_content media detection
    photo = None
    audio = None
    sticker = None
    video = None
    voice = None
    document = None
    video_note = None

    def __init__(
        self,
        *,
        text: str,
        chat_type: str,
        chat_id: int,
        bot: _FakeBot,
        entities: list[_FakeEntity] | None = None,
        reply_to_bot: bool = False,
    ) -> None:
        self.text = text
        self.caption = None
        self.chat = _FakeChat(type=chat_type)
        self.chat_id = chat_id
        self.entities = entities
        self.caption_entities = None
        self._bot = bot

        if reply_to_bot:
            self.reply_to_message = SimpleNamespace(
                from_user=_FakeUser(bot.id),
            )
        else:
            self.reply_to_message = None

    def get_bot(self) -> _FakeBot:
        return self._bot

    def parse_entity(self, entity: Any) -> str:
        return entity._text

    def parse_caption_entity(self, entity: Any) -> str:
        return entity._text


def _make_update(message: _FakeMessage) -> Any:
    return SimpleNamespace(message=message, effective_user=SimpleNamespace(id=42))


# ---------------------------------------------------------------------------
# Normal @mention with text
# ---------------------------------------------------------------------------


def test_group_mention_with_text() -> None:
    """@KimiBot hello -> is_mentioned=True, text='hello'."""
    bot = _FakeBot(id=100, username="KimiBot")
    msg = _FakeMessage(
        text="@KimiBot hello",
        chat_type="group",
        chat_id=-1001234,
        bot=bot,
        entities=[_FakeEntity("mention", "@KimiBot")],
    )
    parsed = parse_message(_make_update(msg))

    assert parsed is not None
    assert parsed.is_mentioned is True
    assert parsed.text == "hello"
    assert parsed.session_key == "telegram---1001234"


# ---------------------------------------------------------------------------
# Bare @mention (no additional text) — the primary bug
# ---------------------------------------------------------------------------


def test_group_bare_mention_returns_parsed_message() -> None:
    """@KimiBot (bare) -> should return a ParsedMessage, NOT None."""
    bot = _FakeBot(id=100, username="KimiBot")
    msg = _FakeMessage(
        text="@KimiBot",
        chat_type="group",
        chat_id=-1001234,
        bot=bot,
        entities=[_FakeEntity("mention", "@KimiBot")],
    )
    parsed = parse_message(_make_update(msg))

    assert parsed is not None, "bare @mention must not be silently dropped"
    assert parsed.is_mentioned is True
    assert parsed.session_key == "telegram---1001234"


def test_group_bare_mention_with_spaces() -> None:
    """'@KimiBot   ' (with trailing spaces) -> should still not be dropped."""
    bot = _FakeBot(id=100, username="KimiBot")
    msg = _FakeMessage(
        text="@KimiBot   ",
        chat_type="group",
        chat_id=-1001234,
        bot=bot,
        entities=[_FakeEntity("mention", "@KimiBot")],
    )
    parsed = parse_message(_make_update(msg))

    assert parsed is not None, "bare @mention with trailing spaces must not be dropped"
    assert parsed.is_mentioned is True


# ---------------------------------------------------------------------------
# Reply-to-bot detection
# ---------------------------------------------------------------------------


def test_group_reply_to_bot_is_mentioned() -> None:
    """Replying to a bot message -> is_mentioned=True."""
    bot = _FakeBot(id=100, username="KimiBot")
    msg = _FakeMessage(
        text="some reply text",
        chat_type="group",
        chat_id=-1001234,
        bot=bot,
        reply_to_bot=True,
    )
    parsed = parse_message(_make_update(msg))

    assert parsed is not None
    assert parsed.is_mentioned is True
    assert parsed.text == "some reply text"


# ---------------------------------------------------------------------------
# No mention in group -> not mentioned
# ---------------------------------------------------------------------------


def test_group_no_mention_not_marked() -> None:
    """Plain text in group without @mention -> is_mentioned=False."""
    bot = _FakeBot(id=100, username="KimiBot")
    msg = _FakeMessage(
        text="just chatting",
        chat_type="group",
        chat_id=-1001234,
        bot=bot,
    )
    parsed = parse_message(_make_update(msg))

    assert parsed is not None
    assert parsed.is_mentioned is False
    assert parsed.text == "just chatting"


# ---------------------------------------------------------------------------
# Empty bot_username disables mention detection
# ---------------------------------------------------------------------------


def test_group_mention_with_empty_bot_username() -> None:
    """If bot.username is empty, @mention entity should not be detected."""
    bot = _FakeBot(id=100, username="")
    msg = _FakeMessage(
        text="@KimiBot hello",
        chat_type="group",
        chat_id=-1001234,
        bot=bot,
        entities=[_FakeEntity("mention", "@KimiBot")],
    )
    parsed = parse_message(_make_update(msg))

    assert parsed is not None
    # With empty bot_username, mention detection cannot match -> not mentioned
    assert parsed.is_mentioned is False
