"""Thought retention vs. thought stripping in Gemma 4 31B coding agents: metrics from the Kaggle runs.

Usage: python analysis/analyze.py  ->  prints tables and writes analysis/out/metrics.json
(TRACES=released reads only the released data in data/; see traces.py)
"""

from __future__ import annotations

import collections
import json
import math
import statistics
import sys

from traces import PLACEHOLDER, RUN_INFO, ROOT, available, has_traces, load_results, sessions

OUT = ROOT / "analysis" / "out"


def calibrate(key="par-v4-stripped"):
    """Residual completion tokens of late stripped calls (index >= 10)."""
    res = sorted(c["reasoning_est"] for s in sessions(key) for c in s["calls"][10:] if c["keys"])
    return {"n": len(res), "p10": res[len(res) // 10], "p50": res[len(res) // 2], "p90": res[9 * len(res) // 10]}


def wilson(k, n, z=1.96):
    if n == 0:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def run_metrics(key: str) -> dict:
    info = RUN_INFO[key]
    res = load_results(key)
    ss = sessions(key)
    n_calls = n_tc = n_rep = bare = 0
    comp, reason, prompt10 = [], [], []
    max_rep_by_task = collections.defaultdict(int)
    overflow_tasks = set()
    sess_rep_share = []
    for s in ss:
        counts = collections.Counter(k for c in s["calls"] for k in c["keys"])
        if counts:
            max_rep_by_task[s["task"]] = max(max_rep_by_task[s["task"]], max(counts.values()))
        if s["trace_overflow"]:
            overflow_tasks.add(s["task"])
        r = t = 0
        for i, c in enumerate(s["calls"]):
            n_calls += 1
            comp.append(c["completion"])
            reason.append(max(0.0, c["reasoning_est"]))
            bare += c["bare"]
            n_tc += len(c["keys"])
            n_rep += sum(c["repeat_flags"])
            r += sum(c["repeat_flags"])
            t += len(c["keys"])
            if i == 10:
                prompt10.append(c["prompt"])
        if t:
            sess_rep_share.append(r / t)
    lo, hi = wilson(n_rep, n_tc)
    durs = [r["duration_seconds"] for r in res.values()]
    return {
        "key": key, **{k: v for k, v in info.items() if k != "roles"},
        "n_tasks": len(res), "resolved": sum(r["resolved"] for r in res.values()),
        "resolved_ids": sorted(i for i, r in res.items() if r["resolved"]),
        "empty_patch": sum(not r.get("agent_patch_size") for r in res.values()),
        "sessions": len(ss), "llm_calls": n_calls, "tool_calls": n_tc,
        "repeat_rate": n_rep / n_tc if n_tc else 0, "repeat_ci": [lo, hi], "repeats": n_rep,
        "median_session_repeat_share": statistics.median(sess_rep_share) if sess_rep_share else None,
        "tasks_with_call_x10": sum(v >= 10 for v in max_rep_by_task.values()),
        "max_single_call_count": max(max_rep_by_task.values()) if max_rep_by_task else 0,
        "overflow_tasks": len(overflow_tasks),
        "median_completion": statistics.median(comp),
        "mean_reasoning_est": statistics.mean(reason),
        "bare_rate": bare / n_calls if n_calls else 0,
        "calls_per_session": n_calls / len(ss) if ss else 0,
        "median_prompt_at_call10": statistics.median(prompt10) if prompt10 else None,
        "mean_task_seconds": statistics.mean(durs),
        "timeouts": sum("timeout" in (r.get("error") or "") for r in res.values()),
        "median_reasoned_call": statistics.median(c["reasoning_est"] for s in ss for c in s["calls"] if not c["bare"]),
    }


def by_index(key: str, max_idx=40):
    """Per call index: reasoning tokens (median, IQR), bare-call rate and repeat rate."""
    rs, bare, rep = (collections.defaultdict(list) for _ in range(3))
    for s in sessions(key):
        for i, c in enumerate(s["calls"][:max_idx]):
            rs[i].append(max(0.0, c["reasoning_est"]))
            bare[i].append(c["bare"])
            if c["keys"]:
                rep[i].append(any(c["repeat_flags"]))
    rows = []
    for i in sorted(rs):
        q = sorted(rs[i])
        rows.append({"i": i, "n": len(q), "median": statistics.median(q), "mean": statistics.mean(q),
                     "q25": q[len(q) // 4], "q75": q[(3 * len(q)) // 4],
                     "bare": sum(bare[i]) / len(bare[i]),
                     "repeat": sum(rep[i]) / len(rep[i]) if rep[i] else None, "n_rep": len(rep[i])})
    return rows


BANDS = [(0, 5), (5, 15), (15, 10_000)]


def repeat_given_reasoning(keys: list[str]):
    """P(call exactly repeats an earlier call | emitted bare vs. with reasoning), pooled, by call-index band."""
    out = {}
    for b0, b1 in BANDS:
        k = {"bare": [0, 0], "reasoned": [0, 0]}
        for key in keys:
            for s in sessions(key):
                for i, c in enumerate(s["calls"]):
                    if b0 <= i < b1 and c["keys"]:
                        g = "bare" if c["bare"] else "reasoned"
                        k[g][0] += any(c["repeat_flags"])
                        k[g][1] += 1
        out[f"{b0}-{b1}"] = {g: {"repeat": a, "n": n, "rate": a / n if n else None, "ci": wilson(a, n)}
                            for g, (a, n) in k.items()}
    return out


def visibility_test(keys: list[str], lo=3, hi=25):
    """Does the previous call's reasoning predict whether this call reasons?

    With thoughts kept, the previous reasoning is visible in the prompt; with thoughts stripped, it is not.
    In-context imitation predicts a strong dependence when kept and a weak one when stripped.
    Restricted to call indexes [lo, hi) to compare like with like.
    """
    t = {"prev_bare": [0, 0], "prev_reasoned": [0, 0]}
    for key in keys:
        for s in sessions(key):
            cs = s["calls"]
            for i in range(max(1, lo), min(hi, len(cs))):
                g = "prev_bare" if cs[i - 1]["bare"] else "prev_reasoned"
                t[g][0] += cs[i]["bare"]
                t[g][1] += 1
    return {g: {"bare": a, "n": n, "rate": a / n if n else None, "ci": wilson(a, n)} for g, (a, n) in t.items()}


def first_bare_streak(key: str, streak=3):
    """Call index at which a session starts its first run of `streak` consecutive bare calls (None if never)."""
    out = []
    for s in sessions(key):
        b = [c["bare"] for c in s["calls"]]
        hit = next((i for i in range(len(b) - streak + 1) if all(b[i:i + streak])), None)
        out.append({"task": s["task"], "role": s["role"], "onset": hit, "n_calls": len(b)})
    return out


def sign_test(only_a: int, only_b: int):
    """Exact two-sided sign test on pooled discordant pairs (stratified McNemar)."""
    n, k = only_a + only_b, min(only_a, only_b)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n) if n else 1.0


CONTROLLED = {"kept": ["base-kept", "par-v5-kept"], "stripped": ["base-stripped", "par-v4-stripped"], "off": ["base-off"]}


def mcnemar(a_ids: set, b_ids: set, universe: set):
    """Exact two-sided McNemar test on paired task outcomes."""
    b = len((a_ids - b_ids) & universe)
    c = len((b_ids - a_ids) & universe)
    n = b + c
    if n == 0:
        return {"only_a": b, "only_b": c, "p": 1.0}
    k = min(b, c)
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)
    return {"only_a": b, "only_b": c, "p": p}


def extra_checks(keys):
    """Numbers quoted in the paper that the main table does not print."""
    out = {}
    for k in [k for k in ("base-kept", "par-v5-kept", "base12-kept") if k in keys]:
        xs = [c["reasoning_est"] for s in sessions(k) for c in s["calls"]]
        ys = [c["visible_chars"] for s in sessions(k) for c in s["calls"]]  # full length (message is truncated)
        mx, my = statistics.mean(xs), statistics.mean(ys)
        cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        r = cov / math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
        slope = cov / sum((x - mx) ** 2 for x in xs)
        out[f"{k} r(estimate, thought chars)"] = round(r, 3)
        out[f"{k} chars per estimated token (slope)"] = round(slope, 2)
    if "base-placeholder" in keys:
        by = collections.defaultdict(lambda: [0, 0])
        for s in sessions("base-placeholder"):
            for i, c in enumerate(s["calls"]):
                by[i][0] += c["message"].strip() == PLACEHOLDER
                by[i][1] += 1
        out["placeholder copies by call (1-based)"] = {i + 1: f"{a}/{n}" for i, (a, n) in sorted(by.items())[:6]}
        a5 = sum(a for i, (a, n) in by.items() if i >= 4); n5 = sum(n for i, (a, n) in by.items() if i >= 4)
        out["placeholder copies from call 5"] = f"{a5}/{n5} = {a5 / n5:.3f}"
    if "base12-stripped" in keys:
        res = load_results("base12-stripped")
        to = [r["total_llm_calls"] for r in res.values() if "timeout" in (r.get("error") or "")]
        out["12B stripped timeouts, median LLM calls"] = (len(to), statistics.median(to))
    for k in keys:
        tc = sum(len(c["keys"]) for s in sessions(k) for c in s["calls"])
        st = sum(sum(c["sterile_flags"]) for s in sessions(k) for c in s["calls"])
        rp = sum(sum(c["repeat_flags"]) for s in sessions(k) for c in s["calls"])
        late = {g: [0, 0] for g in ("bare", "reasoned")}
        for s in sessions(k):
            for c in s["calls"][15:]:
                if c["keys"]:
                    g = "bare" if c["bare"] else "reasoned"
                    late[g][0] += any(c["sterile_flags"]); late[g][1] += 1
        out[f"{k} sterile repeats"] = (f"{100 * st / tc:.1f}% of tool calls, {100 * st / max(1, rp):.0f}% of repeats",
                                       {g: f"{a}/{n}" for g, (a, n) in late.items()})
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    keys = available()
    cal = calibrate()
    print("available:", keys)
    print("calibration (late stripped calls, residual tokens):", cal)
    rows = [run_metrics(k) for k in keys]
    hdr = ("key", "policy", "arch", "tasks", "res", "calls", "tc", "rep%", "x10", "max", "ovf", "reason", "bare%", "s/task")
    fmt = "{:16} {:8} {:15} {:9} {:>3} {:>5} {:>5} {:>5} {:>3} {:>4} {:>3} {:>6} {:>5} {:>6}"
    print(fmt.format(*hdr))
    for m in rows:
        print(fmt.format(m["key"], m["policy"], m["arch"], m["tasks"], m["resolved"], m["llm_calls"], m["tool_calls"],
                         f"{100 * m['repeat_rate']:.1f}", m["tasks_with_call_x10"], m["max_single_call_count"],
                         m["overflow_tasks"], f"{m['mean_reasoning_est']:.0f}", f"{100 * m['bare_rate']:.0f}",
                         f"{m['mean_task_seconds']:.0f}"))
    idx = {k: by_index(k) for k in keys}
    groups = collections.defaultdict(list)
    for k in keys:
        groups[RUN_INFO[k]["policy"]].append(k)
    rgr = {p: repeat_given_reasoning(ks) for p, ks in groups.items()}
    vis = {p: visibility_test(ks) for p, ks in groups.items()}
    print("repeat | bare vs reasoned:")
    for p, d in rgr.items():
        print(" ", p, {b: {g: f"{v['repeat']}/{v['n']}={100 * (v['rate'] or 0):.1f}%" for g, v in x.items()} for b, x in d.items()})
    print("visibility test, P(bare_i | prev):")
    for p, d in vis.items():
        print(" ", p, {g: f"{v['bare']}/{v['n']}={100 * (v['rate'] or 0):.1f}%" for g, v in d.items()})
    fb = {k: first_bare_streak(k) for k in keys}
    for k, v in fb.items():
        hits = [x["onset"] for x in v if x["onset"] is not None]
        print(f"{k:16} sessions={len(v):3} with 3-bare streak={len(hits):3} median onset={statistics.median(hits) if hits else None}")
    tests = {}
    universe = set(load_results("base-kept-1nov"))
    pairs = [("base-kept-1nov", "par-v4-stripped"), ("base-kept", "base-stripped"), ("base-kept", "base-off"),
             ("base-kept-1nov", "base-kept"), ("par-v5-kept", "par-v4-stripped"), ("base-stripped", "base-off"),
             ("par-v5-kept", "base-kept"), ("par-v4-stripped", "base-stripped"),
             ("base12-kept", "base12-stripped"), ("base-kept", "base-last1"), ("base-kept", "base-placeholder"),
             ("base-last1", "base-stripped"), ("base-placeholder", "base-stripped"), ("base-last1", "base-placeholder")]
    by_key = {m["key"]: m for m in rows}
    for a, b in pairs:
        if a in by_key and b in by_key:
            tests[f"{a} vs {b}"] = mcnemar(set(by_key[a]["resolved_ids"]), set(by_key[b]["resolved_ids"]), universe)
            print("McNemar", a, "vs", b, tests[f"{a} vs {b}"])
    pooled = [tests.get(f"{a} vs {b}") for a, b in [("base-kept", "base-stripped"), ("par-v5-kept", "par-v4-stripped")]]
    if all(pooled):
        oa, ob = sum(t["only_a"] for t in pooled), sum(t["only_b"] for t in pooled)
        tests["pooled kept vs stripped"] = {"only_a": oa, "only_b": ob, "p": sign_test(oa, ob)}
        print("pooled kept vs stripped", tests["pooled kept vs stripped"])
    pooled3 = [tests.get(f"{a} vs {b}") for a, b in [("base-kept", "base-stripped"), ("par-v5-kept", "par-v4-stripped"),
                                                     ("base12-kept", "base12-stripped")]]
    if all(pooled3):
        oa, ob = sum(t["only_a"] for t in pooled3), sum(t["only_b"] for t in pooled3)
        tests["pooled kept vs stripped, incl. 12B"] = {"only_a": oa, "only_b": ob, "p": sign_test(oa, ob)}
        print("pooled kept vs stripped incl. 12B", tests["pooled kept vs stripped, incl. 12B"])
    for k in [k for k in keys if RUN_INFO[k]["policy"] in ("kept", "last1", "placeholder") and has_traces(k)]:
        th = [c["message"] for s in sessions(k) for c in s["calls"]]
        ph = sum("removed from the history" in t for t in th)
        print(f"{k:16} thought text: median {statistics.median(len(t) for t in th):.0f} chars, empty {sum(not t for t in th)},"
              f" copies of the placeholder {ph}/{len(th)}")
    ctl = {p: [k for k in ks if k in keys] for p, ks in CONTROLLED.items()}
    rgr_ctl = {p: repeat_given_reasoning(ks) for p, ks in ctl.items() if ks}
    print("repeat | bare vs reasoned, controlled runs only:")
    for p, d in rgr_ctl.items():
        print(" ", p, {b: {g: f"{v['repeat']}/{v['n']}={100 * (v['rate'] or 0):.1f}%" for g, v in x.items()} for b, x in d.items()})
    for m in rows:
        print(f"{m['key']:16} repeat {100*m['repeat_rate']:.1f}% CI [{100*m['repeat_ci'][0]:.1f}, {100*m['repeat_ci'][1]:.1f}]"
              f" timeouts={m['timeouts']} reasoned-call median={m['median_reasoned_call']:.0f} empty={m['empty_patch']}"
              f" calls/session={m['calls_per_session']:.1f}")
    extra = extra_checks(keys)
    print("extra checks:")
    for k, v in extra.items():
        print(" ", k, v)
    json.dump({"calibration": cal, "extra_checks": extra, "repeat_given_reasoning_controlled": rgr_ctl, "runs": rows, "by_index": idx, "repeat_given_reasoning": rgr,
               "visibility": vis, "first_bare_streak": fb, "mcnemar": tests},
              (OUT / "metrics.json").open("w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main()
