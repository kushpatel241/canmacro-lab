"""Plotly figures shared by the app and the written report."""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from canmacro.config import Recession, Regime

SURFACE, INK, MUTED, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
REGIME_COLOURS = ("#257de0", "#f47230", "#00b894", "#f2a600")


def plain(figure: go.Figure, title: str, height: int, suffix: str = "") -> go.Figure:
    figure.update_layout(
        title={"text": title, "font": {"size": 15}, "x": 0},
        height=height,
        plot_bgcolor=SURFACE,
        paper_bgcolor=SURFACE,
        font={"family": "system-ui, sans-serif", "size": 13, "color": INK},
        margin={"l": 55, "r": 20, "t": 70, "b": 30},
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0},
        hovermode="x unified",
    )
    figure.update_xaxes(showgrid=False, type="date")
    figure.update_yaxes(gridcolor=GRID, zeroline=False, ticksuffix=suffix)
    return figure


def line(days: pd.Index, values: pd.Series, name: str, colour: str, form: str) -> go.Scatter:
    return go.Scatter(
        x=days,
        y=values,
        name=name,
        mode="lines",
        line={"width": 2, "color": colour},
        hovertemplate=f"%{{y:{form}}}",
    )


def equity(paths: pd.DataFrame, split: str) -> go.Figure:
    """Value of 1 invested, after costs. On a log scale, equal steps are equal gains."""
    figure = go.Figure(
        [
            line(paths.index, paths["strategy"], "Strategy", REGIME_COLOURS[0], ".2f"),
            line(paths.index, paths["benchmark"], "XIC buy and hold", MUTED, ".2f"),
        ]
    )
    # Doublings, because the default ticks of a log axis are hard to read.
    values = paths[["strategy", "benchmark"]].to_numpy(dtype=np.float64)
    powers = range(int(np.floor(np.log2(values.min()))), int(np.ceil(np.log2(values.max()))) + 1)
    ticks = [2.0**p for p in powers]
    figure.update_yaxes(type="log", tickvals=ticks, ticktext=[f"{v:g}" for v in ticks])
    figure.add_vline(x=split, line={"width": 1, "dash": "dot", "color": MUTED})
    figure.add_annotation(
        x=split,
        y=1,
        yref="paper",
        text="Later months start",
        showarrow=False,
        xanchor="left",
        yanchor="top",
        xshift=4,
        font={"size": 11, "color": MUTED},
    )
    return plain(figure, "Value of 1 invested, after costs (log scale)", 380)


def drawdown(
    paths: pd.DataFrame, warning: str = "", daily: dict[str, float] | None = None
) -> go.Figure:
    """`warning` is printed on the chart itself. `daily` holds worst falls known from daily data."""

    def fall(values: pd.Series) -> pd.Series:
        below: pd.Series = 100 * (values / values.cummax() - 1)
        return below

    figure = go.Figure(
        [
            line(paths.index, fall(paths["strategy"]), "Strategy", REGIME_COLOURS[0], ".1f"),
            line(paths.index, fall(paths["benchmark"]), "XIC buy and hold", MUTED, ".1f"),
        ]
    )
    title = "Fall from the previous peak, after costs"
    if not warning:
        return plain(figure, title, 300, "%")
    for name, value in (daily or {}).items():
        colour = MUTED if name == "XIC" else REGIME_COLOURS[0]
        figure.add_hline(
            y=value,
            line={"width": 1.5, "dash": "dash", "color": colour},
            annotation={
                "text": f"{name}, worst fall in daily data: {value:.1f}%",
                "font": {"size": 12, "color": INK},
            },
            annotation_position="top right" if name == "XIC" else "bottom right",
        )
    if daily:  # room for the lines and their labels
        figure.update_yaxes(range=[min(daily.values()) - 8, 2])
    plain(figure, f"{title}<br><span style='font-size:12px'><b>{warning}</b></span>", 380, "%")
    return figure.update_layout(margin={"t": 95})


def exposure(paths: pd.DataFrame) -> go.Figure:
    held = 100 * paths[["gross_exposure", "net_exposure"]].dropna()
    figure = go.Figure(
        [
            line(held.index, held["net_exposure"], "Net", REGIME_COLOURS[2], ".0f"),
            line(held.index, held["gross_exposure"], "Gross", REGIME_COLOURS[1], ".0f"),
        ]
    )
    figure.data[1].line.dash = "dot"  # so that it stays visible where the two are equal
    # A fixed frame, or a constant exposure would be magnified until rounding looks like trading.
    low, high = min(0.0, float(held.min().min())), max(100.0, float(held.max().max()))
    figure.update_yaxes(range=[low - 5, high + 5])
    return plain(figure, "Exposure, as a share of the portfolio", 280, "%")


def spells(months: pd.DataFrame) -> pd.DataFrame:
    """Unbroken runs of one regime. A reading at one month-end applies until the next."""
    dates = months["month_end"]
    following = dates.shift(-1).fillna(dates.iloc[-1] + pd.DateOffset(months=1))
    run = (months["regime"] != months["regime"].shift()).cumsum()
    grouped = months.assign(following=following).groupby(run)
    found = grouped.agg(
        regime=("regime", "first"),
        start=("month_end", "first"),
        end=("following", "last"),
        months=("regime", "size"),
    )
    return found.assign(label=found["start"].dt.strftime("%B %Y"))


def regime_timeline(
    months: pd.DataFrame, regimes: list[Regime], recessions: list[Recession], starts: dict[str, str]
) -> go.Figure:
    """Growth and inflation scores above one row per regime, with recessions shaded."""
    figure = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.07,
        row_heights=[0.29, 0.29, 0.42],
        subplot_titles=["Growth score", "Inflation score", "Regime at each month-end"],
    )
    dates = months["month_end"]
    for row, name in ((1, "growth"), (2, "inflation")):
        figure.add_trace(
            go.Scatter(
                x=dates,
                y=months[name],
                mode="lines",
                line={"width": 2, "color": INK},
                name=name.capitalize(),
                hovertemplate="%{y:.2f}<extra></extra>",
            ),
            row=row,
            col=1,
        )
        figure.add_hline(y=0, line={"width": 1, "color": MUTED}, row=row, col=1)
    held = spells(months)
    for regime, colour in zip(regimes, REGIME_COLOURS, strict=True):
        mine = held[held["regime"] == regime.id]
        figure.add_trace(
            go.Bar(
                base=mine["start"],
                x=(mine["end"] - mine["start"]).dt.total_seconds() * 1000,
                y=[regime.label] * len(mine),
                orientation="h",
                width=0.7,
                marker={"color": colour, "line": {"width": 0}},
                customdata=mine[["label", "months"]],
                hovertemplate=regime.label
                + "<br>From %{customdata[0]}, %{customdata[1]} month-ends<extra></extra>",
                name=regime.label,
            ),
            row=3,
            col=1,
        )
    for recession in recessions:
        figure.add_vrect(
            x0=recession.peak,
            x1=pd.Timestamp(recession.trough) + pd.offsets.MonthEnd(0),
            fillcolor="#8a8a8a",
            opacity=0.25,
            line_width=0,
            layer="below",
            row="all",
            col=1,
        )
    for label, start in starts.items():
        figure.add_vline(
            x=start, line={"width": 1, "dash": "dot", "color": MUTED}, row="all", col=1
        )
        figure.add_annotation(
            x=start,
            y=1,
            yref="y domain",
            text=label,
            showarrow=False,
            xanchor="left",
            yanchor="top",
            xshift=4,
            font={"size": 11, "color": MUTED},
        )
    figure.update_yaxes(gridcolor=GRID, zeroline=False)
    figure.update_yaxes(
        categoryorder="array",
        categoryarray=[r.label for r in reversed(regimes)],
        showgrid=False,
        ticksuffix="  ",
        row=3,
        col=1,
    )
    figure.update_xaxes(showgrid=False, type="date")
    figure.update_layout(
        height=620,
        barmode="overlay",
        showlegend=False,
        plot_bgcolor=SURFACE,
        paper_bgcolor=SURFACE,
        font={"family": "system-ui, sans-serif", "size": 13, "color": INK},
        margin={"l": 150, "r": 20, "t": 40, "b": 30},
        hovermode="closest",
    )
    figure.update_annotations(selector={"yref": "paper"}, xanchor="left", x=0, font={"size": 14})
    return figure
