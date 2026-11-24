# Forget the Thought, Repeat the Action

Analysis code and data for the paper *Forget the Thought, Repeat the Action: Stripping thoughts from the tool-call history makes Gemma 4 stop reasoning, repeat its own tool calls, and solve fewer tasks* (Gemma 4 Developer Agent Paper Track, Kaggle, 2026).

## Contents

| File | What it does |
|---|---|
| `analysis/traces.py` | Loads the agent traces (ATIF v1.7), flags exact and sterile repeats, estimates reasoning tokens per call and marks bare calls. |
| `analysis/analyze.py` | Computes the numbers reported in the paper (tables, McNemar and sign tests, sterile repeats, calibration) and writes `analysis/out/metrics.json`. |
| `analysis/figures.py` | Draws Figures 1–5. |
| `analysis/release.py` | Builds `data/` and `agents/` from my raw runs. |
| `analysis/out/metrics.json` | Output of `analyze.py` on the runs used in the paper. |
| `data/` | Traces, per-task results and per-call metrics of the 16 runs. See `data/README.md`. |
| `agents/` | Configs and prompts of the agents in the paper. See `agents/README.md`. |
| `tools/g4da_history.py` | The history-rewriting patch of the mechanism arms (§4). |

## Data

Competition data cannot be redistributed. The traces keep everything the agents did, but not the competition harness's task template: only the problem statement stays. The 49 tasks come from public commits of google/capirca and google/mobly, not from the competition. The one run on the competition's own tasks is released as numbers only. Details in `data/README.md`.

## Running

Python 3.9+; `matplotlib` for the figures. The scripts read the raw traces in `../gemma-4-developer-agent/runs/<run>/results/` when they are there (paths in `RUN_INFO`, `traces.py`) and `data/` otherwise.

```
python analysis/analyze.py    # prints every table and writes analysis/out/metrics.json
python analysis/figures.py    # writes writeup/figures/*.png
```

`TRACES=released python analysis/analyze.py` reads only `data/` and writes the same `metrics.json`, byte for byte.

## License

Code: Apache 2.0. Code from capirca and mobly in the traces stays under its own license (Apache 2.0).
