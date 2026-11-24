# Data

The traces and per-call metrics behind the paper, built from my raw runs with `python analysis/release.py`.

| File | What it holds |
|---|---|
| `runs/<run>/task_results.jsonl` | One line per task: resolved, patch size, test exit code, error, duration, tool calls and LLM calls. All 16 runs. |
| `runs/<run>/traces.jsonl.gz` | The agent traces (ATIF v1.7), one task per line as `{"task": ..., "trace": ...}`. The 15 runs on the 49 capirca/mobly tasks. |
| `calls.csv.gz` | One row per LLM call (20,360 rows, all 16 runs). Columns below. |
| `tasks.jsonl` | The 49 tasks: repository, fix commit, date and problem statement. |

Run keys are the ones in `RUN_INFO` (`analysis/traces.py`), which also gives each run's thought policy, agent and date.

## What was removed

Competition data cannot be redistributed, so:

- **The harness's task message.** Every trace starts with a message written by the competition harness (budget, environment rules, instructions and a tree of the repository) that wraps the problem statement. Only the problem statement is kept.
- **The system prompt and the harness's nudges.** The system prompt is replaced by a pointer to its file in `agents/`, and the harness's continuation nudges ("token limit reached") by a marker. Every changed step carries `extra.redacted`.
- **The run on the competition's tasks.** `base-dev32` ran on 32 public tasks of the competition (fastapi, rich, requests, httpx). It has no traces here, only `task_results.jsonl` and its rows in `calls.csv.gz`, where tool calls and tool outputs are reduced to hashes. The paper does not use it; it is here so that `metrics.json` can be rebuilt in full.

Nothing else was cut. Agent steps keep their thoughts (when the policy keeps them), tool calls and tool outputs as the harness logged them.

## The 49 tasks

They come from 2025–2026 commits of [google/capirca](https://github.com/google/capirca) (27) and [google/mobly](https://github.com/google/mobly) (22), both Apache 2.0. I built them myself, so they are not competition data: the problem statement is the commit description, and every task passes with the commit's patch and fails without it in the competition sandbox. Code from both repositories appears in the tool outputs and stays under their license.

## `calls.csv.gz`

| Column | Meaning |
|---|---|
| `run`, `policy`, `task`, `role` | Run key, thought policy, task and agent role (`swe_agent`, or `engineer_a/b/c` in the parallel runs). |
| `call` | 1-based index of the LLM call within the (task, role) session. |
| `prompt_tokens`, `completion_tokens` | As counted by vLLM. Completion tokens include thinking, even when the thought is not stored. |
| `tool_calls` | Tool calls emitted by this LLM call. |
| `reasoning_est` | Completion tokens minus the estimated cost of the tool calls (§2.4 of the paper). |
| `bare` | 1 if `reasoning_est` ≤ 20 or the thought is only the copied placeholder. |
| `exact_repeats`, `sterile_repeats` | Tool calls identical to an earlier one in the session; sterile ones also got the same output as last time. |
| `message_chars` | Length of the step's text (the thought, when kept). |
| `placeholder_thought` | 1 if the thought is exactly the placeholder sentence of `tools/g4da_history.py`. |
| `elapsed_s`, `trace_overflow` | Seconds since the session started; context-window errors in the task's trace. |
| `call_keys`, `obs_digest` | First 16 hex characters of the SHA-1 of each tool call (name and arguments) and of its output. Equal digests mean equal calls or outputs. |

## Reproducing the paper

```
TRACES=released python analysis/analyze.py
```

reads only this folder and writes `analysis/out/metrics.json` byte for byte as committed.
