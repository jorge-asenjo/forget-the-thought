"""Shared loader for the agent traces, raw (../gemma-4-developer-agent/runs) or as released in data/.

A raw result directory holds task_results.jsonl and traces/trace_<task>.json (ATIF-v1.7). Single-agent runs keep it
in runs/<run>/results/; sessions that evaluate several agents back to back keep one per agent in
runs/<run>/results/<agent>/.
The released copy (data/runs/<key>/, built by release.py) holds task_results.jsonl and traces.jsonl.gz, one redacted
trace per line. Runs on competition tasks have no traces there; their sessions are rebuilt from data/calls.csv.gz.
One "LLM call" is one agent step with a `metrics` block. A call can carry several tool calls.
"""

from __future__ import annotations

import collections
import csv
import gzip
import hashlib
import json
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
RUNS = ROOT.parent / "gemma-4-developer-agent" / "runs"
DATA = ROOT / "data"
CALLS = DATA / "calls.csv.gz"
# TRACES=raw reads ../gemma-4-developer-agent/runs, TRACES=released reads data/; auto (default) prefers raw.
SOURCE = os.environ.get("TRACES", "auto")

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


def result_dir(key: str) -> pathlib.Path:
    raw = RUNS / RUN_INFO[key]["path"]
    if SOURCE == "raw" or (SOURCE == "auto" and (raw / "task_results.jsonl").exists()):
        return raw
    return DATA / "runs" / key


def available() -> list[str]:
    return [k for k in RUN_INFO if (result_dir(k) / "task_results.jsonl").exists()]


def load_results(key: str) -> dict:
    out = {}
    for line in (result_dir(key) / "task_results.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        out[r["instance_id"]] = r
    return out


def call_key(tc: dict) -> str:
    return tc["function_name"] + " " + json.dumps(tc.get("arguments") or {}, sort_keys=True, ensure_ascii=False)


def call_tokens(tool_calls: list) -> float:
    """Rough token cost of emitting these tool calls with no reasoning."""
    return sum(CALL_OVERHEAD + len(json.dumps(tc.get("arguments") or {}, ensure_ascii=False)) / CHARS_PER_TOKEN
               for tc in tool_calls)


def digest(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def obs_digest(step: dict) -> str:
    o = step.get("observation")
    return digest(json.dumps(o.get("content") if isinstance(o, dict) else o, sort_keys=True, ensure_ascii=False))


def traces(key: str):
    """(task, ATIF trace) pairs in task order."""
    d = result_dir(key)
    if (d / "traces").is_dir():
        for f in sorted((d / "traces").glob("trace_*.json")):
            yield f.stem.removeprefix("trace_"), json.loads(f.read_text(encoding="utf-8"))
    elif (d / "traces.jsonl.gz").exists():
        with gzip.open(d / "traces.jsonl.gz", "rt", encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                yield r["task"], r["trace"]


def has_traces(key: str) -> bool:
    d = result_dir(key)
    return (d / "traces").is_dir() or (d / "traces.jsonl.gz").exists()


_CACHE: dict = {}


def sessions(key: str) -> list[dict]:
    """One record per (task, role) session with its ordered LLM calls; repeats already flagged."""
    if key in _CACHE:
        return _CACHE[key]
    if not has_traces(key):
        _CACHE[key] = sessions_from_calls(key)
        return _CACHE[key]
    roles = RUN_INFO[key]["roles"]
    out = []
    for task, t in traces(key):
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
                "obs": obs_digest(s),
                "elapsed": (s.get("extra") or {}).get("elapsed_s"),
            })
        for role, calls in by_role.items():
            mark_repeats(calls)
            out.append({"task": task, "role": role, "calls": calls, "trace_overflow": overflow})
    _CACHE[key] = out
    return out


def sessions_from_calls(key: str) -> list[dict]:
    """Sessions rebuilt from the per-call table, for runs whose traces are not released (no text)."""
    by = {}
    with gzip.open(CALLS, "rt", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["run"] != key:
                continue
            s = by.setdefault((r["task"], r["role"]), {"task": r["task"], "role": r["role"], "calls": [],
                                                       "trace_overflow": int(r["trace_overflow"])})
            s["calls"].append({
                "completion": int(r["completion_tokens"]),
                "prompt": int(r["prompt_tokens"]),
                "keys": r["call_keys"].split(),
                "reasoning_est": float(r["reasoning_est"]) if "." in r["reasoning_est"] else int(r["reasoning_est"]),
                "visible_chars": int(r["message_chars"]),
                "message": PLACEHOLDER if r["placeholder_thought"] == "1" else "",
                "obs": r["obs_digest"],
                "elapsed": float(r["elapsed_s"]) if r["elapsed_s"] else None,
            })
    out = list(by.values())
    for s in out:
        mark_repeats(s["calls"])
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
