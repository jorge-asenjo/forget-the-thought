"""Figures for the writeup. Usage: python analysis/figures.py  ->  writeup/figures/*.png

Uses the controlled 12-nov runs when they exist and falls back to the 1/2-nov runs otherwise.
"""

from __future__ import annotations

import collections
import json
import statistics

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from traces import ROOT, available, load_results, sessions  # noqa: E402
import analyze  # noqa: E402

FIG = ROOT / "writeup" / "figures"

# Validated with dataviz/scripts/validate_palette.js (light): blue, orange; gray for the "no thinking" arm.
INK, INK2, MUTED, GRID, SURFACE = "#0b0b0b", "#52514e", "#8a8985", "#e4e3df", "#ffffff"
COLOR = {"kept": "#2a78d6", "stripped": "#eb6834", "off": "#6f6e69", "last1": "#1baf7a", "placeholder": "#6250d6"}
NAME = {"kept": "thoughts kept", "stripped": "thoughts stripped", "off": "thinking off",
        "last1": "last thought only", "placeholder": "placeholder thoughts"}

plt.rcParams.update({
    "font.family": "Segoe UI", "font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.titlesize": 11, "axes.titleweight": "semibold", "axes.titlecolor": INK, "axes.titlelocation": "left",
})


def binned(key, field, width=2, max_idx=40, min_n=10):
    """Per-bin proportion of calls with the property, pooled over sessions."""
    num, den = collections.Counter(), collections.Counter()
    for s in sessions(key):
        for i, c in enumerate(s["calls"][:max_idx]):
            if field == "reasons":
                v = not c["bare"]
            else:
                if not c["keys"]:
                    continue
                v = any(c["repeat_flags"])
            b = i // width
            num[b] += v
            den[b] += 1
    xs, ys = [], []
    for b in sorted(den):
        if den[b] >= min_n:
            xs.append(b * width + (width - 1) / 2 + 1)  # 1-based call number at the bin centre
            ys.append(100 * num[b] / den[b])
    return xs, ys


def label_end(ax, xs, ys, text, color, dy=0):
    ax.annotate(text, (xs[-1], ys[-1]), xytext=(6, dy), textcoords="offset points", color=INK, fontsize=9,
                va="center", ha="left")


def fig_dynamics(arms, fname, title_suffix, max_idx):
    """Two small multiples sharing the x-axis: share of calls that reason, share of calls that repeat."""
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.5), sharex=True)
    for ax, field, title in [(axes[0], "reasons", "Calls that reason before acting"),
                             (axes[1], "repeat", "Calls that exactly repeat an earlier tool call")]:
        ends = []
        for key, policy in arms:
            xs, ys = binned(key, field, max_idx=max_idx)
            ax.plot(xs, ys, color=COLOR[policy], lw=2, marker="o", ms=4.5, mec=SURFACE, mew=1.2, zorder=3)
            ends.append((xs, ys, NAME[policy], COLOR[policy]))
        # direct labels at the line ends, spread so that no two are closer than GAP percentage points
        GAP = 7.5
        ends.sort(key=lambda e: e[1][-1])
        pos = []
        for xs, ys, text, color in ends:
            y = max(ys[-1], 3.5)
            pos.append(max(y, pos[-1] + GAP) if pos else y)
        over = pos[-1] - 97 if pos else 0
        if over > 0:
            pos = [p - over for p in pos]
            for i in range(len(pos) - 2, -1, -1):
                pos[i] = min(pos[i], pos[i + 1] - GAP)
        for (xs, ys, text, color), y in zip(ends, pos):
            ax.annotate(text, (xs[-1], ys[-1]), xytext=(xs[-1] + 0.8, y), textcoords="data", color=INK,
                        fontsize=9, va="center", ha="left")
        ax.set_ylim(0, 100)
        ax.set_xlim(0, max_idx + 1)
        ax.set_xticks([1] + list(range(10, max_idx + 1, 10)))
        ax.set_yticks([0, 25, 50, 75, 100])
        ax.set_yticklabels(["0%", "25%", "50%", "75%", "100%"])
        ax.set_xlabel("LLM call number within the session")
        ax.set_title(title)
    fig.suptitle(title_suffix, x=0.01, ha="left", fontsize=9, color=INK2, y=0.02, va="bottom")
    fig.tight_layout(rect=(0, 0.05, 0.93, 1))
    fig.savefig(FIG / fname, dpi=200)
    plt.close(fig)


def fig_max_repeat(arms, fname):
    """Per task: how many times its most-repeated tool call was issued (dot strip, log scale)."""
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    for j, (key, policy, label) in enumerate(arms):
        best = collections.defaultdict(int)
        for s in sessions(key):
            cnt = collections.Counter(k for c in s["calls"] for k in c["keys"])
            if cnt:
                best[s["task"]] = max(best[s["task"]], max(cnt.values()))
        vals = sorted(best.values())
        # deterministic jitter so overlapping dots stay visible
        ys = [j + ((i * 0.61803) % 1 - 0.5) * 0.42 for i in range(len(vals))]
        ax.scatter(vals, ys, s=26, color=COLOR[policy], edgecolor=SURFACE, linewidth=1.0, zorder=3)
        med = statistics.median(vals)
        ax.plot([med, med], [j - 0.3, j + 0.3], color=INK, lw=1.5, zorder=4)
        ax.annotate(f"median {med:g}, max {max(vals)}", (max(vals), j), xytext=(8, 0), textcoords="offset points",
                    va="center", fontsize=9, color=INK)
    ax.set_xscale("log")
    ax.set_xticks([1, 2, 5, 10, 20, 50, 100])
    ax.set_xticklabels(["1", "2", "5", "10", "20", "50", "100"])
    ax.set_xlim(0.8, 400)
    ax.set_yticks(range(len(arms)))
    ax.set_yticklabels([a[2] for a in arms])
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("issues of the single most-repeated tool call in the task (log scale)")
    ax.set_title("One dot per task")
    fig.tight_layout()
    fig.savefig(FIG / fname, dpi=200)
    plt.close(fig)


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    have = set(available())
    if {"base-kept", "base-stripped"} <= have:
        arms = [("base-kept", "kept"), ("base-stripped", "stripped")] + ([("base-off", "off")] if "base-off" in have else [])
        fig_dynamics(arms, "fig1_single_agent.png",
                     "Single agent (0.22 baseline), 49 mirror-bench tasks, same session; only the thought policy differs.", 28)
    else:
        print("controlled single-agent runs not available yet")
    if {"base12-kept", "base12-stripped"} <= have:
        fig_dynamics([("base12-kept", "kept"), ("base12-stripped", "stripped")], "fig4_12b.png",
                     "Gemma 4 12B, single agent, 49 mirror-bench tasks, same session; only the thought policy differs.", 28)
    if {"base-last1", "base-placeholder"} <= have:
        fig_dynamics([("base-kept", "kept"), ("base-stripped", "stripped"), ("base-last1", "last1"),
                      ("base-placeholder", "placeholder")], "fig5_mechanism.png",
                     "Gemma 4 31B, single agent, 49 tasks. Kept and stripped from Figure 1; the two new arms ran in a later session.", 28)
    par = [("base-kept-1nov", "kept"), ("par-v4-stripped", "stripped")]
    if "par-v5-kept" in have:
        par = [("par-v5-kept", "kept"), ("par-v4-stripped", "stripped")]
        fig_dynamics(par, "fig2_parallel.png",
                     "Three parallel engineers per task (147 sessions per arm), 49 mirror-bench tasks; v4 vs v5 differ only in the thought policy.", 40)
    else:
        fig_dynamics(par, "fig2_observational.png",
                     "Observational: single agent with thoughts kept (49 sessions) vs. parallel engineers with thoughts stripped (147 sessions).", 40)
    strip = []
    for key, pol, lab in [("base-kept", "kept", "single, kept"), ("base-stripped", "stripped", "single, stripped"),
                          ("base-off", "off", "single, thinking off"),
                          ("par-v5-kept", "kept", "parallel, kept"), ("par-v4-stripped", "stripped", "parallel, stripped")]:
        if key in have:
            strip.append((key, pol, lab))
    fig_max_repeat(strip[::-1], "fig3_max_repeat.png")
    print("figures in", FIG)


if __name__ == "__main__":
    main()
