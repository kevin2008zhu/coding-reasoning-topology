"""Reproducible research figures generated from a run's dataset.csv (never from synthetic data).

Palette: dataviz reference palette, categorical slots 1-2 (validated all-pairs, light mode).
Outcome identity is always also given by axis/legend labels, never by colour alone.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

SOLVED, UNSOLVED = "#257de0", "#f47230"
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
VALUE = "normalized_total_persistence"


def _style(ax, title: str, xlabel: str | None = None, ylabel: str | None = None):
    ax.set_title(title, loc="left", fontsize=11, color=TEXT)
    if xlabel:
        ax.set_xlabel(xlabel, color=TEXT2)
    if ylabel:
        ax.set_ylabel(ylabel, color=TEXT2)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(TEXT2)
        ax.spines[s].set_linewidth(0.8)
    ax.tick_params(colors=TEXT2, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def _stamp(fig, df: pd.DataFrame):
    if "is_fixture" in df and df["is_fixture"].fillna(False).astype(bool).any():
        fig.text(0.99, 0.01, "PIPELINE TEST — FIXTURE DATA, NOT MODEL RESULTS", ha="right", va="bottom",
                 fontsize=8, color="#ec4647")


def outcome_distribution(df: pd.DataFrame, path: Path, value: str = VALUE):
    d = df[df["solved"].isin([True, False])].dropna(subset=[value])
    fig, ax = plt.subplots(figsize=(5, 4))
    groups = [(False, "Unsolved", UNSOLVED), (True, "Solved", SOLVED)]
    data = [d.loc[d["solved"] == s, value].to_numpy() for s, _, _ in groups]
    pos = [1, 2]
    nonempty = [(p, x, c) for p, x, (_, _, c) in zip(pos, data, groups) if len(x) > 1]
    if nonempty:
        vp = ax.violinplot([x for _, x, _ in nonempty], positions=[p for p, _, _ in nonempty], showextrema=False, widths=0.7)
        for body, (_, _, c) in zip(vp["bodies"], nonempty):
            body.set_facecolor(c); body.set_alpha(0.25); body.set_edgecolor("none")
    rng = np.random.default_rng(0)
    for p, x, (_, _, c) in zip(pos, data, groups):
        if len(x):
            ax.scatter(p + rng.uniform(-0.12, 0.12, len(x)), x, s=14, color=c, edgecolor="white", linewidth=0.6, zorder=3)
            ax.hlines(np.median(x), p - 0.25, p + 0.25, color=TEXT, linewidth=2, zorder=4)
    ax.set_xticks(pos, [f"{lab}\n(n={len(x)})" for (_, lab, _), x in zip(groups, data)])
    _style(ax, "Normalized total persistence by outcome", ylabel="T̄ = T / E[T(shuffled)]")
    _stamp(fig, df)
    fig.tight_layout(); fig.savefig(path, dpi=200); plt.close(fig)


def within_group_differences(gd: pd.DataFrame, path: Path):
    g = gd[gd["eligible"]].sort_values("D")
    fig, ax = plt.subplots(figsize=(6, max(2.5, 0.28 * len(g) + 1)))
    if len(g):
        y = np.arange(len(g))
        ax.axvline(0, color=TEXT2, linewidth=1)
        ax.scatter(g["D"], y, s=40, color=TEXT, zorder=3)
        ax.set_yticks(y, [f"{p} ({m.split('/')[-1]})" for m, p in zip(g.model_id, g.problem_id)], fontsize=8)
    _style(ax, "Within-group difference D = mean T̄(solved) − mean T̄(unsolved)", xlabel="D  (H1 predicts D < 0)")
    ax.grid(axis="x", color=GRID); ax.grid(axis="y", visible=False)
    fig.tight_layout(); fig.savefig(path, dpi=200); plt.close(fig)


def persistence_vs_length(df: pd.DataFrame, path: Path, value: str = VALUE):
    d = df[df["solved"].isin([True, False])].dropna(subset=[value, "reasoning_sentence_count"])
    fig, ax = plt.subplots(figsize=(5.5, 4))
    for s, lab, c in [(False, "Unsolved", UNSOLVED), (True, "Solved", SOLVED)]:
        x = d[d["solved"] == s]
        ax.scatter(x["reasoning_sentence_count"], x[value], s=18, color=c, edgecolor="white", linewidth=0.6,
                   label=f"{lab} (n={len(x)})")
    ax.set_xscale("log")
    ax.legend(frameon=False, fontsize=9, labelcolor=TEXT)
    _style(ax, "T̄ versus reasoning length", xlabel="Reasoning sentences (log scale)", ylabel="T̄")
    _stamp(fig, df)
    fig.tight_layout(); fig.savefig(path, dpi=200); plt.close(fig)


def success_by_model(df: pd.DataFrame, path: Path):
    d = df[df["solved"].isin([True, False])]
    r = d.groupby("model_id")["solved"].agg(["mean", "size", "sum"]).sort_values("mean")
    fig, ax = plt.subplots(figsize=(5.5, max(2, 0.4 * len(r) + 1)))
    y = np.arange(len(r))
    ax.barh(y, r["mean"], color=SOLVED, height=0.6)
    for yi, (m, row) in zip(y, r.iterrows()):
        ax.text(row["mean"] + 0.01, yi, f"{int(row['sum'])}/{int(row['size'])}", va="center", fontsize=8, color=TEXT)
    ax.set_yticks(y, [m.split("/")[-1] for m in r.index], fontsize=9)
    ax.set_xlim(0, 1)
    _style(ax, "Verified success rate by model", xlabel="Fraction of attempts accepted by comparator")
    ax.grid(axis="x", color=GRID); ax.grid(axis="y", visible=False)
    _stamp(fig, df)
    fig.tight_layout(); fig.savefig(path, dpi=200); plt.close(fig)


def barcode(intervals: list, n_steps: int, path: Path, title: str):
    iv = sorted(intervals, key=lambda t: (t[0], t[1] if t[1] is not None else n_steps + 1))
    fig, ax = plt.subplots(figsize=(6, max(1.5, 0.08 * len(iv) + 1)))
    for i, (b, d) in enumerate(iv):
        end = n_steps + 1 if d is None else d
        ax.hlines(i, b, end, color=TEXT if d is not None else UNSOLVED, linewidth=1.5)
    ax.set_xlim(0, n_steps + 2); ax.set_yticks([])
    _style(ax, title, xlabel=f"Sentence index (essential classes in orange, die at m+1 = {n_steps + 1})")
    ax.grid(axis="x", color=GRID); ax.grid(axis="y", visible=False)
    fig.tight_layout(); fig.savefig(path, dpi=200); plt.close(fig)
