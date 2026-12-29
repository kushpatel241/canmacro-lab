"""Plotly figures shared by the app and the written report."""

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from canmacro.config import Recession, Regime

SURFACE, INK, MUTED, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
REGIME_COLOURS = ("#257de0", "#f47230", "#00b894", "#f2a600")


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
