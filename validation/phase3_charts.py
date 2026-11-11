"""Phase 3 annotated audit charts.

Fifteen deterministic views are rendered twice from the same declarative
specification: an interactive Plotly HTML report and a static Matplotlib PNG
contact sheet. No network access is required at render time.
"""
from __future__ import annotations

import html
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import plotly.graph_objects as go  # noqa: E402

VIEW_NAMES = (
    "price_liquidity",
    "delta_trades_order_flow",
    "cvd_ofi",
    "oi_funding",
    "deribit_positioning",
    "iv_surface",
    "gex_assumptions",
    "deribit_filter_state",
    "delta_trigger_state",
    "institutional_score",
    "gate_states",
    "no_trade_reasons",
    "entries_exits",
    "mae_mfe",
    "freshness_latency",
)

VIEW_TITLES = {
    "price_liquidity": "1. Price & liquidity",
    "delta_trades_order_flow": "2. Delta trades & order flow",
    "cvd_ofi": "3. CVD & OFI",
    "oi_funding": "4. OI & funding (Binance/Bybit reference)",
    "deribit_positioning": "5. Deribit options positioning",
    "iv_surface": "6. Deribit IV surface",
    "gex_assumptions": "7. GEX / Vanna / Charm assumptions",
    "deribit_filter_state": "8. Deribit filter state",
    "delta_trigger_state": "9. Delta execution trigger state",
    "institutional_score": "10. Institutional score",
    "gate_states": "11. All gate states",
    "no_trade_reasons": "12. Every NO_TRADE reason",
    "entries_exits": "13. Simulated entries & exits",
    "mae_mfe": "14. MAE / MFE",
    "freshness_latency": "15. Freshness & latency",
}


@dataclass
class Trace:
    x: Sequence[Any]
    y: Sequence[Any]
    name: str
    kind: str = "line"  # line | scatter | bar
    axis: str = "y1"    # y1 | y2
    color: Optional[str] = None
    text: Optional[Sequence[str]] = None


@dataclass
class View:
    name: str
    traces: List[Trace] = field(default_factory=list)
    hlines: List[Dict[str, Any]] = field(default_factory=list)
    note: str = ""
    x_title: str = ""
    y1_title: str = ""
    y2_title: str = ""
    height: int = 380

    @property
    def title(self) -> str:
        return VIEW_TITLES.get(self.name, self.name)


@dataclass
class AuditChartContext:
    views: Dict[str, View]

    def ordered(self) -> List[View]:
        missing = [name for name in VIEW_NAMES if name not in self.views]
        if missing:
            raise ValueError(f"missing audit views: {missing}")
        return [self.views[name] for name in VIEW_NAMES]


def _plotly_figure(view: View) -> go.Figure:
    fig = go.Figure()
    for trace in view.traces:
        axis = "y2" if trace.axis == "y2" else "y"
        common: Dict[str, Any] = {
            "x": list(trace.x),
            "y": list(trace.y),
            "name": trace.name,
            "yaxis": axis,
        }
        if trace.text is not None:
            common["text"] = list(trace.text)
            common["hoverinfo"] = "text+x+y"
        if trace.kind == "bar":
            fig.add_trace(go.Bar(marker_color=trace.color, **common))
        elif trace.kind == "barh":
            fig.add_trace(go.Bar(orientation="h", marker_color=trace.color, **common))
        elif trace.kind == "scatter":
            fig.add_trace(
                go.Scatter(mode="markers", marker={"size": 7, "color": trace.color}, **common)
            )
        else:
            fig.add_trace(go.Scatter(mode="lines", line={"width": 1.6, "color": trace.color}, **common))
    for line in view.hlines:
        fig.add_hline(
            y=line["y"],
            line_dash=line.get("dash", "dash"),
            line_color=line.get("color", "#d62728"),
            annotation_text=line.get("label", ""),
            annotation_position="top left",
        )
    layout: Dict[str, Any] = {
        "title": {"text": view.title + (f"<br><sup>{html.escape(view.note)}</sup>" if view.note else "")},
        "height": view.height,
        "template": "plotly_white",
        "xaxis_title": view.x_title,
        "yaxis_title": view.y1_title,
        "legend": {"orientation": "h", "y": 1.02},
    }
    if view.y2_title:
        layout["yaxis2"] = {"title": view.y2_title, "overlaying": "y", "side": "right"}
    fig.update_layout(**layout)
    return fig


def render_html(context: AuditChartContext, path: str, *, title: str = "Phase 3 Audit Charts") -> str:
    views = context.ordered()
    parts: List[str] = [
        "<!DOCTYPE html>",
        "<html><head><meta charset='utf-8'>",
        f"<title>{html.escape(title)}</title>",
        "<style>body{font-family:Segoe UI,Arial,sans-serif;margin:24px;background:#fff;color:#222}"
        "h1{font-size:22px}h2{font-size:15px;margin-top:28px}"
        ".note{color:#555;font-size:12px;margin:2px 0 14px 0}</style></head><body>",
        f"<h1>{html.escape(title)}</h1>",
        "<p class='note'>All views are deterministic artifacts generated from the Phase 1 "
        "signal store and the bounded Phase 2 normalized lake. Reference-only venues never "
        "produce an execution trigger.</p>",
    ]
    for index, view in enumerate(views):
        figure = _plotly_figure(view)
        parts.append(
            figure.to_html(
                full_html=False,
                include_plotlyjs=True if index == 0 else False,
                div_id=f"view_{view.name}",
                config={"displaylogo": False, "responsive": True},
            )
        )
    parts.append("</body></html>")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(parts))
    return path


def _mpl_panel(ax: plt.Axes, view: View) -> None:
    ax2 = ax.twinx() if view.y2_title else None
    for trace in view.traces:
        target = ax2 if (trace.axis == "y2" and ax2 is not None) else ax
        if trace.kind == "bar":
            target.bar(trace.x, trace.y, label=trace.name, color=trace.color, alpha=0.78)
        elif trace.kind == "barh":
            target.barh(trace.y, trace.x, label=trace.name, color=trace.color, alpha=0.78)
        elif trace.kind == "scatter":
            target.scatter(trace.x, trace.y, label=trace.name, s=12, color=trace.color)
        else:
            target.plot(trace.x, trace.y, label=trace.name, color=trace.color, linewidth=1.1)
    for line in view.hlines:
        ax.axhline(line["y"], linestyle="--", linewidth=0.8, color=line.get("color", "#d62728"))
    ax.set_title(view.title, fontsize=8)
    ax.tick_params(labelsize=6)
    ax.grid(alpha=0.25)
    if view.x_title:
        ax.set_xlabel(view.x_title, fontsize=6)
    if view.y1_title:
        ax.set_ylabel(view.y1_title, fontsize=6)
    if ax2 is not None and view.y2_title:
        ax2.tick_params(labelsize=6)
        ax2.set_ylabel(view.y2_title, fontsize=6)
    handles, labels = ax.get_legend_handles_labels()
    if ax2 is not None:
        handles2, labels2 = ax2.get_legend_handles_labels()
        handles += handles2
        labels += labels2
    if handles:
        ax.legend(handles, labels, fontsize=5, loc="best", frameon=False)


def render_png(context: AuditChartContext, path: str, *, title: str = "Phase 3 Audit Charts") -> str:
    views = context.ordered()
    figure, axes = plt.subplots(5, 3, figsize=(19, 17))
    figure.suptitle(title, fontsize=13)
    for ax, view in zip(axes.flat, views):
        _mpl_panel(ax, view)
    figure.tight_layout(rect=(0, 0, 1, 0.97))
    figure.savefig(path, dpi=110)
    plt.close(figure)
    return path
