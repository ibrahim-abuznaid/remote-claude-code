"""Drives Claude Code via claude-agent-sdk and turns its message stream into a
normalized event stream for the chat UI.

Runs are decoupled from the WebSocket by RunManager: a run keeps executing even
if the phone disconnects, buffers its events for late/re-joining clients, and
fires a push notification on completion. permission_mode is bypassPermissions
(full autonomy); the only gate is the catastrophic-command safety net.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Optional

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookMatcher,
    ResultMessage,
    StreamEvent,
    SystemMessage,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from . import config, digest, push, safety, store

_MAX_CONCURRENT = 3
_sem = asyncio.Semaphore(_MAX_CONCURRENT)


def _result_text(content: Any, limit: int = 6000) -> str:
    if isinstance(content, str):
        return content[:limit]
    if isinstance(content, list):
        parts = []
        for blk in content:
            if isinstance(blk, dict):
                if blk.get("type") == "text":
                    parts.append(blk.get("text", ""))
                else:
                    parts.append(f"[{blk.get('type', 'block')}]")
            else:
                parts.append(str(blk))
        return "\n".join(parts)[:limit]
    return str(content)[:limit]


class Run:
    def __init__(self, conv_id: int):
        self.conv_id = conv_id
        self.status = "running"          # running | done | error | stopped
        self.events: list[dict] = []     # full buffer (for replay)
        self.subscribers: set[asyncio.Queue] = set()
        self.client: Optional[ClaudeSDKClient] = None
        self.task: Optional[asyncio.Task] = None
        self.started_at = time.time()

    def emit(self, event: dict) -> None:
        self.events.append(event)
        for q in list(self.subscribers):
            try:
                q.put_nowait(event)
            except Exception:
                pass


class RunManager:
    def __init__(self) -> None:
        self.runs: dict[int, Run] = {}

    def get(self, conv_id: int) -> Optional[Run]:
        return self.runs.get(conv_id)

    def is_active(self, conv_id: int) -> bool:
        r = self.runs.get(conv_id)
        return bool(r and r.status == "running")

    def start(self, conv_id: int, prompt: str, images: list[str],
              q: Optional[asyncio.Queue] = None) -> Run:
        existing = self.runs.get(conv_id)
        if existing and existing.status == "running":
            if q is not None:
                existing.subscribers.add(q)
            return existing
        run = Run(conv_id)
        self.runs[conv_id] = run
        # Attach the listener BEFORE scheduling the task so no event is missed
        # (create_task schedules; the worker runs on a later loop turn).
        if q is not None:
            run.subscribers.add(q)
        run.task = asyncio.create_task(self._execute(run, prompt, images))
        return run

    def attach(self, conv_id: int, q: asyncio.Queue) -> list[dict]:
        """Attach a listener to the active run and return its buffered events.
        Snapshot + subscribe happen with no await in between, so the queue
        receives exactly the events emitted after the snapshot — no gaps/dups."""
        run = self.runs.get(conv_id)
        if not run:
            return []
        snapshot = list(run.events)
        run.subscribers.add(q)
        return snapshot

    def detach(self, conv_id: int, q: asyncio.Queue) -> None:
        run = self.runs.get(conv_id)
        if run:
            run.subscribers.discard(q)

    async def stop(self, conv_id: int) -> bool:
        run = self.runs.get(conv_id)
        if run and run.client and run.status == "running":
            try:
                await run.client.interrupt()
            except Exception:
                pass
            run.status = "stopped"
            run.emit({"type": "status", "state": "stopped"})
            return True
        return False

    # --- the worker ---

    def _safety_hook(self, run: Run):
        conv_id = run.conv_id

        async def hook(input_data, tool_use_id, context):
            tool_name = input_data.get("tool_name", "")
            tool_input = input_data.get("tool_input", {}) or {}
            blocked, reason = safety.evaluate(tool_name, tool_input)
            store.add_audit(conv_id, tool_name, tool_input, "deny" if blocked else "allow", reason)
            if blocked:
                run.emit({"type": "blocked", "tool": tool_name, "reason": reason})
                return {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": reason,
                    }
                }
            return {}

        return hook

    async def _execute(self, run: Run, prompt: str, images: list[str]) -> None:
        conv = store.get_conversation(run.conv_id)
        if not conv:
            run.status = "error"
            run.emit({"type": "error", "message": "conversation not found"})
            return
        project_path = conv["project_path"]
        resume = conv.get("claude_session_id") or None
        model = conv.get("model")

        full_prompt = prompt
        if images:
            refs = "\n".join(images)
            full_prompt += (
                "\n\n[The user attached image file(s). View them with the Read tool:]\n" + refs
            )

        dg = digest.build_digest(project_path)
        opt_kwargs = dict(
            cwd=project_path,
            resume=resume,
            permission_mode="bypassPermissions",
            include_partial_messages=True,
            system_prompt={"type": "preset", "preset": "claude_code", "append": dg},
            setting_sources=["project", "user"],
            hooks={"PreToolUse": [HookMatcher(hooks=[self._safety_hook(run)])]},
        )
        if model:
            opt_kwargs["model"] = model
        if config.CLAUDE_CLI.exists():
            opt_kwargs["cli_path"] = str(config.CLAUDE_CLI)
        options = ClaudeAgentOptions(**opt_kwargs)

        text_parts: list[str] = []
        displayed = ""                 # text already shown to the client (deltas)
        turn_events: list[dict] = []   # tool_use / tool_result / compact, in order
        cost = None
        tokens = None
        new_session = resume

        async with _sem:
            client = ClaudeSDKClient(options=options)
            run.client = client
            try:
                await client.connect()
                await client.query(full_prompt)
                async for msg in client.receive_response():
                    sid = getattr(msg, "session_id", None)
                    if sid:
                        new_session = sid

                    if isinstance(msg, StreamEvent):
                        ev = msg.event or {}
                        if ev.get("type") == "content_block_delta":
                            delta = ev.get("delta", {})
                            dt = delta.get("type")
                            if dt == "text_delta":
                                txt = delta.get("text", "")
                                if txt:
                                    displayed += txt
                                    run.emit({"type": "text", "delta": txt})
                            elif dt == "thinking_delta":
                                run.emit({"type": "thinking", "delta": delta.get("thinking", "")})

                    elif isinstance(msg, AssistantMessage):
                        for blk in msg.content:
                            if isinstance(blk, TextBlock):
                                text_parts.append(blk.text)
                                # Reconcile: emit any text not already streamed live
                                # (resumed turns sometimes skip text deltas).
                                auth = "".join(text_parts)
                                if len(auth) > len(displayed) and auth.startswith(displayed):
                                    suffix = auth[len(displayed):]
                                    displayed = auth
                                    run.emit({"type": "text", "delta": suffix})
                            elif isinstance(blk, ToolUseBlock):
                                e = {"type": "tool_use", "id": blk.id, "name": blk.name, "input": blk.input}
                                turn_events.append(e)
                                run.emit(e)
                            elif isinstance(blk, ThinkingBlock):
                                pass  # streamed live; not persisted

                    elif isinstance(msg, UserMessage):
                        content = msg.content
                        if isinstance(content, list):
                            for blk in content:
                                if isinstance(blk, ToolResultBlock):
                                    e = {
                                        "type": "tool_result",
                                        "tool_use_id": blk.tool_use_id,
                                        "content": _result_text(blk.content),
                                        "is_error": bool(blk.is_error),
                                    }
                                    turn_events.append(e)
                                    run.emit(e)

                    elif isinstance(msg, SystemMessage):
                        if (msg.subtype or "").startswith("compact"):
                            e = {"type": "compact"}
                            turn_events.append(e)
                            run.emit(e)

                    elif isinstance(msg, ResultMessage):
                        cost = msg.total_cost_usd
                        usage = msg.usage or {}
                        if isinstance(usage, dict):
                            tokens = usage.get("input_tokens", 0) + usage.get("output_tokens", 0)
                        run.emit({
                            "type": "result",
                            "cost": cost,
                            "num_turns": msg.num_turns,
                            "duration_ms": msg.duration_ms,
                            "is_error": msg.is_error,
                        })

                # context budget snapshot
                try:
                    cu = await client.get_context_usage()
                    if cu:
                        run.emit({
                            "type": "context",
                            "totalTokens": cu.get("totalTokens"),
                            "maxTokens": cu.get("maxTokens"),
                            "percentage": cu.get("percentage"),
                            "autoCompact": cu.get("isAutoCompactEnabled"),
                        })
                except Exception:
                    pass

                if run.status != "stopped":
                    run.status = "done"
            except Exception as e:  # noqa: BLE001
                run.status = "error"
                run.emit({"type": "error", "message": f"{type(e).__name__}: {e}"})
            finally:
                try:
                    await client.disconnect()
                except Exception:
                    pass

        # persist + notify
        if new_session and new_session != resume:
            store.set_session_id(run.conv_id, new_session)
        final_text = (displayed or "\n\n".join(t for t in text_parts if t)).strip()
        if final_text or turn_events:
            store.add_message(
                run.conv_id, "assistant", final_text,
                meta={"events": turn_events, "cost": cost, "tokens": tokens, "status": run.status},
            )
        run.emit({"type": "status", "state": run.status})
        run.emit({"type": "done"})

        # push only if nobody is actively watching this run
        if not run.subscribers:
            title = conv.get("title") or "Pocket Claude"
            n_tools = sum(1 for e in turn_events if e["type"] == "tool_use")
            verb = "stopped" if run.status == "stopped" else ("hit an error" if run.status == "error" else "finished")
            body = (final_text[:120] or f"Task {verb}.") if run.status == "done" else f"Task {verb}."
            if n_tools:
                body = f"{body}  ·  {n_tools} tool call(s)"
            try:
                push.broadcast(f"✅ {title}" if run.status == "done" else f"⚠️ {title}",
                               body, url=f"/?c={run.conv_id}", tag=f"conv-{run.conv_id}")
            except Exception:
                pass


manager = RunManager()
