"""Telegram message parsing — mention detection, text extraction, and media metadata.

Supports text messages and media types (photo, audio, video, voice, document,
sticker, video_note).  Media files are NOT downloaded or encoded — only Telegram
``file_id`` and metadata are captured and appended to the prompt as JSON, following
bub's metadata-only approach.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownParameterType=false, reportUnknownArgumentType=false
# pyright: reportMissingTypeArgument=false

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any, NamedTuple

from telegram import Message, Update

from kimi_cli.channels.base import make_session_key


class ParsedMessage(NamedTuple):
    """Result of parsing a Telegram update into channel-level data."""

    text: str
    is_mentioned: bool
    session_key: str


# ---------------------------------------------------------------------------
# Media type detection + parsers
# ---------------------------------------------------------------------------

_MEDIA_TYPES = ("photo", "audio", "sticker", "video", "voice", "document", "video_note")


def _message_type(message: Message) -> str:
    """Detect the primary content type of a Telegram message."""
    if getattr(message, "text", None):
        return "text"
    for kind in _MEDIA_TYPES:
        if getattr(message, kind, None):
            return kind
    # caption-only messages (rare) fall through to "text" in the caller.
    if getattr(message, "caption", None):
        return "text"
    return "unknown"


def _exclude_none(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}


type _MediaParser = Callable[[Message], tuple[str, dict[str, Any] | None]]


def _parse_photo(message: Message) -> tuple[str, dict[str, Any] | None]:
    caption = getattr(message, "caption", None) or ""
    formatted = f"[Photo] {caption}" if caption else "[Photo]"
    photos = getattr(message, "photo", None) or []
    if not photos:
        return formatted, None
    largest = photos[-1]
    metadata = _exclude_none(
        {
            "file_id": largest.file_id,
            "file_size": largest.file_size,
            "width": largest.width,
            "height": largest.height,
        }
    )
    return formatted, metadata


def _parse_audio(message: Message) -> tuple[str, dict[str, Any] | None]:
    audio = getattr(message, "audio", None)
    if audio is None:
        return "[Audio]", None
    title = audio.title or "Unknown"
    performer = audio.performer or ""
    duration = audio.duration or 0
    metadata = _exclude_none(
        {
            "file_id": audio.file_id,
            "file_size": audio.file_size,
            "duration": audio.duration,
            "title": audio.title,
            "performer": audio.performer,
        }
    )
    label = f"{performer} - {title}" if performer else title
    return f"[Audio: {label} ({duration}s)]", metadata


def _parse_sticker(message: Message) -> tuple[str, dict[str, Any] | None]:
    sticker = getattr(message, "sticker", None)
    if sticker is None:
        return "[Sticker]", None
    emoji = sticker.emoji or ""
    set_name = sticker.set_name or ""
    metadata = _exclude_none(
        {
            "file_id": sticker.file_id,
            "width": sticker.width,
            "height": sticker.height,
            "emoji": sticker.emoji,
            "set_name": sticker.set_name,
            "is_animated": sticker.is_animated,
            "is_video": sticker.is_video,
        }
    )
    label = f"{emoji} from {set_name}" if emoji else f"from {set_name}"
    return f"[Sticker: {label}]", metadata


def _parse_video(message: Message) -> tuple[str, dict[str, Any] | None]:
    video = getattr(message, "video", None)
    duration = video.duration if video else 0
    caption = getattr(message, "caption", None) or ""
    formatted = f"[Video: {duration}s] {caption}".strip() if caption else f"[Video: {duration}s]"
    if video is None:
        return formatted, None
    metadata = _exclude_none(
        {
            "file_id": video.file_id,
            "file_size": video.file_size,
            "width": video.width,
            "height": video.height,
            "duration": video.duration,
        }
    )
    return formatted, metadata


def _parse_voice(message: Message) -> tuple[str, dict[str, Any] | None]:
    voice = getattr(message, "voice", None)
    duration = voice.duration if voice else 0
    if voice is None:
        return f"[Voice: {duration}s]", None
    metadata = _exclude_none(
        {
            "file_id": voice.file_id,
            "duration": voice.duration,
        }
    )
    return f"[Voice: {duration}s]", metadata


def _parse_document(message: Message) -> tuple[str, dict[str, Any] | None]:
    document = getattr(message, "document", None)
    if document is None:
        return "[Document]", None
    file_name = document.file_name or "unknown"
    mime_type = document.mime_type or "unknown"
    caption = getattr(message, "caption", None) or ""
    formatted = f"[Document: {file_name} ({mime_type})]"
    if caption:
        formatted = f"{formatted} {caption}"
    metadata = _exclude_none(
        {
            "file_id": document.file_id,
            "file_name": document.file_name,
            "file_size": document.file_size,
            "mime_type": document.mime_type,
        }
    )
    return formatted, metadata


def _parse_video_note(message: Message) -> tuple[str, dict[str, Any] | None]:
    video_note = getattr(message, "video_note", None)
    duration = video_note.duration if video_note else 0
    if video_note is None:
        return f"[Video note: {duration}s]", None
    metadata = _exclude_none(
        {
            "file_id": video_note.file_id,
            "duration": video_note.duration,
        }
    )
    return f"[Video note: {duration}s]", metadata


_MEDIA_PARSERS: dict[str, _MediaParser] = {
    "photo": _parse_photo,
    "audio": _parse_audio,
    "sticker": _parse_sticker,
    "video": _parse_video,
    "voice": _parse_voice,
    "document": _parse_document,
    "video_note": _parse_video_note,
}


def _media_tag(message: Message, msg_type: str) -> str:
    """Return the media type tag without any caption text."""
    if msg_type == "photo":
        return "[Photo]"
    if msg_type == "audio":
        audio = getattr(message, "audio", None)
        if audio is None:
            return "[Audio]"
        title = audio.title or "Unknown"
        performer = audio.performer or ""
        duration = audio.duration or 0
        label = f"{performer} - {title}" if performer else title
        return f"[Audio: {label} ({duration}s)]"
    if msg_type == "sticker":
        sticker = getattr(message, "sticker", None)
        if sticker is None:
            return "[Sticker]"
        emoji = sticker.emoji or ""
        set_name = sticker.set_name or ""
        label = f"{emoji} from {set_name}" if emoji else f"from {set_name}"
        return f"[Sticker: {label}]"
    if msg_type == "video":
        video = getattr(message, "video", None)
        duration = video.duration if video else 0
        return f"[Video: {duration}s]"
    if msg_type == "voice":
        voice = getattr(message, "voice", None)
        duration = voice.duration if voice else 0
        return f"[Voice: {duration}s]"
    if msg_type == "document":
        document = getattr(message, "document", None)
        if document is None:
            return "[Document]"
        file_name = document.file_name or "unknown"
        mime_type = document.mime_type or "unknown"
        return f"[Document: {file_name} ({mime_type})]"
    if msg_type == "video_note":
        video_note = getattr(message, "video_note", None)
        duration = video_note.duration if video_note else 0
        return f"[Video note: {duration}s]"
    return "[Unknown]"


def _parse_content(
    message: Message, *, caption: str | None = None
) -> tuple[str, dict[str, Any] | None]:
    """Extract human-readable text and optional media metadata from a message.

    When *caption* is provided it replaces the raw ``message.text`` /
    ``message.caption`` in the returned formatted string (used by the caller
    to inject mention-stripped text **before** media tags are prepended).
    """
    msg_type = _message_type(message)

    if msg_type == "text":
        text = (
            caption
            if caption is not None
            else (getattr(message, "text", None) or getattr(message, "caption", None) or "")
        )
        return text, None

    parser = _MEDIA_PARSERS.get(msg_type)
    if parser is None:
        return "[Unknown message type]", None

    # When no caption override just delegate to the existing parser.
    if caption is None:
        return parser(message)

    # Run the parser for metadata only; rebuild the formatted text with the
    # overridden caption so that mention-stripped text is used instead of the
    # raw (possibly offset-mismatched) original.
    _, metadata = parser(message)
    tag = _media_tag(message, msg_type)
    formatted = f"{tag} {caption}" if caption else tag
    return formatted, metadata


def _format_prompt(text: str, metadata: dict[str, Any] | None) -> str:
    """Combine human-readable text with media metadata into a prompt string."""
    if metadata is None:
        return text
    meta_json = json.dumps(metadata, ensure_ascii=False)
    return f"{text}\n---\n{meta_json}"


_SLASH_COMMAND_RE = re.compile(
    r"^/([a-zA-Z0-9_-]+(?::[a-zA-Z0-9_-]+)*)(?:@([a-zA-Z0-9_]+))?(\s.*)?$"
)


def _extract_entity_text(message: Message, entity: Any) -> str:
    """Extract entity text using text/caption-safe APIs."""
    if message.text is not None:
        return message.parse_entity(entity)
    return message.parse_caption_entity(entity)


def _parse_slash_with_target(raw_text: str) -> tuple[str, str | None, str] | None:
    """Parse ``/name[@target] [args]`` into ``(name, target, args)``."""
    match = _SLASH_COMMAND_RE.match(raw_text.strip())
    if match is None:
        return None
    name, target, args = match.groups()
    return name, target, args or ""


def _is_command_for_this_bot(command_text: str, bot_username: str) -> bool:
    """Return whether command text targets this bot or has no explicit target."""
    parsed = _parse_slash_with_target(command_text)
    if parsed is None:
        return False
    _, target, _ = parsed
    return target is None or not bot_username or target.lower() == bot_username


def _normalize_slash_command_target(raw_text: str, bot_username: str) -> str:
    """Normalize ``/cmd@bot args`` to ``/cmd args`` for this bot."""
    parsed = _parse_slash_with_target(raw_text)
    if parsed is None:
        return raw_text
    command_name, target, raw_args = parsed
    if target is not None and bot_username and target.lower() != bot_username:
        return raw_text
    return f"/{command_name}{raw_args}"


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def has_content(message: Message) -> bool:
    """Check whether a message has any recognisable content (text or media)."""
    if getattr(message, "text", None) or getattr(message, "caption", None):
        return True
    return any(getattr(message, kind, None) for kind in _MEDIA_TYPES)


def parse_message(update: Update) -> ParsedMessage | None:
    """Parse a Telegram update into a ParsedMessage.

    Handles both text and media messages.  For media, the human-readable
    description and metadata JSON are combined into the ``text`` field.

    Mention detection uses the library's ``parse_entity`` /
    ``parse_caption_entity`` for correct UTF-16 offset handling.
    Mentions are stripped from the raw text *before* media tags are
    prepended so that entity offsets stay valid.
    """
    message = update.message
    if message is None or update.effective_user is None:
        return None

    if not has_content(message):
        return None

    chat_id = str(message.chat_id)
    session_key = make_session_key("telegram", chat_id)
    bot = message.get_bot()
    bot_username = (bot.username or "").lower()

    # Private chats are always "mentioned" — no stripping needed.
    if message.chat.type == "private":
        raw_text = message.text or message.caption or ""
        normalized = _normalize_slash_command_target(raw_text, bot_username).strip()
        content, metadata = _parse_content(message, caption=normalized)
        content = content.strip()
        if not content:
            return None
        return ParsedMessage(
            text=_format_prompt(content, metadata),
            is_mentioned=True,
            session_key=session_key,
        )

    # --- Group chat: detect mentions on the *raw* text/caption. ---
    is_mentioned = False
    mention_texts: list[str] = []

    mention_tag = f"@{bot_username}" if bot_username else ""
    entities = message.entities if message.text is not None else message.caption_entities
    for entity in entities or []:
        # Library API handles UTF-16 offsets correctly.
        entity_text = _extract_entity_text(message, entity)
        if entity.type == "mention" and mention_tag and entity_text.lower() == mention_tag:
            is_mentioned = True
            mention_texts.append(entity_text)
        elif entity.type == "bot_command" and _is_command_for_this_bot(entity_text, bot_username):
            is_mentioned = True

    # Check reply-to-bot.
    reply_to = message.reply_to_message
    if reply_to is not None and reply_to.from_user is not None and reply_to.from_user.id == bot.id:
        is_mentioned = True

    # Strip @mentions from the raw text *before* media formatting.
    raw_text = message.text or message.caption or ""
    stripped = raw_text
    for mt in mention_texts:
        stripped = stripped.replace(mt, "", 1)
    stripped = _normalize_slash_command_target(stripped, bot_username)
    stripped = stripped.strip()

    # Format content using stripped text (caption override avoids the
    # media-prefix-offset mismatch that broke the old code path).
    content, metadata = _parse_content(message, caption=stripped)
    content = content.strip()
    if not content:
        return None

    return ParsedMessage(
        text=_format_prompt(content, metadata),
        is_mentioned=is_mentioned,
        session_key=session_key,
    )
