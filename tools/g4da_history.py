"""Experimental thought-history policies (for the paper only; not a valid submission).

When include_thoughts is true, the harness sends earlier thoughts to vLLM in the `reasoning` (and
`reasoning_content`) field of each assistant message. This patch wraps lite_llm._get_completion_inputs (as
adk_submission does) and rewrites those fields right before the request is sent:

- POLICY = None: no change (thoughts kept).
- POLICY = 'last1': only the latest assistant message keeps its thought; earlier ones lose it.
- POLICY = 'placeholder': every earlier thought is replaced by a fixed sentence with no content.

Set per arm from the run cell: g4da_history.POLICY = HISTORY.get(name).
"""

from __future__ import annotations

import functools
import inspect

POLICY: str | None = None
PLACEHOLDER = "(The reasoning for this step has been removed from the history.)"
STATS = {"requests": 0, "rewritten": 0}

_FIELDS = ("reasoning", "reasoning_content")


def _has_thought(m) -> bool:
    return isinstance(m, dict) and m.get("role") == "assistant" and any(m.get(f) for f in _FIELDS)


def rewrite(messages) -> None:
    """Apply POLICY in place to a list of OpenAI-style message dicts."""
    if POLICY is None or not isinstance(messages, list):
        return
    STATS["requests"] += 1
    assistant = [i for i, m in enumerate(messages) if isinstance(m, dict) and m.get("role") == "assistant"]
    if not assistant:
        return
    last = assistant[-1]
    for i in assistant:
        m = messages[i]
        if not _has_thought(m):
            continue
        if POLICY == "last1":
            if i == last:
                continue
            for f in _FIELDS:
                m.pop(f, None)
        elif POLICY == "placeholder":
            for f in _FIELDS:
                if f in m:
                    m[f] = PLACEHOLDER
            m.setdefault("reasoning", PLACEHOLDER)
        else:
            raise ValueError(f"unknown POLICY {POLICY!r}")
        STATS["rewritten"] += 1


def install() -> bool:
    from google.adk.models import lite_llm

    orig = lite_llm._get_completion_inputs
    if getattr(orig, "_g4da_history_patched", False):
        return False
    if inspect.iscoroutinefunction(orig):
        @functools.wraps(orig)
        async def patched(*args, **kwargs):
            res = await orig(*args, **kwargs)
            if isinstance(res, tuple) and res:
                rewrite(res[0])
            return res
    else:
        @functools.wraps(orig)
        def patched(*args, **kwargs):
            res = orig(*args, **kwargs)
            if isinstance(res, tuple) and res:
                rewrite(res[0])
            return res
    patched._g4da_history_patched = True
    lite_llm._get_completion_inputs = patched
    return True
