# Agents

Configs and prompts of the agents in the paper, in the format of the competition's `adk_submission` kit.

| Folder | Paper | Differs from `thoughts-kept` in |
|---|---|---|
| `thoughts-kept` | single agent, thoughts kept | — |
| `thoughts-stripped` | single agent, thoughts stripped | `include_thoughts: false` |
| `thoughts-off` | single agent, thinking off | `thinking_budget: 0` |
| `thoughts-last1`, `thoughts-placeholder` | mechanism arms (§4) | nothing; the history is rewritten by `tools/g4da_history.py`, installed in the evaluation notebook |
| `thoughts-kept-12b`, `thoughts-stripped-12b` | Gemma 4 12B (§3.5) | the model (and `include_thoughts` for the stripped one) |
| `parallel-v4`, `parallel-v5` | parallel engineers (§2.3) | another architecture; v5 is v4 with `include_thoughts: true` in each engineer's sampling config |

The single agent is flexonafft's [Budget-Aware Coding Agent v2](https://www.kaggle.com/code/flexonafft/gemma-4-budget-aware-coding-agent-v2) (version 10, 0.22 on the public leaderboard), released on Kaggle under Apache 2.0. `thoughts-kept` is that agent unchanged; the other arms change only what the table says.
