"""Plots: single-line diagram coloured by voltage, voltage profile, and
(added in M6) relay time-current curves.

networkx is used ONLY to compute node positions for the diagram.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")  # render to files; no display needed

import matplotlib.pyplot as plt  # noqa: E402
import networkx as nx  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm  # noqa: E402

from .loadflow import LoadFlowResult  # noqa: E402
from .model import BusType  # noqa: E402

# Diverging scale: blue = below nominal, neutral gray = 1.0 pu, red = above.
VOLTAGE_CMAP = LinearSegmentedColormap.from_list("voltage", ["#1b64be", "#84b9f3", "#efefef", "#f08f8f", "#c62828"])
TEXT = "#191919"
TEXT_2 = "#666666"
EDGE = "#9c9c9c"


def _style(ax) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(EDGE)
    ax.tick_params(colors=TEXT_2)


def bus_positions(res: LoadFlowResult, seed: int = 7) -> dict[int, np.ndarray]:
    graph = nx.Graph()
    graph.add_nodes_from(res.net.bus_ids)
    graph.add_edges_from((b.from_bus, b.to_bus) for b in res.net.branches if b.in_service)
    return nx.spring_layout(graph, seed=seed, iterations=200)


def plot_single_line(res: LoadFlowResult, path: str, vmin: float = 0.90, vmax: float = 1.10, title: str = ""):
    """Buses as circles coloured by |V|; lines solid, transformers dashed;
    generator buses marked with a ring. Saved to ``path``."""
    net = res.net
    pos = bus_positions(res)
    norm = TwoSlopeNorm(vmin=vmin, vcenter=1.0, vmax=vmax)
    fig, ax = plt.subplots(figsize=(8, 6.2), dpi=150)

    for br in net.branches:
        if not br.in_service:
            continue
        (x1, y1), (x2, y2) = pos[br.from_bus], pos[br.to_bus]
        ax.plot([x1, x2], [y1, y2], color=EDGE, lw=2, ls="--" if br.is_transformer else "-", zorder=1)

    vm = dict(zip(net.bus_ids, res.vm, strict=True))
    gen_buses = {g.bus_id for g in net.generators if g.in_service}
    xs = np.array([pos[b][0] for b in net.bus_ids])
    ys = np.array([pos[b][1] for b in net.bus_ids])
    sc = ax.scatter(xs, ys, s=520, c=[vm[b] for b in net.bus_ids], cmap=VOLTAGE_CMAP, norm=norm,
                    edgecolors="#ffffff", linewidths=2, zorder=3)
    ax.scatter([pos[b][0] for b in gen_buses], [pos[b][1] for b in gen_buses], s=900,
               facecolors="none", edgecolors=TEXT, linewidths=1.5, zorder=2)
    for b, x, y in zip(net.bus_ids, xs, ys, strict=True):
        ink = "#ffffff" if abs(vm[b] - 1.0) > 0.6 * (vmax - 1.0) else TEXT  # keep contrast on dark fills
        ax.text(x, y, str(b), ha="center", va="center", fontsize=9, fontweight="bold", color=ink, zorder=4)
        ax.text(x, y - 0.085, f"{vm[b]:.3f}", ha="center", va="top", fontsize=7.5, color=TEXT_2, zorder=4)

    slack = [b.bus_id for b in net.buses if b.bus_type is BusType.SLACK]
    cbar = fig.colorbar(sc, ax=ax, shrink=0.75, pad=0.02)
    cbar.set_label("Bus voltage |V| (pu)", color=TEXT)
    cbar.outline.set_edgecolor(EDGE)
    cbar.ax.tick_params(colors=TEXT_2)
    ax.plot([], [], color=EDGE, lw=2, label="line")
    ax.plot([], [], color=EDGE, lw=2, ls="--", label="transformer (off-nominal tap)")
    ax.scatter([], [], s=120, facecolors="none", edgecolors=TEXT, label="generator / condenser bus")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 0.0), ncol=3, frameon=False, fontsize=8, labelcolor=TEXT)
    ax.set_title(title or f"{net.name}: solved voltages (slack = bus {slack[0]})", color=TEXT, fontsize=11, loc="left")
    ax.set_axis_off()
    ax.margins(0.08)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def plot_voltage_profile(res: LoadFlowResult, path: str, vmin: float = 0.95, vmax: float = 1.05):
    """|V| per bus as dots, with the voltage-limit band drawn as reference lines."""
    fig, ax = plt.subplots(figsize=(8, 3.2), dpi=150)
    ids = res.net.bus_ids
    ax.axhspan(vmin, vmax, color="#efefef", zorder=0)
    for lim in (vmin, vmax):
        ax.axhline(lim, color=EDGE, lw=1, ls="--", zorder=1)
    ax.text(len(ids) + 0.6, vmax, f"{vmax:.2f}", va="center", fontsize=8, color=TEXT_2)
    ax.text(len(ids) + 0.6, vmin, f"{vmin:.2f}", va="center", fontsize=8, color=TEXT_2)
    ax.scatter(range(1, len(ids) + 1), res.vm, s=50, color="#257de0", edgecolors="#ffffff", linewidths=1.5, zorder=3)
    ax.set_xticks(range(1, len(ids) + 1), [str(b) for b in ids])
    ax.set_xlabel("Bus", color=TEXT)
    ax.set_ylabel("|V| (pu)", color=TEXT)
    ax.set_title("Bus voltage magnitude vs. limit band", color=TEXT, fontsize=11, loc="left")
    ax.grid(axis="y", color="#e6e6e6", lw=0.8)
    _style(ax)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


SERIES = ["#257de0", "#f47230"]  # categorical slots 1, 2 (fixed order)


def plot_tcc(relays, path: str, design_currents_ka=None, margin_s: float | None = None, title: str = "",
             margin_curve=None):
    """Time-current curves on log-log axes, one line per relay.

    ``design_currents_ka``: the current each relay sees for the design fault; a
    dot marks that operating point on each curve. In a meshed network the two
    relays see different currents, so the dots (not the curves at equal x) are
    what must be ``margin_s`` apart.
    ``margin_curve``: optional (k, margin_s) from margins_over_fault_range,
    drawn in a second panel against fault severity.
    """
    two = margin_curve is not None
    fig, axes = plt.subplots(1, 2 if two else 1, figsize=(11 if two else 7.5, 4.8), dpi=150,
                             gridspec_kw={"width_ratios": [1.6, 1]} if two else None)
    ax = axes[0] if two else axes
    i_max = max(design_currents_ka) * 3 if design_currents_ka else max(r.pickup_ka for r in relays) * 30
    for k, relay in enumerate(relays):
        color = SERIES[k % len(SERIES)]
        i = np.logspace(np.log10(relay.pickup_ka * 1.05), np.log10(i_max), 400)
        ax.plot(i, relay.trip_time(i), color=color, lw=2,
                label=f"{relay.name}\n{relay.curve.name}, pickup {relay.pickup_ka:g} kA, TD {relay.td:.3f}")
        if design_currents_ka:
            idc = design_currents_ka[k]
            td = relay.trip_time(idc)
            ax.scatter([idc], [td], s=64, color=color, edgecolors="#ffffff", linewidths=2, zorder=4)
            ax.annotate(f"{td:.3f} s at {idc:.2f} kA", (idc, td), textcoords="offset points",
                        xytext=(-10, -16) if k == 0 else (-10, 10), ha="right", fontsize=8, color=TEXT)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Current through the relay (kA)", color=TEXT)
    ax.set_ylabel("Operating time (s)", color=TEXT)
    ax.grid(True, which="both", color="#e6e6e6", lw=0.7)
    ax.set_title(title or "Time-current curves", color=TEXT, fontsize=10.5, loc="left")
    ax.legend(loc="upper right", frameon=False, fontsize=7.5, labelcolor=TEXT)
    _style(ax)

    if two:
        k, m = margin_curve
        ax2 = axes[1]
        ax2.plot(k, m, color=TEXT_2, lw=2)
        if margin_s is not None:
            ax2.axhline(margin_s, color=EDGE, lw=1, ls="--")
            ax2.text(k.min(), margin_s, f" required {margin_s:g} s", va="bottom", fontsize=8, color=TEXT_2)
        ax2.set_xlim(1.0, k.min())  # strongest fault on the left
        ax2.set_xlabel("Fault severity (fraction of bolted-fault current)", color=TEXT)
        ax2.set_ylabel("t_up - t_down (s)", color=TEXT)
        ax2.set_title("Margin as the fault weakens", color=TEXT, fontsize=10.5, loc="left")
        ax2.grid(True, color="#e6e6e6", lw=0.7)
        ax2.set_yscale("log")
        _style(ax2)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
