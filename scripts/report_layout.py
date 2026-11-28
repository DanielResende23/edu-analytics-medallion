"""Layout do relatório, fonte única para o desenho dos fundos e a posição dos visuais.

Coordenadas em unidades do Power BI (largura 1920). make_backgrounds.py desenha a partir daqui,
e build_pbip.py posiciona os visuais nos mesmos retângulos, então fundo e visual nunca se desencontram.

Estilo: página longa que rola (FitToWidth), cabeçalho escuro com abas, introdução e painel de KPIs
(valor + comparação), resumo do período e ações sugeridas, perguntas de negócio como títulos de seção,
cartões brancos com a pergunta desenhada no fundo e o achado (medida) no título do visual, rodapé com navegação.
"""

from __future__ import annotations

WIDTH = 1920

# paleta própria
BG = "#F2F4F6"
HEADER = "#0F2A36"
HEADER_2 = "#14414F"
KPI_PANEL = "#1B4A58"
ACCENT = "#22B5B0"
INK = "#1E2B37"
INK_SOFT = "#4E5F6C"
CARD = "#FFFFFF"
ON_DARK = "#FFFFFF"
ON_DARK_SOFT = "#B9D0D6"
RESUMO_TINT = "#E8F6F5"

# tamanhos de fonte do fundo (unidades do Power BI)
FS_NAV, FS_INTRO, FS_SECTION, FS_CARD = 19, 19, 38, 22

HEADER_RECT = (16, 16, 1888, 436)           # x, y, w, h
NAV_Y, NAV_H = 30, 48
NAV_TABS = [  # (chave da página, rótulo, x, largura)
    ("visao_geral", "Visão geral", 40, 180),
    ("permanencia", "Permanência e evasão", 232, 280),
    ("captacao_midia", "Captação e mídia", 524, 240),
]
INTRO_Y = 100
KPI_PANEL_RECT = (40, 184, 1840, 244)
KPI_VISUAL_RECT = (56, 196, 1808, 132)      # valores
KPI_DELTA_RECT = (56, 334, 1808, 80)        # comparação (mesmas colunas)
FILTER_RECTS = [(16, 472, 320, 84), (352, 472, 320, 84)]  # período letivo, área

RESUMO_RECT = ((16, 580, 1170, 256), "Resumo do período: o que os números dizem?")
ACOES_RECT = ((1202, 580, 702, 256), "Ações sugeridas")

VISUAL_INSET = (20, 66, 40, 84)  # dx, dy, -dw, -dh: área do visual dentro do cartão

S1, S2 = 870, 1450   # títulos das seções
C1, C2 = 934, 1514   # topo das linhas de cartões

PAGES = {
    "visao_geral": {
        "display": "visão geral",
        "intro": [
            [("Esta ", False), ("visão geral", True), (" mostra se as ", False), ("matrículas", True),
             (" estão no ritmo da ", False), ("meta", True), (", de onde elas vêm e quanto custam para a escola.", False)],
            [("Cada indicador traz a ", False), ("comparação", True), (" com o período anterior ou o ano anterior: ", False),
             ("verde melhora, vermelho piora", True), (".", False)],
        ],
        "sections": [("Estamos batendo a meta de matrículas?", S1), ("De onde vêm as matrículas?", S2)],
        "cards": {
            "tendencia": ((16, C1, 1170, 480), "Como as matrículas evoluem frente à meta e ao ano anterior?"),
            "comparativo": ((1202, C1, 702, 480), "O que mudou contra o período anterior e o ano anterior?"),
            "canal": ((16, C2, 620, 460), "Quais canais trazem mais matrículas?"),
            "area": ((652, C2, 620, 460), "Quais áreas estão batendo a meta?"),
            "cursos": ((1288, C2, 616, 460), "Como cada curso performa?"),
        },
        "footer": (None, "permanencia"),
    },
    "permanencia": {
        "display": "permanência e evasão",
        "intro": [
            [("Esta visão mostra ", False), ("por que os alunos saem", True), (": dois sinais do ", False), ("1º mês", True),
             (", atraso na ", False), ("1ª parcela", True), (" e ", False), ("pouco acesso ao AVA", True), (", antecipam a evasão.", False)],
            [("Os indicadores comparam a ", False), ("safra filtrada", True), (" com a do ano anterior; os gráficos mostram ", False),
             ("todas as safras", True), (".", False)],
        ],
        "sections": [("Quais sinais aparecem antes da evasão?", S1), ("O que explica a piora da safra 2026.1?", S2)],
        "cards": {
            "risco": ((16, C1, 1170, 480), "Quanto a evasão sobe com cada sinal de risco?"),
            "retencao": ((1202, C1, 702, 480), "A safra nova retém menos alunos?"),
            "pagamento": ((16, C2, 900, 460), "Qual forma de pagamento mais atrasa a 1ª parcela?"),
            "safras": ((932, C2, 972, 460), "Como as safras se comparam?"),
        },
        "footer": ("visao_geral", "captacao_midia"),
    },
    "captacao_midia": {
        "display": "captação e mídia",
        "intro": [
            [("Esta visão acompanha o ", False), ("funil", True), (" do lead à matrícula, o ", False), ("investimento em mídia", True),
             (" e o ", False), ("CAC", True), (".", False)],
            [("A conversão usa a ", False), ("matrícula do ERP", True), (", não a conversão reportada pela plataforma de anúncios.", False)],
        ],
        "sections": [("Quanto custa captar um aluno?", S1), ("Onde vale investir?", S2)],
        "cards": {
            "leads_mes": ((16, C1, 1170, 480), "Como a captação de leads evolui?"),
            "comparativo": ((1202, C1, 702, 480), "O que mudou contra o período anterior e o ano anterior?"),
            "conv_canal": ((16, C2, 620, 460), "Qual canal converte melhor?"),
            "invest_mes": ((652, C2, 620, 460), "Como o investimento evolui?"),
            "sessoes_canal": ((1288, C2, 616, 460), "Qual canal traz o visitante que vira lead?"),
        },
        "footer": ("permanencia", None),
    },
}

FOOTER_RECT = (16, 2006, 1888, 84)
FOOTER_PREV_RECT = (40, 2024, 340, 48)
FOOTER_NEXT_RECT = (1540, 2024, 340, 48)
PAGE_HEIGHT = 2106

PAGE_ORDER = ["visao_geral", "permanencia", "captacao_midia"]


def visual_rect(card_rect: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    x, y, w, h = card_rect
    dx, dy, dw, dh = VISUAL_INSET
    return x + dx, y + dy, w - dw, h - dh


def label_of(page_key: str | None) -> str:
    return next((lbl for k, lbl, _, _ in NAV_TABS if k == page_key), "")
