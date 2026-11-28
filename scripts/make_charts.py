"""Gráficos do README, lidos direto da Gold (warehouse/edu.duckdb).

Uso: uv run python scripts/make_charts.py
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "docs" / "img"
WAREHOUSE = ROOT / "warehouse" / "edu.duckdb"

SURFACE, INK, INK2, MUTED, GRID, AXIS = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
FOCUS, CONTEXT = "#2a78d6", "#c3c2b7"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "font.size": 11, "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.spines.top": False, "axes.spines.right": False, "axes.titlelocation": "left",
    "axes.titlesize": 13, "axes.titleweight": "bold", "axes.titlecolor": INK,
})


def pct(v: float) -> str:
    return f"{v:.0%}".replace(".", ",")


def chart_risk(con) -> None:
    rows = con.execute("""
        select fl_atraso_1a_parcela, fl_baixo_engajamento, count(*) as n,
               avg(case when fl_evasao and meses_ate_evasao <= 6 then 1.0 else 0 end) as evasao
        from gold.fct_matriculas
        where fl_venda_liquida and data_matricula <= date '2026-04-30'
        group by all
    """).fetchall()
    label = {(False, False): "Nenhum sinal", (False, True): "Pouco acesso ao AVA",
             (True, False): "Atraso na 1ª parcela", (True, True): "Os dois sinais"}
    data = sorted(((label[(a, b)], n, e) for a, b, n, e in rows), key=lambda r: r[2])
    fig, ax = plt.subplots(figsize=(9, 3.6))
    names, ns, vals = zip(*data)
    colors = [FOCUS if n == "Os dois sinais" else CONTEXT for n in names]
    ax.barh(names, vals, color=colors, height=0.6)
    for i, (v, n) in enumerate(zip(vals, ns)):
        ax.text(v + 0.01, i, f"{pct(v)}  ({n:,} alunos)".replace(",", "."), va="center", color=INK2, fontsize=10)
    ax.set_xlim(0, max(vals) * 1.35)
    ax.xaxis.set_visible(False)
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="y", length=0, labelcolor=INK)
    ax.set_title("Com os dois sinais de risco, 7 em cada 10 alunos saem em até 6 meses", pad=14)
    fig.text(0.01, 0.01, "Evasão em até 6 meses por sinal de risco no início do curso · matrículas até abr/2026 · dados fictícios",
             color=MUTED, fontsize=9)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(IMG / "01-evasao-por-sinal-de-risco.png", dpi=150)
    plt.close(fig)


def chart_safra(con) -> None:
    rows = con.execute("""
        select safra, avg(case when fl_atraso_1a_parcela then 1.0 else 0 end) as atraso,
               avg(case when fl_evasao and meses_ate_evasao <= 6 then 1.0 else 0 end) as evasao
        from gold.fct_matriculas
        where fl_venda_liquida and safra in ('2025.1', '2025.2', '2026.1')
        group by 1 order by 1
    """).fetchall()
    safras = [r[0] for r in rows]
    colors = [FOCUS if s == "2026.1" else CONTEXT for s in safras]
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 3.6), sharey=False)
    for ax, idx, title in ((axes[0], 1, "Atraso na 1ª parcela"), (axes[1], 2, "Evasão em até 6 meses")):
        vals = [r[idx] for r in rows]
        ax.bar(safras, vals, color=colors, width=0.55)
        for i, v in enumerate(vals):
            ax.text(i, v + max(vals) * 0.03, pct(v), ha="center", color=INK, fontsize=10)
        ax.set_ylim(0, max(vals) * 1.25)
        ax.yaxis.set_visible(False)
        ax.spines["left"].set_visible(False)
        ax.tick_params(axis="x", length=0, labelcolor=INK)
        ax.set_title(title, fontsize=11, color=INK2, fontweight="normal")
    fig.suptitle("Na safra 2026.1, o boleto com 1ª parcela em 30 dias dobrou o atraso inicial", x=0.01, ha="left",
                 fontsize=13, fontweight="bold", color=INK)
    fig.text(0.01, 0.01, "Matrículas de venda líquida por safra (período letivo de ingresso) · dados fictícios", color=MUTED, fontsize=9)
    fig.tight_layout(rect=(0, 0.05, 1, 0.92))
    fig.savefig(IMG / "02-safras-atraso-e-evasao.png", dpi=150)
    plt.close(fig)


def chart_retention(con) -> None:
    rows = con.execute("""
        select safra, mes_desde_ingresso, avg(case when fl_ativo then 1.0 else 0 end) as ret, count(*) as n
        from gold.fct_permanencia_mensal
        where mes_desde_ingresso <= 6
        group by 1, 2 having count(*) >= 300 order by 1, 2
    """).fetchall()
    fig, ax = plt.subplots(figsize=(9, 4.2))
    safras = sorted({r[0] for r in rows})
    ends = []
    for color, s in zip(SERIES, safras):
        pts = [(m, r) for sf, m, r, _ in rows if sf == s]
        xs, ys = zip(*pts)
        ax.plot(xs, ys, color=color, linewidth=2, marker="o", markersize=4, label=s)
        ends.append([xs[-1], ys[-1], s])
    # rótulos no fim da linha, afastados para não se sobrepor
    for x_end in {e[0] for e in ends}:
        group = sorted([e for e in ends if e[0] == x_end], key=lambda e: e[1], reverse=True)
        last_y = None
        for e in group:
            y = e[1] if last_y is None else min(e[1], last_y - 0.018)
            ax.text(x_end + 0.12, y, f"{e[2]}  {pct(e[1])}", color=INK2, va="center", fontsize=10)
            last_y = y
    ax.set_xlim(0, 7.4)
    ax.set_ylim(0.75, 1.005)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: pct(v)))
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_xlabel("Meses desde o ingresso")
    ax.legend(frameon=False, loc="lower left", ncol=4, fontsize=10)
    ax.set_title("A safra 2026.1 perde alunos mais cedo que as anteriores", pad=12)
    fig.text(0.01, 0.01, "Percentual de alunos ativos por mês desde a matrícula · dados fictícios", color=MUTED, fontsize=9)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(IMG / "03-retencao-por-safra.png", dpi=150)
    plt.close(fig)


def main() -> None:
    IMG.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(WAREHOUSE), read_only=True) as con:
        chart_risk(con)
        chart_safra(con)
        chart_retention(con)
    print("Gráficos em docs/img/")


if __name__ == "__main__":
    main()
