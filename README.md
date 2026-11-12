# Forget the Thought, Repeat the Action

Analysis code for the paper *Forget the Thought, Repeat the Action: Stripping thoughts from the tool-call history makes Gemma 4 stop reasoning, repeat its own tool calls, and solve fewer tasks* (Gemma 4 Developer Agent Paper Track, Kaggle, 2026).

## Contents

| File | What it does |
|---|---|
| `analysis/traces.py` | Loads the agent traces (ATIF v1.7), flags exact and sterile repeats, estimates reasoning tokens per call and marks bare calls. |
| `analysis/analyze.py` | Computes the numbers reported in the paper (tables, McNemar and sign tests, sterile repeats, calibration) and writes `analysis/out/metrics.json`. |
| `analysis/figures.py` | Draws Figures 1–5. |
| `analysis/out/metrics.json` | Output of `analyze.py` on the runs used in the paper. |

## Not here yet

The traces, per-call metrics, agent configs and the history-rewriting patch are available on request and will be released after the main competition closes on 2 December 2026. Until then, the numbers in the paper can be checked against `metrics.json`. Competition data cannot be redistributed.

## Running

Python 3.9+; `matplotlib` for the figures. The scripts expect the traces in `../gemma-4-developer-agent/runs/<run>/results/` (paths in `RUN_INFO`, `traces.py`).

```
python analysis/analyze.py    # prints every table and writes analysis/out/metrics.json
python analysis/figures.py    # writes writeup/figures/*.png
```

## License

Apache 2.0.
