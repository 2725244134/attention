# Investigation: @bot in Group Chat Does Not Reply

## Bug Summary

Users report that mentioning the bot with `@botname` in a Telegram group chat does not produce any reply. The reproduction condition is: **private chat to the bot and @bot in a group at the same time** — the group chat does not get a reply.

## Message Processing Pipeline

```
Telegram Server → PTB Updater (long polling)
  → CommandHandler("start") / CommandHandler("help")
  → MessageHandler(TelegramMessageFilter, _on_message, block=False)
    → TelegramInbox.receive(update)
      → parse_message(update)        # parse.py
      → _Debouncer.process_message() # inbox.py (or slash bypass)
        → _prompt() → ChannelRunner → SessionProcess → worker subprocess
    → TelegramChannel.send(session_key, response)
```

## Concurrency Analysis (Private + Group Simultaneous)

The user reports the issue occurs when **simultaneously sending a private message and @mentioning the bot in a group**. Detailed analysis of the concurrent path:

### Verified: No Cross-Session Blocking

- **session_key isolation**: Private chat uses `telegram--{user_chat_id}`, group uses `telegram--{group_chat_id}` — completely separate keys.
- **Debouncer isolation**: Each session_key gets its own `_Debouncer` instance — no shared state.
- **SessionProcess isolation**: Each session_key gets its own `SessionProcess` with independent subprocess, locks, and buffers.
- **ChannelRunner.get_or_create lock**: Global `asyncio.Lock`, but only held briefly for dict lookup — no blocking.
- **PTB update dispatch**: Although `max_concurrent_updates=1` (default), `block=False` on `MessageHandler` means `_on_message` is fired as a background task via `create_task()`. The update dispatcher returns immediately without waiting for the handler to complete. Concurrent updates are **not blocked**.

### Verified via Test

```python
# Simulated concurrent private + group receive through TelegramInbox
# Both sessions received responses independently and correctly.
# Private result: ('private hello', 'response:telegram--12345:private hello')
# Group result: ('group hello', 'response:telegram---1001234:group hello')
```

### Worker Subprocess Concurrency

Two worker subprocesses start concurrently. Each runs `Session.create()` which calls `load_metadata()` / `save_metadata()`. There is a **file-level race condition** on the shared metadata JSON file, but:
- This only affects metadata persistence (session directory tracking)
- It does NOT prevent either subprocess from starting or processing prompts
- Worker subprocesses are fully isolated (separate processes with separate memory)

**Conclusion**: The concurrency path is clean. The "private + group simultaneous" condition is likely a red herring — the group reply failure is independent of the private chat.

## Root Cause Analysis

### Bug 1 (PRIMARY): Bare `@botname` Mention Silently Dropped — `parse.py:368`

When a user sends **only** `@botname` (with no additional text), the mention text is stripped from `raw_text`, leaving `stripped = ""`. The empty-content guard at line 368 then returns `None`, silently dropping the message with no reply.

**File**: `src/kimi_cli/channels/telegram/parse.py:356-369`
```python
stripped = raw_text
for mt in mention_texts:
    stripped = stripped.replace(mt, "", 1)
stripped = _normalize_slash_command_target(stripped, bot_username)
stripped = stripped.strip()

content, metadata = _parse_content(message, caption=stripped)
content = content.strip()
if not content:
    return None  # <-- bare @mention drops here silently
```

**Verified via test**:
```python
# Input: "@KimiBot" (bare mention, no text)
# Result: None — message silently dropped, no reply
```

**Impact**: Users who @mention the bot without adding text get no response — no error, no acknowledgment, no typing indicator.

**This is the most likely root cause** if users are sending bare `@botname` mentions.

### Bug 2: `bot.username` Being Empty Disables All Mention Detection — `parse.py:320,340,345`

If `bot.username` is `None` or empty, `mention_tag` becomes `""`, and the `and mention_tag` guard on line 345 short-circuits to `False`. **No @mention is ever detected** for any message, making the bot completely unresponsive in groups.

**File**: `src/kimi_cli/channels/telegram/parse.py:320,340,345`
```python
bot_username = (bot.username or "").lower()       # line 320 → ""
mention_tag = f"@{bot_username}" if bot_username else ""  # line 340 → ""
if entity.type == "mention" and mention_tag and entity_text.lower() == mention_tag:
    #                           ^^^^^^^^^^^^ always False when mention_tag is ""
```

**Impact**: If the bot object doesn't have a username populated, all mention detection silently fails for ALL group messages.

### Issue 3 (Platform): Telegram Bot Privacy Mode

With Privacy Mode ON (default), the bot only receives @mention messages, /commands, and replies-to-bot in groups. @mention messages *should* still be delivered, but edge cases exist (bot must be re-added after privacy mode changes, admin permissions may be needed in some supergroups).

## Affected Components

| Component | File | Lines | Role |
|-----------|------|-------|------|
| Message parsing | `src/kimi_cli/channels/telegram/parse.py` | 299-375 | Mention detection + text stripping |
| Inbox pipeline | `src/kimi_cli/channels/telegram/inbox.py` | 105-168 | Debouncer drops non-mentioned messages |
| Message filter | `src/kimi_cli/channels/telegram/filter.py` | 27-46 | PTB-level access control (verified correct) |
| Channel handler | `src/kimi_cli/channels/telegram/channel.py` | 211-233 | `_on_message` handler (verified correct) |
| Runner | `src/kimi_cli/channels/runner/process.py` | 358-455 | Session → subprocess mapping (verified correct) |

## Missing Test Coverage

The `entity.type == "mention"` code path has **zero test coverage**. All existing tests only test `entity_type="bot_command"`. The bare `@botname` edge case is also untested.

## Proposed Solution

### Priority 1: Fix bare `@botname` handling (Bug 1)

In `parse_message()`, when `is_mentioned=True` but stripped content is empty, return a `ParsedMessage` with a fallback prompt text instead of `None`. This allows the bot to acknowledge the mention and respond helpfully.

```python
# After stripping mentions and checking content:
if not content and is_mentioned:
    # Bare mention — use a fallback prompt so the bot can reply
    content = ""  # or a sentinel value
    return ParsedMessage(
        text=_format_prompt(content, metadata),
        is_mentioned=True,
        session_key=session_key,
    )
```

### Priority 2: Add defensive logging for empty `bot_username` (Bug 2)

Log a warning when `bot.username` is empty. This makes the silent failure visible in logs.

### Priority 3: Add test coverage for group @mention

Add unit tests covering:
1. `@botname hello` → `is_mentioned=True`, `text="hello"` (normal case)
2. `@botname` (bare) → `is_mentioned=True`, returns valid ParsedMessage (after fix)
3. Reply-to-bot → `is_mentioned=True`
4. No mention in group → `is_mentioned=False`

---

## Implementation Notes

### Changes Made

#### 1. Bug 1 Fix — `parse.py:372`

Changed the empty-content guard from unconditional `return None` to only returning `None` when the message is **not** a mention:

```python
# Before:
if not content:
    return None

# After:
if not content and not is_mentioned:
    return None
```

This allows bare `@botname` mentions to pass through as a `ParsedMessage` with `text=""` and `is_mentioned=True`, so the downstream pipeline (debouncer → runner → session) can handle it and produce a response.

#### 2. Bug 2 Fix — `parse.py:341-342`

Added a loguru warning when `bot.username` is empty in group chat context:

```python
if not bot_username:
    logger.warning("parse.bot_username_empty chat_id={} — mention detection disabled", chat_id)
```

This surfaces the silent failure in logs so operators can diagnose why the bot isn't responding in groups.

#### 3. Import — `parse.py:20`

Added `from loguru import logger` (consistent with other modules in the telegram package).

### Tests Added

New file: `tests/core/test_telegram_parse_mention.py` — 6 tests covering:

| Test | Scenario | Assertion |
|------|----------|-----------|
| `test_group_mention_with_text` | `@KimiBot hello` in group | `is_mentioned=True`, `text="hello"` |
| `test_group_bare_mention_returns_parsed_message` | `@KimiBot` (bare) in group | Returns `ParsedMessage`, not `None` |
| `test_group_bare_mention_with_spaces` | `@KimiBot   ` (trailing spaces) | Returns `ParsedMessage`, not `None` |
| `test_group_reply_to_bot_is_mentioned` | Reply to bot message | `is_mentioned=True` |
| `test_group_no_mention_not_marked` | Plain text, no mention | `is_mentioned=False` |
| `test_group_mention_with_empty_bot_username` | `bot.username=""` | `is_mentioned=False` (cannot match) |

### Test Results

```
361 passed, 6 skipped in full test suite — zero regressions.
```

The 2 bare-mention tests (`test_group_bare_mention_returns_parsed_message`, `test_group_bare_mention_with_spaces`) failed before the fix and pass after, confirming the regression test approach works correctly.
