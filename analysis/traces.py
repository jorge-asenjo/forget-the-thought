"""Shared loader for the agent traces of ../gemma-4-developer-agent/runs.

A result directory holds task_results.jsonl and traces/trace_<task>.json (ATIF-v1.7). Single-agent runs keep it in
runs/<run>/results/; sessions that evaluate several agents back to back keep one per agent in
runs/<run>/results/<agent>/.
One "LLM call" is one agent step with a `metrics` block. A call can carry several tool calls.
"""

from __future__ import annotations

import collections
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
RUNS = ROOT.parent / "gemma-4-developer-agent" / "runs"

ENGINEERS = {"engineer_a", "engineer_b", "engineer_c"}
BASE = {"swe_agent"}

# key -> result dir (relative to RUNS), label, roles acting as the coding agent, thought policy, task set, architecture
# policy: "kept" (include_thoughts true), "stripped" (false, thinking budget 4096), "off" (thinking budget 0)
RUN_INFO = {
    "base-dev32": dict(path="kaggle-eval-baseline-v2/results", roles=BASE, policy="kept", tasks="dev-32", arch="single", date="1-nov"),
    "base-kept-1nov": dict(path="kaggle-eval-bench-baseline/results", roles=BASE, policy="kept", tasks="mirror-49", arch="single", date="1-nov"),
    "par-v0-smoke": dict(path="kaggle-parallel-v0-smoke/results", roles=ENGINEERS, policy="kept", tasks="smoke-8", arch="parallel-shared", date="1-nov"),
    "par-v1-smoke": dict(path="kaggle-parallel-v1-smoke/results", roles=ENGINEERS, policy="stripped", tasks="smoke-8", arch="parallel", date="1-nov"),
    "par-v2-smoke": dict(path="kaggle-parallel-v2-smoke/results", roles=ENGINEERS, policy="stripped", tasks="smoke-8", arch="parallel", date="1-nov"),
    "par-v3-smoke": dict(path="kaggle-parallel-v3-smoke/results", roles=ENGINEERS, policy="stripped", tasks="smoke-8", arch="parallel", date="2-nov"),
    "par-v4-smoke": dict(path="kaggle-parallel-v4-smoke/results", roles=ENGINEERS, policy="stripped", tasks="smoke-8", arch="parallel", date="2-nov"),
    "par-v4-stripped": dict(path="kaggle-parallel-v4-bench/results", roles=ENGINEERS, policy="stripped", tasks="mirror-49", arch="parallel", date="2-nov"),
    # 12-nov controlled runs (only the thought policy differs inside each group)
    "base-stripped": dict(path="kaggle-thoughts-ab/results/thoughts-stripped", roles=BASE, policy="stripped", tasks="mirror-49", arch="single", date="12-nov"),
    "base-kept": dict(path="kaggle-thoughts-ab/results/thoughts-kept", roles=BASE, policy="kept", tasks="mirror-49", arch="single", date="12-nov"),
    "base-off": dict(path="kaggle-thoughts-ab/results/thoughts-off", roles=BASE, policy="off", tasks="mirror-49", arch="single", date="12-nov"),
    "par-v5-kept": dict(path="kaggle-parallel-v5-bench/results", roles=ENGINEERS, policy="kept", tasks="mirror-49", arch="parallel", date="12-nov"),
    # 12-nov, second model size: Gemma 4 12B, same single agent
    "base12-stripped": dict(path="kaggle-thoughts-12b/results/thoughts-stripped-12b", roles=BASE, policy="stripped", tasks="mirror-49", arch="single-12b", date="12-nov"),
    "base12-kept": dict(path="kaggle-thoughts-12b/results/thoughts-kept-12b", roles=BASE, policy="kept", tasks="mirror-49", arch="single-12b", date="12-nov"),
    # 12-nov, mechanism arms (history rewritten in the eval notebook by tools/g4da_history.py; not a valid submission)
    "base-last1": dict(path="kaggle-thoughts-mech/results/thoughts-last1", roles=BASE, policy="last1", tasks="mirror-49", arch="single", date="12-nov"),
    "base-placeholder": dict(path="kaggle-thoughts-mech/results/thoughts-placeholder", roles=BASE, policy="placeholder", tasks="mirror-49", arch="single", date="12-nov"),
}

# Tokens that a bare tool call costs, estimated from its serialized arguments (calibrated in analyze.calibrate()).
CHARS_PER_TOKEN = 3.0
CALL_OVERHEAD = 12
BARE = 20  # estimated reasoning tokens at or below this = a call emitted with (almost) no reasoning
PLACEHOLDER = "(The reasoning for this step has been removed from the history.)"  # tools/g4da_history.py


def available() -> list[str]:
    return [k for k, v in RUN_INFO.items() if (RUNS / v["path"] / "task_results.jsonl").exists()]


def load_results(key: str) -> dict:
    out = {}
    for line in (RUNS / RUN_INFO[key]["path"] / "task_results.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        out[r["instance_id"]] = r
    return out


def call_key(tc: dict) -> str:
    return tc["function_name"] + " " + json.dumps(tc.get("arguments") or {}, sort_keys=True, ensure_ascii=False)


def call_tokens(tool_calls: list) -> float:
    """Rough token cost of emitting these tool calls with no reasoning."""
    return sum(CALL_OVERHEAD + len(json.dumps(tc.get("arguments") or {}, ensure_ascii=False)) / CHARS_PER_TOKEN
               for tc in tool_calls)


_CACHE: dict = {}


def sessions(key: str) -> list[dict]:
    """One record per (task, role) session with its ordered LLM calls; repeats already flagged."""
    if key in _CACHE:
        return _CACHE[key]
    roles = RUN_INFO[key]["roles"]
    out = []
    for f in sorted((RUNS / RUN_INFO[key]["path"] / "traces").glob("trace_*.json")):
        task = f.stem.removeprefix("trace_")
        t = json.loads(f.read_text(encoding="utf-8"))
        by_role = collections.defaultdict(list)
        overflow = 0
        for s in t["steps"]:
            obs = json.dumps(s.get("observation") or "")
            if "ContextWindowExceededError" in obs:
                overflow += 1
            a = (s.get("extra") or {}).get("author")
            if a not in roles or not s.get("metrics"):
                continue
            tcs = s.get("tool_calls") or []
            ct = s["metrics"]["completion_tokens"]
            by_role[a].append({
                "completion": ct,
                "prompt": s["metrics"]["prompt_tokens"],
                "tool_calls": tcs,
                "keys": [call_key(tc) for tc in tcs],
                "reasoning_est": ct - call_tokens(tcs),
                "visible_chars": len(s.get("message") or ""),
                "message": (s.get("message") or "")[:400],  # thought text when thoughts are kept (event_type thinking)
                "obs": hash(json.dumps((s.get("observation") or {}).get("content") if isinstance(s.get("observation"), dict) else s.get("observation"), sort_keys=True, ensure_ascii=False)),
                "elapsed": (s.get("extra") or {}).get("elapsed_s"),
            })
        for role, calls in by_role.items():
            mark_repeats(calls)
            out.append({"task": task, "role": role, "calls": calls, "trace_overflow": overflow})
    _CACHE[key] = out
    return out


def mark_repeats(calls: list[dict]) -> None:
    """Flag each tool call that exactly repeats an earlier tool call of the same session."""
    seen = collections.Counter()
    last_obs = {}
    for c in calls:
        c["repeat_flags"] = []
        c["sterile_flags"] = []  # exact repeat whose result equals the result of the previous identical call
        for k in c["keys"]:
            c["repeat_flags"].append(seen[k] > 0)
            c["sterile_flags"].append(seen[k] > 0 and last_obs.get(k) == c.get("obs"))
            seen[k] += 1
            last_obs[k] = c.get("obs")
        # a thought that is only the copied placeholder of tools/g4da_history.py carries no reasoning
        c["bare"] = c["reasoning_est"] <= BARE or c.get("message", "").strip() == PLACEHOLDER
