"""Session process management for channel runner.

Aligned with `kimi_cli.web.runner.process`:
- `SessionProcess` manages a single session's worker subprocess (kimi --wire).
- `ChannelRunner` manages the session_key → SessionProcess mapping.

Key differences from the web runner:
- No WebSocket fanout — output is collected and returned as a string.
- No file upload encoding — channel input is plain text.
- Idle timeout support — workers can be reclaimed after inactivity.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import sys
import time
from typing import Any, cast
from uuid import uuid4

from loguru import logger

from kimi_cli.utils.subprocess_env import get_clean_env
from kimi_cli.wire.jsonrpc import (
    ClientInfo,
    JSONRPCCancelMessage,
    JSONRPCInitializeMessage,
    JSONRPCPromptMessage,
)

# ---------------------------------------------------------------------------
# Wire message builders (inlined from messages.py)
# ---------------------------------------------------------------------------


def _build_prompt_message(prompt_id: str, user_input: str) -> str:
    """Build a JSON-RPC prompt message string ready to write to worker stdin."""
    return JSONRPCPromptMessage(
        id=prompt_id,
        params=JSONRPCPromptMessage.Params(user_input=user_input),
    ).model_dump_json()


def _build_cancel_message(prompt_id: str) -> str:
    """Build a JSON-RPC cancel message string."""
    return JSONRPCCancelMessage(id=prompt_id).model_dump_json()


def _build_initialize_message() -> tuple[str, str]:
    """Build a JSON-RPC initialize message string.

    Returns:
        (message_id, message_json) tuple.
    """
    msg_id = str(uuid4())
    msg = JSONRPCInitializeMessage(
        id=msg_id,
        params=JSONRPCInitializeMessage.Params(
            protocol_version="1.0",
            client=ClientInfo(name="kimi-channel", version="1.0"),
        ),
    ).model_dump_json(exclude_none=True)
    return msg_id, msg


class SessionProcess:
    """Manages a single session's KimiCLI worker subprocess.

    Handles:
    - Starting/stopping the subprocess (kimi --wire)
    - Sending prompt and receiving result via JSON-RPC over stdio
    - Ensuring serial execution within the session

    Aligned with `kimi_cli.web.runner.process.SessionProcess`.
    """

    def __init__(self, session_key: str) -> None:
        self.session_key = session_key
        self._process: asyncio.subprocess.Process | None = None
        self._read_task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._prompt_lock = asyncio.Lock()
        self._expecting_exit = False
        self._last_activity: float = time.monotonic()
        self._initialized = False

        # Pending prompt → Future mapping for result collection.
        self._pending: dict[str, asyncio.Future[str]] = {}
        # Collected event text for the current prompt.
        self._event_buffer: dict[str, list[str]] = {}
        # Currently active prompt ID (at most one due to _prompt_lock).
        self._current_prompt_id: str | None = None

    @property
    def is_alive(self) -> bool:
        """Whether the worker subprocess exists and has not exited."""
        process = self._process
        return process is not None and process.returncode is None

    async def start(self) -> None:
        """Start the worker subprocess if not already running."""
        async with self._lock:
            if self.is_alive:
                return

            self._expecting_exit = False
            self._initialized = False

            # 16MB buffer for large messages
            STREAM_LIMIT = 16 * 1024 * 1024

            if getattr(sys, "frozen", False):
                worker_cmd = [sys.executable, "__channel-worker", self.session_key]
            else:
                worker_cmd = [
                    sys.executable,
                    "-m",
                    "kimi_cli.channels.runner.worker",
                    self.session_key,
                ]

            self._process = await asyncio.create_subprocess_exec(
                *worker_cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=STREAM_LIMIT,
                env=get_clean_env(),
            )

            self._read_task = asyncio.create_task(self._read_loop())
            self._last_activity = time.monotonic()
            logger.info(
                "channel.worker.start session_key={} pid={}",
                self.session_key,
                self._process.pid,
            )

            # Send initialize (fire-and-forget, don't wait for response)
            _, init_msg = _build_initialize_message()
            await self._write(init_msg)
            self._initialized = True

    async def stop(self) -> None:
        """Stop the worker subprocess."""
        async with self._lock:
            await self._stop_locked()

    async def _stop_locked(self) -> None:
        """Stop worker (must be called with _lock held)."""
        self._expecting_exit = True
        if self._process is not None:
            if self._process.returncode is None:
                self._process.terminate()
            try:
                await asyncio.wait_for(self._process.wait(), timeout=10.0)
            except TimeoutError:
                self._process.kill()
                await self._process.wait()
            self._process = None

        if self._read_task is not None:
            self._read_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._read_task
            self._read_task = None

        # Fail all pending prompts
        for future in self._pending.values():
            if not future.done():
                future.set_exception(RuntimeError("Worker stopped"))
        self._pending.clear()
        self._event_buffer.clear()
        self._expecting_exit = False

    async def prompt(self, user_input: str, *, timeout: float = 300.0) -> str:
        """Send a prompt and wait for the result.

        Args:
            user_input: The user's text message.
            timeout: Maximum seconds to wait.

        Returns:
            The aggregated output text from the agent.

        Raises:
            RuntimeError: If the worker is not alive or times out.
        """
        async with self._prompt_lock:
            await self.start()

            prompt_id = str(uuid4())
            future: asyncio.Future[str] = asyncio.get_running_loop().create_future()
            self._pending[prompt_id] = future
            self._event_buffer[prompt_id] = []
            self._current_prompt_id = prompt_id

            msg = _build_prompt_message(prompt_id, user_input)
            await self._write(msg)
            self._last_activity = time.monotonic()

            try:
                result = await asyncio.wait_for(future, timeout=timeout)
            except TimeoutError:
                # Send cancel
                cancel_msg = _build_cancel_message(prompt_id)
                await self._write(cancel_msg)
                self._pending.pop(prompt_id, None)
                self._event_buffer.pop(prompt_id, None)
                raise RuntimeError("Prompt timed out") from None
            finally:
                self._current_prompt_id = None
                self._last_activity = time.monotonic()

            return result

    @property
    def idle_seconds(self) -> float:
        """Seconds since the last activity."""
        return time.monotonic() - self._last_activity

    @property
    def is_busy(self) -> bool:
        """Whether there is at least one in-flight prompt."""
        return bool(self._pending)

    async def _write(self, message: str) -> None:
        """Write a message to the worker's stdin."""
        process = self._process
        if process is None or process.stdin is None:
            raise RuntimeError("Worker process not running")
        process.stdin.write((message + "\n").encode("utf-8"))
        await process.stdin.drain()

    async def _read_loop(self) -> None:
        """Read messages from subprocess stdout and dispatch."""
        assert self._process is not None
        assert self._process.stdout is not None
        assert self._process.stderr is not None

        try:
            while True:
                line = await self._process.stdout.readline()
                if not line:
                    if self._process.stdout.at_eof():
                        if self._expecting_exit:
                            break
                        stderr = await self._process.stderr.read()
                        stderr_text = stderr.decode("utf-8") if stderr else "No stderr"
                        logger.warning(
                            "channel.worker.exit session_key={} code={} stderr={}",
                            self.session_key,
                            self._process.returncode,
                            stderr_text[:500],
                        )
                        # Fail all pending prompts
                        for future in self._pending.values():
                            if not future.done():
                                future.set_exception(
                                    RuntimeError(f"Worker exited: {stderr_text[:200]}")
                                )
                        self._pending.clear()
                        self._event_buffer.clear()
                        break
                    continue

                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    logger.debug("channel.worker.invalid_json line={}", line[:200])
                    continue

                self._dispatch_message(msg)

        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(
                "channel.worker.read_error session_key={} error={}",
                self.session_key,
                f"{e.__class__.__name__}: {e}",
            )

    def _dispatch_message(self, msg: dict[str, Any]) -> None:
        """Dispatch a parsed JSON-RPC message from the worker."""
        method: str | None = msg.get("method")
        msg_id: str | None = msg.get("id")

        if method == "event":
            # Wire events — extract text content for aggregation.
            params: dict[str, Any] = msg.get("params", {})
            event_type: str | None = params.get("type")

            text = ""
            if event_type == "TextPart":
                payload: dict[str, Any] = params.get("payload", {})
                text = payload.get("text", "")
            elif event_type == "ContentPart":
                content_payload: dict[str, Any] | None = (
                    params.get("payload") if isinstance(params.get("payload"), dict) else None
                )
                if content_payload is not None and content_payload.get("type") == "text":
                    text = str(content_payload.get("text", ""))

            if text:
                # Append to the current prompt's buffer only.
                pid = self._current_prompt_id
                if pid is not None and pid in self._event_buffer:
                    self._event_buffer[pid].append(text)
            return

        if method == "request":
            # Wire requests (e.g. tool approval) — auto-approve since yolo=true.
            if msg_id is not None and self._process and self._process.stdin:
                response = json.dumps(
                    {"jsonrpc": "2.0", "id": msg_id, "result": {"approved": True}},
                    ensure_ascii=False,
                )
                try:
                    self._process.stdin.write((response + "\n").encode("utf-8"))
                except Exception as e:
                    logger.warning(
                        "channel.worker.request_response_error session_key={} error={}",
                        self.session_key,
                        e,
                    )
            return

        # Response (success or error)
        if msg_id is not None and msg_id in self._pending:
            future = self._pending.pop(msg_id)
            event_texts = self._event_buffer.pop(msg_id, [])

            error_obj: dict[str, Any] | None = msg.get("error")
            if error_obj:
                error_msg: str = error_obj.get("message", "Unknown error")
                if not future.done():
                    future.set_exception(RuntimeError(error_msg))
            else:
                # Use aggregated event text as the output
                output = "".join(event_texts)
                if not output:
                    # Fallback: try to extract from result
                    result_val: Any = msg.get("result", {})
                    if isinstance(result_val, dict):
                        result_dict = cast(dict[str, Any], result_val)
                        output = str(result_dict.get("text", result_dict))
                    elif isinstance(result_val, str):
                        output = result_val
                    else:
                        output = str(result_val)
                if not future.done():
                    future.set_result(output)


class ChannelRunner:
    """Manages session_key → SessionProcess mapping.

    Aligned with `kimi_cli.web.runner.process.KimiCLIRunner`:
    - On-demand session creation
    - Max worker limit
    - Idle timeout reclamation
    """

    def __init__(
        self,
        *,
        max_workers: int = 64,
        idle_timeout_seconds: int = 900,
    ) -> None:
        self._sessions: dict[str, SessionProcess] = {}
        self._lock = asyncio.Lock()
        self._max_workers = max_workers
        self._idle_timeout = idle_timeout_seconds
        self._reaper_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """Start the runner (begins idle reaper)."""
        if self._reaper_task is None:
            self._reaper_task = asyncio.create_task(self._reap_idle_workers())

    async def stop(self) -> None:
        """Stop all sessions and the idle reaper."""
        if self._reaper_task is not None:
            self._reaper_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._reaper_task
            self._reaper_task = None

        tasks: list[asyncio.Task[None]] = []
        for session in self._sessions.values():
            if session.is_alive:
                tasks.append(asyncio.create_task(session.stop()))
        if tasks:
            _, pending = await asyncio.wait(tasks, timeout=10.0)
            for t in pending:
                t.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await t
        self._sessions.clear()

    async def get_or_create(self, session_key: str) -> SessionProcess:
        """Get or create a SessionProcess for the given session key.

        Raises:
            RuntimeError: If the max_workers limit is reached.
        """
        async with self._lock:
            if session_key in self._sessions:
                return self._sessions[session_key]

            alive_count = sum(1 for s in self._sessions.values() if s.is_alive)
            if alive_count >= self._max_workers:
                raise RuntimeError(
                    f"Maximum worker limit ({self._max_workers}) reached. Please try again later."
                )

            session = SessionProcess(session_key)
            self._sessions[session_key] = session
            return session

    async def _reap_idle_workers(self) -> None:
        """Periodically stop idle workers and remove dead sessions."""
        while True:
            await asyncio.sleep(60)
            try:
                async with self._lock:
                    to_reap = [
                        s
                        for s in self._sessions.values()
                        if s.is_alive and s.idle_seconds > self._idle_timeout and not s.is_busy
                    ]
                    # Remove dead (not alive and not busy) entries to prevent unbounded growth
                    dead_keys = [
                        k for k, s in self._sessions.items() if not s.is_alive and not s.is_busy
                    ]
                    for key in dead_keys:
                        del self._sessions[key]
                    if dead_keys:
                        logger.debug("channel.runner.cleanup_dead count={}", len(dead_keys))

                for session in to_reap:
                    logger.info(
                        "channel.runner.reap_idle session_key={} idle={:.0f}s",
                        session.session_key,
                        session.idle_seconds,
                    )
                    await session.stop()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning("channel.runner.reap_error error={}", e)
