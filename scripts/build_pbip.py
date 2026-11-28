"""Gera o projeto Power BI (PBIP: modelo em TMDL + relatório em PBIR) a partir da Gold.

- Colunas e tipos vêm do schema real dos Parquet exportados (powerbi/data), então o TMDL
  nunca referencia coluna que não existe.
- Descrições de tabelas e colunas vêm do _gold.yml do dbt (uma fonte só de documentação).
- lineageTags e nomes de visuais são determinísticos (uuid5): rodar de novo não gera diff no Git.
- Medidas DAX, relacionamentos e páginas ficam declarados aqui, revisáveis em pull request.

Layout do relatório (1920 x 1080, padrão executivo):
  cabeçalho branco (marca, segmentadores, título narrativo) -> linha de KPIs -> gráfico principal
  + matriz de comparativos -> três visuais de detalhe. Cada visual tem título em caixa alta e
  subtítulo dinâmico (medida) que diz o achado, não só o assunto.

Uso: uv run python scripts/build_pbip.py
"""

from __future__ import annotations

import json
import os
import shutil
import uuid
from pathlib import Path

import sys

import duckdb
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report_layout as L  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "powerbi" / "data"
PBI = ROOT / "powerbi"
NAME = "EduAnalytics"
SM = PBI / f"{NAME}.SemanticModel"
RP = PBI / f"{NAME}.Report"
# caminho padrão (vai para o Git); para testar local sem mexer no repositório: EDU_GOLD_PATH=<pasta>\powerbi\data\
DEFAULT_GOLD_PATH = os.environ.get("EDU_GOLD_PATH", "C:\\edu-analytics-medallion\\powerbi\\data\\")
NS = uuid.UUID("6f1c2a52-1d0e-4c6e-9a51-0d6b1d2f8e10")

# paleta própria (tema em powerbi/theme/edu-theme.json)
INK, INK2, MUTED = "#1E2B37", "#4A5A6A", "#898781"
ACCENT, CONTEXT, DARK = "#1FA2A6", "#B8C2C8", "#1E2B37"
GOOD, BAD = "#1B8A5A", "#C0392B"
BORDER, DIVIDER = "#EEF0F2", "#F0F0F0"


def tag(*parts: str) -> str:
    return str(uuid.uuid5(NS, "/".join(parts)))


def hexid(*parts: str) -> str:
    return uuid.uuid5(NS, "/".join(parts)).hex[:20]


# ================================================================ modelo semântico

TYPE_MAP = {
    "VARCHAR": "string", "BIGINT": "int64", "INTEGER": "int64", "DOUBLE": "double",
    "DATE": "dateTime", "TIMESTAMP": "dateTime", "TIMESTAMP WITH TIME ZONE": "dateTime", "BOOLEAN": "boolean",
}
HIDDEN_KEYS = {"curso_id", "canal", "matricula_id", "candidato_id", "lead_id", "oportunidade_id", "titulo_id",
               "usuario_hash", "data_matricula", "data_entrada", "data_vencimento", "mes", "ordem_sinal_risco"}
SORT_BY = {("dim_calendario", "mes_ano"): "ano_mes_num", ("fct_matriculas", "sinal_risco"): "ordem_sinal_risco"}

RELATIONSHIPS = [
    ("fct_matriculas", "data_matricula", "dim_calendario", "data"),
    ("fct_matriculas", "curso_id", "dim_curso", "curso_id"),
    ("fct_matriculas", "canal", "dim_canal", "canal"),
    ("fct_leads", "data_entrada", "dim_calendario", "data"),
    ("fct_leads", "curso_id", "dim_curso", "curso_id"),
    ("fct_leads", "canal", "dim_canal", "canal"),
    ("fct_mensalidades", "data_vencimento", "dim_calendario", "data"),
    ("fct_mensalidades", "curso_id", "dim_curso", "curso_id"),
    ("fct_permanencia_mensal", "curso_id", "dim_curso", "curso_id"),
    ("fct_permanencia_mensal", "canal", "dim_canal", "canal"),
    ("fct_ga4_sessoes_dia", "data", "dim_calendario", "data"),
    ("fct_ga4_sessoes_dia", "canal", "dim_canal", "canal"),
    ("fct_ga4_usuarios_dia", "data", "dim_calendario", "data"),
    ("fct_midia_dia", "data", "dim_calendario", "data"),
    ("fct_midia_dia", "curso_id", "dim_curso", "curso_id"),
    ("fct_midia_dia", "canal", "dim_canal", "canal"),
    ("fct_metas", "mes", "dim_calendario", "data"),
    ("fct_metas", "area", "dim_area", "area"),
    ("dim_curso", "area", "dim_area", "area"),  # área filtra cursos (e por eles os fatos) e metas
]

INT, PCT, BRL = "#,0", "0.0%;-0.0%;0.0%", r"R$\ #,0;-R$\ #,0;R$\ #,0"

# Indicadores da matriz de comparativos: (grupo, ordem global, indicador, formato, melhor: 1 maior, -1 menor, 0 neutro)
COMPARATIVOS = [
    ("Visão geral", 1, "Matrículas", "int", 1),
    ("Visão geral", 2, "Mensalidade média", "brl", 1),
    ("Visão geral", 3, "Leads", "int", 1),
    ("Visão geral", 7, "Conversão lead em matrícula", "pct", 1),
    ("Visão geral", 11, "Faturado", "brl", 1),
    ("Visão geral", 12, "% Inadimplência", "pct", -1),
    ("Captação", 3, "Leads", "int", 1),
    ("Captação", 4, "Leads qualificados", "int", 1),
    ("Captação", 5, "Oportunidades", "int", 1),
    ("Captação", 6, "Matrículas do funil", "int", 1),
    ("Captação", 7, "Conversão lead em matrícula", "pct", 1),
    ("Captação", 8, "Investimento em mídia", "brl", 0),
    ("Captação", 9, "CAC Google Ads", "brl", -1),
    ("Captação", 10, "Sessões", "int", 1),
]
COMP_SWITCH = {
    "Matrículas": "[Matrículas]", "Mensalidade média": "[Mensalidade Média]", "Leads": "[Leads]",
    "Leads qualificados": "[Leads Qualificados]", "Oportunidades": "[Oportunidades]",
    "Matrículas do funil": "[Matrículas do Funil]", "Conversão lead em matrícula": "[Conversão Lead em Matrícula]",
    "Investimento em mídia": "[Investimento em Mídia]", "CAC Google Ads": "[CAC Google Ads]",
    "Sessões": "[Sessões]", "Faturado": "[Faturado]", "% Inadimplência": "[% Inadimplência]",
}


def _comp_text(value_measure: str) -> str:
    return (f"VAR v = {value_measure} VAR f = SELECTEDVALUE ( d_Comparativo[formato] ) RETURN "
            'IF ( ISBLANK ( v ), BLANK (), SWITCH ( f, "pct", FORMAT ( v, "0.0%" ), "brl", FORMAT ( v, "R$ #,0" ), FORMAT ( v, "#,0" ) ) )')


def _comp_delta(prev_measure: str) -> str:
    return (f"VAR a = [COMP Valor Atual] VAR p = {prev_measure} RETURN "
            'IF ( ISBLANK ( a ) || ISBLANK ( p ) || p = 0, BLANK (), FORMAT ( DIVIDE ( a - p, p ), "+0.0%;-0.0%;0.0%" ) )')


def _comp_color(prev_measure: str) -> str:
    return (f"VAR a = [COMP Valor Atual] VAR p = {prev_measure} VAR m = SELECTEDVALUE ( d_Comparativo[melhor] ) RETURN "
            f'IF ( ISBLANK ( a ) || ISBLANK ( p ) || m = 0 || a = p, "{MUTED}", IF ( ( a - p ) * m > 0, "{GOOD}", "{BAD}" ) )')


COMP_SWITCH_DAX = "SWITCH ( SELECTEDVALUE ( d_Comparativo[indicador] ), " + ", ".join(
    f'"{k}", {v}' for k, v in COMP_SWITCH.items()) + " )"
PERIODO_ANTERIOR = ("VAR minD = MIN ( dim_calendario[data] ) VAR maxD = MAX ( dim_calendario[data] ) "
                    "VAR n = INT ( maxD - minD ) + 1 RETURN CALCULATE ( [COMP Valor Atual], REMOVEFILTERS ( dim_calendario ), "
                    "DATESBETWEEN ( dim_calendario[data], minD - n, minD - 1 ) )")
CORTE_6M = ("VAR corte = EDATE ( CALCULATE ( MAX ( fct_matriculas[data_matricula] ), REMOVEFILTERS () ), -6 ) RETURN "
            "CALCULATE ( [Evasão em 6 Meses], KEEPFILTERS ( fct_matriculas[data_matricula] <= corte ) )")

# (nome, DAX, formato, pasta, descrição)
MEASURES = [
    # Captação
    ("Leads", "COUNTROWS ( fct_leads )", INT, "1. Captação", "Leads recebidos no CRM pela data de entrada (última reentrada)."),
    ("Leads Únicos", "CALCULATE ( [Leads], fct_leads[fl_lead_unico] = TRUE () )", INT, "1. Captação", "Leads consolidados por pessoa (primeiro lead de cada e-mail)."),
    ("Leads Qualificados", "CALCULATE ( [Leads], fct_leads[fl_qualificado] = TRUE () )", INT, "1. Captação", "Leads com status Qualificado no CRM."),
    ("Oportunidades", "CALCULATE ( [Leads], fct_leads[fl_oportunidade] = TRUE () )", INT, "1. Captação", "Leads que viraram oportunidade."),
    ("Matrículas do Funil", "CALCULATE ( [Leads], fct_leads[fl_matricula] = TRUE () )", INT, "1. Captação", "Leads que viraram matrícula (venda líquida), pela data de entrada do lead."),
    ("Conversão Lead em Matrícula", "DIVIDE ( [Matrículas do Funil], [Leads] )", PCT, "1. Captação", "Matrículas do funil sobre leads."),
    ("Conversão Qualificado em Matrícula", "DIVIDE ( [Matrículas do Funil], [Leads Qualificados] )", PCT, "1. Captação", "Matrículas do funil sobre leads qualificados."),
    # Matrículas
    ("Matrículas", "CALCULATE ( COUNTROWS ( fct_matriculas ), fct_matriculas[fl_venda_liquida] = TRUE () )", INT, "2. Matrículas", "Venda líquida: matrículas sem devolução e com valor maior que zero, pela data da matrícula."),
    ("Matrículas Mês Anterior", "CALCULATE ( [Matrículas], REMOVEFILTERS ( dim_calendario ), DATEADD ( dim_calendario[data], -1, MONTH ) )", INT, "2. Matrículas", "Matrículas no mês anterior ao período filtrado."),
    ("Matrículas Ano Anterior", "CALCULATE ( [Matrículas], REMOVEFILTERS ( dim_calendario ), SAMEPERIODLASTYEAR ( dim_calendario[data] ) )", INT, "2. Matrículas", "Matrículas no mesmo período do ano anterior."),
    ("Var % Matrículas vs Ano Anterior", "DIVIDE ( [Matrículas] - [Matrículas Ano Anterior], [Matrículas Ano Anterior] )", "+0.0%;-0.0%;0.0%", "2. Matrículas", "Variação das matrículas contra o mesmo período do ano anterior."),
    ("Meta de Matrículas", "SUM ( fct_metas[meta_matriculas] )", INT, "2. Matrículas", "Meta mensal de matrículas da planilha do comercial."),
    ("% Atingimento da Meta", "DIVIDE ( [Matrículas], [Meta de Matrículas] )", PCT, "2. Matrículas", "Matrículas sobre a meta."),
    ("Mensalidade Média", "CALCULATE ( AVERAGE ( fct_matriculas[valor_mensalidade] ), fct_matriculas[fl_venda_liquida] = TRUE () )", BRL, "2. Matrículas", "Mensalidade média contratada, já com desconto de cupom."),
    # Permanência
    ("Alunos Evadidos", "CALCULATE ( [Matrículas], fct_matriculas[fl_evasao] = TRUE () )", INT, "3. Permanência", "Matrículas canceladas ou trancadas sem retorno até a data de corte."),
    ("Taxa de Evasão", "DIVIDE ( [Alunos Evadidos], [Matrículas] )", PCT, "3. Permanência", "Evadidos sobre matrículas da mesma safra ou período de ingresso."),
    ("Evasão em 6 Meses", "DIVIDE ( CALCULATE ( [Matrículas], fct_matriculas[fl_evasao] = TRUE (), fct_matriculas[meses_ate_evasao] <= 6 ), [Matrículas] )", PCT, "3. Permanência", "Evadidos nos 6 primeiros meses sobre matrículas."),
    ("Evasão em 6 Meses (safras completas)", CORTE_6M, PCT, "3. Permanência", "Evasão em 6 meses só de matrículas com 6 meses de observação até a data de corte."),
    ("% Atraso na 1ª Parcela", "DIVIDE ( CALCULATE ( [Matrículas], fct_matriculas[fl_atraso_1a_parcela] = TRUE () ), [Matrículas] )", PCT, "3. Permanência", "Matrículas com a 1ª mensalidade paga com mais de 30 dias de atraso ou em aberto."),
    ("% Baixo Engajamento no AVA", "DIVIDE ( CALCULATE ( [Matrículas], fct_matriculas[fl_baixo_engajamento] = TRUE () ), [Matrículas] )", PCT, "3. Permanência", "Matrículas com menos de 60 minutos no AVA nas 4 primeiras semanas."),
    ("Retenção", "DIVIDE ( CALCULATE ( COUNTROWS ( fct_permanencia_mensal ), fct_permanencia_mensal[fl_ativo] = TRUE () ), COUNTROWS ( fct_permanencia_mensal ) )", PCT, "3. Permanência", "Percentual de alunos ativos no mês desde o ingresso (use com mes_desde_ingresso e safra)."),
    # Financeiro
    ("Faturado", "SUM ( fct_mensalidades[valor] )", BRL, "4. Financeiro", "Valor das mensalidades pela data de vencimento."),
    ("Recebido", "SUM ( fct_mensalidades[valor_pago] )", BRL, "4. Financeiro", "Valor das mensalidades pagas."),
    ("Inadimplência", "CALCULATE ( [Faturado], fct_mensalidades[fl_inadimplente] = TRUE () )", BRL, "4. Financeiro", "Mensalidades vencidas há mais de 30 dias e não pagas na data de corte."),
    ("% Inadimplência", "DIVIDE ( [Inadimplência], [Faturado] )", PCT, "4. Financeiro", "Inadimplência sobre faturado."),
    # Mídia e site
    ("Investimento em Mídia", "SUM ( fct_midia_dia[custo] )", BRL, "5. Mídia e site", "Custo do Google Ads."),
    ("Conversões da Plataforma", "SUM ( fct_midia_dia[conversoes_plataforma] )", INT, "5. Mídia e site", "Conversões reportadas pelo Google Ads (costumam ser maiores que os leads do CRM)."),
    ("CAC Google Ads", "DIVIDE ( [Investimento em Mídia], CALCULATE ( [Matrículas], dim_canal[canal] = \"Google Ads\" ) )", BRL, "5. Mídia e site", "Investimento do Google Ads por matrícula vinda do Google Ads."),
    ("Sessões", "SUM ( fct_ga4_sessoes_dia[sessoes] )", INT, "5. Mídia e site", "Sessões do GA4 (usuário + id da sessão), sem as cópias da sincronização."),
    ("Usuários", "DISTINCTCOUNT ( fct_ga4_usuarios_dia[usuario_hash] )", INT, "5. Mídia e site", "Usuários distintos do GA4 no período."),
    ("% Sessões Engajadas", "DIVIDE ( SUM ( fct_ga4_sessoes_dia[sessoes_engajadas] ), [Sessões] )", PCT, "5. Mídia e site", "Sessões engajadas sobre sessões."),
    ("Conversão do Site em Lead", "DIVIDE ( SUM ( fct_ga4_sessoes_dia[sessoes_lead] ), [Sessões] )", PCT, "5. Mídia e site", "Sessões com formulário enviado sobre sessões."),
    # Comparativos (matriz período x período anterior x ano anterior)
    ("COMP Valor Atual", COMP_SWITCH_DAX, "", "6. Comparativos", "Valor do indicador da linha da matriz de comparativos no período filtrado."),
    ("COMP Período Anterior Valor", PERIODO_ANTERIOR, "", "6. Comparativos", "Mesmo indicador no período imediatamente anterior, com a mesma quantidade de dias."),
    ("COMP Ano Anterior Valor", "CALCULATE ( [COMP Valor Atual], REMOVEFILTERS ( dim_calendario ), SAMEPERIODLASTYEAR ( dim_calendario[data] ) )", "", "6. Comparativos", "Mesmo indicador no mesmo período do ano anterior."),
    ("COMP Período", _comp_text("[COMP Valor Atual]"), "", "6. Comparativos", "Valor atual formatado."),
    ("COMP Período Anterior", _comp_text("[COMP Período Anterior Valor]"), "", "6. Comparativos", "Período anterior formatado."),
    ("COMP Δ Período Anterior", _comp_delta("[COMP Período Anterior Valor]"), "", "6. Comparativos", "Variação contra o período anterior."),
    ("COMP Ano Anterior", _comp_text("[COMP Ano Anterior Valor]"), "", "6. Comparativos", "Ano anterior formatado."),
    ("COMP Δ Ano Anterior", _comp_delta("[COMP Ano Anterior Valor]"), "", "6. Comparativos", "Variação contra o ano anterior."),
    ("COMP Cor Δ Período Anterior", _comp_color("[COMP Período Anterior Valor]"), "", "6. Comparativos", "Verde quando melhora, vermelho quando piora (respeita se maior ou menor é melhor)."),
    ("COMP Cor Δ Ano Anterior", _comp_color("[COMP Ano Anterior Valor]"), "", "6. Comparativos", "Verde quando melhora, vermelho quando piora."),
    # Subtítulos narrativos (storytelling: o achado no subtítulo de cada visual)
    ("Subtítulo Matrículas",
     '"No período: " & FORMAT ( [Matrículas], "#,0" ) & " matrículas · " & FORMAT ( [% Atingimento da Meta], "0%" ) & " da meta · " & FORMAT ( [Var % Matrículas vs Ano Anterior], "+0%;-0%;0%" ) & " vs ano anterior. O gráfico mostra o histórico completo."',
     "", "7. Narrativa", "Resumo das matrículas do período para o subtítulo."),
    ("Subtítulo Comparativo",
     '"Período filtrado contra o período anterior (mesmo número de dias) e o mesmo período do ano anterior. Verde melhora, vermelho piora."',
     "", "7. Narrativa", "Como ler a matriz de comparativos."),
    ("Subtítulo Canal",
     'VAR melhor = CONCATENATEX ( TOPN ( 1, FILTER ( VALUES ( dim_canal[canal] ), [Leads] > 300 ), [Conversão Lead em Matrícula], DESC ), dim_canal[canal] ) '
     'RETURN "Maior conversão de lead em matrícula: " & melhor & " (" & FORMAT ( CALCULATE ( [Conversão Lead em Matrícula], dim_canal[canal] = melhor ), "0.0%" ) & ")."',
     "", "7. Narrativa", "Canal com a melhor conversão no período."),
    ("Subtítulo Evasão",
     'VAR dois = CALCULATE ( [Evasão em 6 Meses (safras completas)], fct_matriculas[sinal_risco] = "Os dois sinais" ) '
     'VAR nenhum = CALCULATE ( [Evasão em 6 Meses (safras completas)], fct_matriculas[sinal_risco] = "Nenhum sinal" ) '
     'RETURN "Com os dois sinais, " & FORMAT ( dois, "0%" ) & " saem em até 6 meses; sem sinal, " & FORMAT ( nenhum, "0%" ) & ". Os dois aparecem no 1º mês."',
     "", "7. Narrativa", "Achado principal da evasão por sinal de risco."),
    ("Subtítulo Retenção",
     'VAR r25 = CALCULATE ( [Retenção], fct_permanencia_mensal[safra] = "2025.1", fct_permanencia_mensal[mes_desde_ingresso] = 6 ) '
     'VAR r26 = CALCULATE ( [Retenção], fct_permanencia_mensal[safra] = "2026.1", fct_permanencia_mensal[mes_desde_ingresso] = 6 ) '
     'RETURN "No 6º mês, a safra 2026.1 retém " & FORMAT ( r26, "0%" ) & " dos alunos, contra " & FORMAT ( r25, "0%" ) & " da 2025.1."',
     "", "7. Narrativa", "Comparação da retenção no 6º mês entre safras."),
    ("Subtítulo Pagamento",
     'VAR b = CALCULATE ( [% Atraso na 1ª Parcela], fct_matriculas[forma_pagamento] = "Boleto - 1ª parcela em 30 dias" ) '
     'VAR c = CALCULATE ( [% Atraso na 1ª Parcela], fct_matriculas[forma_pagamento] = "Cartão de crédito" ) '
     'RETURN "O boleto com 1ª parcela em 30 dias atrasa em " & FORMAT ( b, "0%" ) & " dos casos; o cartão, em " & FORMAT ( c, "0%" ) & "."',
     "", "7. Narrativa", "Atraso na 1ª parcela por forma de pagamento."),
    ("Subtítulo Captação",
     '"No período: " & FORMAT ( [Leads], "#,0" ) & " leads · " & FORMAT ( [Conversão Lead em Matrícula], "0.0%" ) & " viram matrícula · CAC do Google Ads " & FORMAT ( [CAC Google Ads], "R$ #,0" ) & "."',
     "", "7. Narrativa", "Resumo do funil do período."),
]


# ---------------------------------------------------------------- camada analítica do relatório
# Comparação de cada KPI (é bom ou ruim?), valores do resumo interativo e ações sugeridas por regra.

UP, DOWN, FLAT = "▲ ", "▼ ", "● "
CORTE = "CALCULATE ( MAX ( fct_matriculas[data_matricula] ), REMOVEFILTERS () )"


def _base(m: str, kind: str) -> tuple[str, str]:
    """Medida de base: período anterior (mesmo número de dias) ou mesmo período do ano anterior."""
    name = f"Base {kind} · {m}"
    if kind == "PA":
        dax = ("VAR minD = MIN ( dim_calendario[data] ) VAR maxD = MAX ( dim_calendario[data] ) VAR n = INT ( maxD - minD ) + 1 "
               f"RETURN CALCULATE ( [{m}], REMOVEFILTERS ( dim_calendario ), DATESBETWEEN ( dim_calendario[data], minD - n, minD - 1 ) )")
    else:
        dax = f"CALCULATE ( [{m}], REMOVEFILTERS ( dim_calendario ), SAMEPERIODLASTYEAR ( dim_calendario[data] ) )"
    return name, dax


def kpi_delta(m: str, kind: str, mode: str, better: int, label: str | None = None) -> tuple[str, str]:
    """Cria (se faltar) as medidas Base, KPI Δ e KPI Cor de um indicador; devolve (texto, cor)."""
    base_name, base_dax = _base(m, kind)
    label = label or ("anterior" if kind == "PA" else "ano ant.")  # curto: cabe na coluna do KPI
    diff = "a - p" if mode == "pp" else "DIVIDE ( a - p, p )"
    shown = 'FORMAT ( ABS ( d ) * 100, "0.0" ) & " p.p."' if mode == "pp" else 'FORMAT ( ABS ( d ), "0.0%" )'
    # o tipo de comparação entra no nome: a mesma medida pode ser comparada com o período anterior numa página
    # e com o ano anterior em outra
    text_name, color_name = f"KPI Δ {kind} · {m}", f"KPI Cor {kind} · {m}"
    text = (f"VAR a = [{m}] VAR p = [{base_name}] VAR d = {diff} RETURN "
            f'IF ( ISBLANK ( a ) || ISBLANK ( p ), "sem base de comparação", '
            f'IF ( d > 0, "{UP}", IF ( d < 0, "{DOWN}", "{FLAT}" ) ) & {shown} & " vs {label}" )')
    col = (f"VAR a = [{m}] VAR p = [{base_name}] VAR d = a - p RETURN "
           f'IF ( ISBLANK ( a ) || ISBLANK ( p ) || {better} = 0 || d = 0, "{L.ON_DARK_SOFT}", '
           f'IF ( d * {better} > 0, "#5BE0A8", "#FF8A80" ) )')
    for n, dax, desc in ((base_name, base_dax, f"{m} na base de comparação ({label})."),
                         (text_name, text, f"Variação de {m} contra o {label}, com seta."),
                         (color_name, col, f"Cor da variação de {m}: verde melhora, vermelho piora.")):
        if n not in _NAMES:
            MEASURES.append((n, dax, "", "8. KPIs", desc))
            _NAMES.add(n)
    return text_name, color_name


def _add(name: str, dax: str, folder: str, desc: str) -> str:
    if name not in _NAMES:
        MEASURES.append((name, dax, "", folder, desc))
        _NAMES.add(name)
    return name


def _replace(name: str, dax: str) -> None:
    for i, (n, _d, f, folder, desc) in enumerate(MEASURES):
        if n == name:
            MEASURES[i] = (n, dax, f, folder, desc)


_NAMES = {m[0] for m in MEASURES}

# deltas especiais da visão geral
_add("KPI Δ · % Atingimento da Meta",
     'VAR f = [Meta de Matrículas] - [Matrículas] RETURN IF ( ISBLANK ( [Meta de Matrículas] ), "sem meta no período", '
     'IF ( f > 0, "Faltam " & FORMAT ( f, "#,0" ) & " de " & FORMAT ( [Meta de Matrículas], "#,0" ), '
     '"Meta de " & FORMAT ( [Meta de Matrículas], "#,0" ) & " batida" ) )', "8. KPIs", "Quanto falta para a meta.")
_add("KPI Cor · % Atingimento da Meta", f'IF ( [% Atingimento da Meta] >= 1, "#5BE0A8", "#FF8A80" )', "8. KPIs", "Verde quando bate a meta.")
_add("KPI Δ · Var % Matrículas vs Ano Anterior",
     'IF ( ISBLANK ( [Matrículas Ano Anterior] ), "sem ano anterior", FORMAT ( [Matrículas Ano Anterior], "#,0" ) & " no ano anterior" )',
     "8. KPIs", "Matrículas do ano anterior.")
_add("KPI Cor · Var % Matrículas vs Ano Anterior",
     f'IF ( [Var % Matrículas vs Ano Anterior] > 0, "#5BE0A8", IF ( [Var % Matrículas vs Ano Anterior] < 0, "#FF8A80", "{L.ON_DARK_SOFT}" ) )',
     "8. KPIs", "Verde quando cresce.")

# subtítulos dos gráficos de evolução: ignoram o filtro de período, então falam do ano corrente até a data de corte
_replace("Subtítulo Matrículas",
         f"VAR corte = {CORTE} VAR y = YEAR ( corte ) "
         "VAR a = CALCULATE ( [Matrículas], REMOVEFILTERS ( dim_calendario ), dim_calendario[ano] = y, dim_calendario[data] <= corte ) "
         "VAR m = CALCULATE ( [Meta de Matrículas], REMOVEFILTERS ( dim_calendario ), dim_calendario[ano] = y, dim_calendario[data] <= corte ) "
         "VAR aa = CALCULATE ( [Matrículas], REMOVEFILTERS ( dim_calendario ), dim_calendario[ano] = y - 1, dim_calendario[data] <= EDATE ( corte, -12 ) ) "
         'RETURN "Em " & y & " até " & FORMAT ( corte, "dd/mm" ) & ": " & FORMAT ( a, "#,0" ) & " matrículas, " & FORMAT ( DIVIDE ( a, m ), "0%" ) '
         '& " da meta acumulada e " & FORMAT ( DIVIDE ( a - aa, aa ), "+0%;-0%" ) & " contra o mesmo período de " & ( y - 1 ) & "."')
_replace("Subtítulo Captação",
         f"VAR corte = {CORTE} VAR y = YEAR ( corte ) "
         "VAR l = CALCULATE ( [Leads], REMOVEFILTERS ( dim_calendario ), dim_calendario[ano] = y, dim_calendario[data] <= corte ) "
         "VAR la = CALCULATE ( [Leads], REMOVEFILTERS ( dim_calendario ), dim_calendario[ano] = y - 1, dim_calendario[data] <= EDATE ( corte, -12 ) ) "
         "VAR c = CALCULATE ( [Conversão Lead em Matrícula], REMOVEFILTERS ( dim_calendario ), dim_calendario[ano] = y, dim_calendario[data] <= corte ) "
         "VAR ca = CALCULATE ( [Conversão Lead em Matrícula], REMOVEFILTERS ( dim_calendario ), dim_calendario[ano] = y - 1, dim_calendario[data] <= EDATE ( corte, -12 ) ) "
         'RETURN "Em " & y & " até " & FORMAT ( corte, "dd/mm" ) & ": " & FORMAT ( l, "#,0" ) & " leads (" & FORMAT ( DIVIDE ( l - la, la ), "+0%;-0%" ) '
         '& " vs " & ( y - 1 ) & ") e conversão em matrícula de " & FORMAT ( c, "0.0%" ) & " (" & ( y - 1 ) & ": " & FORMAT ( ca, "0.0%" ) & ")."')

# KPIs de cada página: (medida, rótulo, texto da comparação, cor da comparação)
KPIS = {
    "visao_geral": [
        ("Matrículas", "Matrículas", *kpi_delta("Matrículas", "PA", "pct", 1)),
        ("% Atingimento da Meta", "% da meta", "KPI Δ · % Atingimento da Meta", "KPI Cor · % Atingimento da Meta"),
        ("Var % Matrículas vs Ano Anterior", "vs ano anterior", "KPI Δ · Var % Matrículas vs Ano Anterior", "KPI Cor · Var % Matrículas vs Ano Anterior"),
        ("Mensalidade Média", "Mensalidade média", *kpi_delta("Mensalidade Média", "PA", "pct", 1)),
        ("Leads", "Leads", *kpi_delta("Leads", "PA", "pct", 1)),
        ("Conversão Lead em Matrícula", "Lead → matrícula", *kpi_delta("Conversão Lead em Matrícula", "PA", "pp", 1)),
        ("% Atraso na 1ª Parcela", "Atraso na 1ª parcela", *kpi_delta("% Atraso na 1ª Parcela", "AA", "pp", -1)),
        ("% Inadimplência", "Inadimplência", *kpi_delta("% Inadimplência", "AA", "pp", -1)),
    ],
    "permanencia": [
        ("Matrículas", "Matrículas da safra", *kpi_delta("Matrículas", "AA", "pct", 1)),
        ("Evasão em 6 Meses (safras completas)", "Evasão em 6 meses", *kpi_delta("Evasão em 6 Meses (safras completas)", "AA", "pp", -1)),
        ("% Atraso na 1ª Parcela", "Atraso na 1ª parcela", *kpi_delta("% Atraso na 1ª Parcela", "AA", "pp", -1)),
        ("% Baixo Engajamento no AVA", "Pouco acesso ao AVA", *kpi_delta("% Baixo Engajamento no AVA", "AA", "pp", -1)),
        ("% Inadimplência", "Inadimplência", *kpi_delta("% Inadimplência", "AA", "pp", -1)),
    ],
    "captacao_midia": [
        ("Leads", "Leads", *kpi_delta("Leads", "PA", "pct", 1)),
        ("Leads Qualificados", "Qualificados", *kpi_delta("Leads Qualificados", "PA", "pct", 1)),
        ("Oportunidades", "Oportunidades", *kpi_delta("Oportunidades", "PA", "pct", 1)),
        ("Matrículas do Funil", "Matrículas do funil", *kpi_delta("Matrículas do Funil", "PA", "pct", 1)),
        ("Conversão Lead em Matrícula", "Lead → matrícula", *kpi_delta("Conversão Lead em Matrícula", "PA", "pp", 1)),
        ("Investimento em Mídia", "Investimento", *kpi_delta("Investimento em Mídia", "AA", "pct", 0)),
        ("CAC Google Ads", "CAC Google Ads", *kpi_delta("CAC Google Ads", "AA", "pct", -1)),
        ("Sessões", "Sessões no site", *kpi_delta("Sessões", "PA", "pct", 1)),
    ],
}

# valores do resumo interativo (texto já formatado)
UI = {
    "UI Matrículas": 'FORMAT ( [Matrículas], "#,0" )',
    "UI % Meta": 'FORMAT ( [% Atingimento da Meta], "0%" )',
    "UI Var AA": 'FORMAT ( [Var % Matrículas vs Ano Anterior], "+0.0%;-0.0%" )',
    "UI Canal Top": ('VAR c = MAXX ( TOPN ( 1, VALUES ( dim_canal[canal] ), [Matrículas], DESC ), dim_canal[canal] ) '
                     'RETURN c & " (" & FORMAT ( DIVIDE ( CALCULATE ( [Matrículas], dim_canal[canal] = c ), [Matrículas] ), "0%" ) & ")"'),
    "UI Conversão": 'FORMAT ( [Conversão Lead em Matrícula], "0.0%" )',
    "UI Conversão Anterior": 'FORMAT ( [Base PA · Conversão Lead em Matrícula], "0.0%" )',
    "UI Conversão Direção": ('VAR a = [Conversão Lead em Matrícula] VAR p = [Base PA · Conversão Lead em Matrícula] '
                             'RETURN IF ( a > p, "acima", IF ( a < p, "abaixo", "igual" ) )'),
    "UI Atraso": 'FORMAT ( [% Atraso na 1ª Parcela], "0%" )',
    "UI Atraso AA": 'FORMAT ( [Base AA · % Atraso na 1ª Parcela], "0%" )',
    "UI Inadimplência": 'FORMAT ( [% Inadimplência], "0.0%" )',
    "UI Evasão 6m": 'FORMAT ( [Evasão em 6 Meses (safras completas)], "0%" )',
    "UI Evasão Dois": 'FORMAT ( CALCULATE ( [Evasão em 6 Meses (safras completas)], fct_matriculas[sinal_risco] = "Os dois sinais" ), "0%" )',
    "UI Evasão Nenhum": 'FORMAT ( CALCULATE ( [Evasão em 6 Meses (safras completas)], fct_matriculas[sinal_risco] = "Nenhum sinal" ), "0%" )',
    "UI Atraso Boleto": 'FORMAT ( CALCULATE ( [% Atraso na 1ª Parcela], fct_matriculas[forma_pagamento] = "Boleto - 1ª parcela em 30 dias" ), "0%" )',
    "UI Leads": 'FORMAT ( [Leads], "#,0" )',
    "UI Matrículas Funil": 'FORMAT ( [Matrículas do Funil], "#,0" )',
    "UI Canal Conv Top": ('VAR c = MAXX ( TOPN ( 1, FILTER ( VALUES ( dim_canal[canal] ), [Leads] > 300 ), [Conversão Lead em Matrícula], DESC ), dim_canal[canal] ) '
                          'RETURN c & " (" & FORMAT ( CALCULATE ( [Conversão Lead em Matrícula], dim_canal[canal] = c ), "0.0%" ) & ")"'),
    "UI Investimento": 'FORMAT ( [Investimento em Mídia], "R$ #,0" )',
    "UI CAC": 'FORMAT ( [CAC Google Ads], "R$ #,0" )',
    "UI CAC Var": 'FORMAT ( DIVIDE ( [CAC Google Ads] - [Base AA · CAC Google Ads], [Base AA · CAC Google Ads] ), "+0%;-0%" )',
    "UI Conv Site": 'FORMAT ( [Conversão do Site em Lead], "0.0%" )',
}
for _n, _d in UI.items():
    _add(_n, _d, "9. Resumo", "Valor formatado usado no resumo interativo.")

# resumo interativo: texto fixo intercalado com valores (negrito)
RESUMO = {
    "visao_geral": [
        [("No período, a escola fez ", False), ("UI Matrículas", "v"), (" matrículas, ", True), ("UI % Meta", "v"), (" da meta", True),
         (" e ", False), ("UI Var AA", "v"), (" contra o ano anterior. O canal que mais trouxe matrículas foi ", False), ("UI Canal Top", "v"), (".", False)],
        [("A conversão de lead em matrícula ficou em ", False), ("UI Conversão", "v"), (", ", False), ("UI Conversão Direção", "v"),
         (" do período anterior (", False), ("UI Conversão Anterior", "v"), ("). O atraso na 1ª parcela está em ", False), ("UI Atraso", "v"),
         (" e a inadimplência em ", False), ("UI Inadimplência", "v"), (".", False)],
    ],
    "permanencia": [
        [("Das matrículas com 6 meses de observação, ", False), ("UI Evasão 6m", "v"), (" evadiram em até 6 meses", True),
         (". Quando o aluno atrasa a 1ª parcela e acessa pouco o AVA no 1º mês, a evasão chega a ", False), ("UI Evasão Dois", "v"),
         ("; sem nenhum sinal, fica em ", False), ("UI Evasão Nenhum", "v"), (".", False)],
        [("Na safra filtrada, ", False), ("UI Atraso", "v"), (" atrasaram a 1ª parcela", True), (", contra ", False), ("UI Atraso AA", "v"),
         (" no ano anterior. O ", False), ("boleto com 1ª parcela em 30 dias", True), (" atrasa em ", False), ("UI Atraso Boleto", "v"), (" dos casos.", False)],
    ],
    "captacao_midia": [
        [("No período, ", False), ("UI Leads", "v"), (" leads", True), (" geraram ", False), ("UI Matrículas Funil", "v"), (" matrículas", True),
         (", conversão de ", False), ("UI Conversão", "v"), (" (", False), ("UI Conversão Direção", "v"), (" do período anterior). O canal que mais converte é ", False),
         ("UI Canal Conv Top", "v"), (".", False)],
        [("O Google Ads investiu ", False), ("UI Investimento", "v"), (", com CAC de ", False), ("UI CAC", "v"), (" (", False), ("UI CAC Var", "v"),
         (" contra o ano anterior). O site converteu ", False), ("UI Conv Site", "v"), (" das sessões em lead.", False)],
    ],
}

# ações sugeridas: regras em ordem de prioridade (condição, texto); cada página mostra até 3
REGRAS = {
    "visao_geral": [
        ("[% Atingimento da Meta] < 0.95",
         '"• Matrículas em " & FORMAT ( [% Atingimento da Meta], "0%" ) & " da meta: reforçar a captação em " '
         '& MAXX ( TOPN ( 1, FILTER ( VALUES ( dim_area[area] ), NOT ISBLANK ( dim_area[area] ) && NOT ISBLANK ( [% Atingimento da Meta] ) ), '
         '[% Atingimento da Meta], ASC ), dim_area[area] ) & ", a área mais longe da meta."'),
        ("[Conversão Lead em Matrícula] < [Base PA · Conversão Lead em Matrícula]",
         '"• A conversão de lead caiu para " & FORMAT ( [Conversão Lead em Matrícula], "0.0%" ) & " (era " '
         '& FORMAT ( [Base PA · Conversão Lead em Matrícula], "0.0%" ) & "): revisar o tempo do primeiro contato do comercial."'),
        ("[% Atraso na 1ª Parcela] > 0.15",
         '"• " & FORMAT ( [% Atraso na 1ª Parcela], "0%" ) & " atrasaram a 1ª parcela: cobrar na 1ª semana e rever o boleto com 1ª parcela em 30 dias."'),
        ("[% Inadimplência] > [Base AA · % Inadimplência]",
         '"• Inadimplência subiu para " & FORMAT ( [% Inadimplência], "0.0%" ) & " (ano anterior: " '
         '& FORMAT ( [Base AA · % Inadimplência], "0.0%" ) & "): priorizar a régua de cobrança acima de 30 dias."'),
        ("[Var % Matrículas vs Ano Anterior] > 0.1",
         '"• Matrículas " & FORMAT ( [Var % Matrículas vs Ano Anterior], "+0%" ) & " sobre o ano anterior: manter o investimento nos canais que mais convertem."'),
    ],
    "permanencia": [
        ('CALCULATE ( [Evasão em 6 Meses (safras completas)], fct_matriculas[sinal_risco] = "Os dois sinais" ) > 0.4',
         '"• Criar alerta de retenção no 1º mês para quem atrasa a 1ª parcela e acessa pouco o AVA (" '
         '& FORMAT ( CALCULATE ( [Evasão em 6 Meses (safras completas)], fct_matriculas[sinal_risco] = "Os dois sinais" ), "0%" ) & " saem em até 6 meses)."'),
        ('CALCULATE ( [% Atraso na 1ª Parcela], fct_matriculas[forma_pagamento] = "Boleto - 1ª parcela em 30 dias" ) > 0.25',
         '"• Rever o boleto com 1ª parcela em 30 dias (" & FORMAT ( CALCULATE ( [% Atraso na 1ª Parcela], '
         'fct_matriculas[forma_pagamento] = "Boleto - 1ª parcela em 30 dias" ), "0%" ) & " de atraso) ou exigir entrada no ato da matrícula."'),
        ("[% Baixo Engajamento no AVA] > 0.15",
         '"• " & FORMAT ( [% Baixo Engajamento no AVA], "0%" ) & " acessam pouco o AVA nas 4 primeiras semanas: contato do tutor na 1ª semana."'),
        ("[% Atraso na 1ª Parcela] > [Base AA · % Atraso na 1ª Parcela]",
         '"• O atraso na 1ª parcela subiu para " & FORMAT ( [% Atraso na 1ª Parcela], "0%" ) & " (ano anterior: " '
         '& FORMAT ( [Base AA · % Atraso na 1ª Parcela], "0%" ) & "): acompanhar a safra mês a mês."'),
    ],
    "captacao_midia": [
        ("[Conversão Lead em Matrícula] < [Base PA · Conversão Lead em Matrícula]",
         '"• A conversão de lead caiu para " & FORMAT ( [Conversão Lead em Matrícula], "0.0%" ) & " (era " '
         '& FORMAT ( [Base PA · Conversão Lead em Matrícula], "0.0%" ) & "): revisar o tempo do primeiro contato e a qualidade dos leads pagos."'),
        ("[CAC Google Ads] > [Base AA · CAC Google Ads]",
         '"• CAC do Google Ads em " & FORMAT ( [CAC Google Ads], "R$ #,0" ) & " (" & FORMAT ( DIVIDE ( [CAC Google Ads] - [Base AA · CAC Google Ads], '
         '[Base AA · CAC Google Ads] ), "+0%" ) & " vs ano anterior): revisar lances e palavras-chave de menor conversão."'),
        ("TRUE ()",
         '"• " & MAXX ( TOPN ( 1, FILTER ( VALUES ( dim_canal[canal] ), [Leads] > 300 ), [Conversão Lead em Matrícula], DESC ), dim_canal[canal] ) '
         '& " é o canal que mais converte: ampliar esse canal antes de aumentar a mídia paga."'),
        ("[Conversão do Site em Lead] < 0.08",
         '"• O site converte " & FORMAT ( [Conversão do Site em Lead], "0.0%" ) & " das sessões em lead: testar a página de inscrição dos cursos mais visitados."'),
    ],
}

ACOES: dict[str, list[str]] = {}
for _page, _rules in REGRAS.items():
    _rows = " , ".join(f'ROW ( "p", {i}, "ok", {cond}, "txt", {txt} )' for i, (cond, txt) in enumerate(_rules, 1))
    ACOES[_page] = []
    for _n in (1, 2, 3):
        _fallback = '"• Indicadores dentro do esperado no período: manter o plano atual."' if _n == 1 else "BLANK ()"
        _dax = (f"VAR t = UNION ( {_rows} ) VAR f = FILTER ( t, [ok] ) "
                f"RETURN IF ( COUNTROWS ( f ) < {_n}, {_fallback}, MAXX ( TOPN ( 1, TOPN ( {_n}, f, [p], ASC ), [p], DESC ), [txt] ) )")
        ACOES[_page].append(_add(f"Ação {_page} {_n}", _dax, "10. Ações", f"Ação sugerida nº {_n} da página {_page}, pela regra de maior prioridade que se aplica."))


def read_schemas() -> dict[str, list[tuple[str, str]]]:
    schemas = {}
    with duckdb.connect() as con:
        for f in sorted(DATA.glob("*.parquet")):
            rows = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{f.as_posix()}')").fetchall()
            schemas[f.stem] = [(r[0], r[1]) for r in rows]
    return schemas


def read_docs() -> dict:
    spec = yaml.safe_load((ROOT / "dbt" / "models" / "gold" / "_gold.yml").read_text(encoding="utf-8"))
    docs = {}
    for m in spec["models"]:
        docs[m["name"]] = {
            "_table": " ".join(str(m.get("description", "")).split()),
            **{c["name"]: " ".join(str(c.get("description", "")).split()) for c in m.get("columns", []) if c.get("description")},
        }
    return docs


def _partition(name: str, m_lines: list[str]) -> list[str]:
    out = [f"\tpartition {name} = m", "\t\tmode: import", "\t\tsource ="]
    out += [f"\t\t\t\t{line}" for line in m_lines]
    return out + [""]


def _column(table: str, col: str, dtype: str, desc: str | None) -> list[str]:
    tm_type = TYPE_MAP.get(dtype, "string")
    lines = [f"\t/// {desc}"] if desc else []
    lines += [f"\tcolumn {col}", f"\t\tdataType: {tm_type}"]
    if dtype == "DATE":
        lines.append("\t\tformatString: dd/MM/yyyy")
    elif tm_type == "double":
        lines.append("\t\tformatString: #,0.00")
    elif tm_type == "int64":
        lines.append("\t\tformatString: 0")
    if table == "dim_calendario" and col == "data":
        lines.append("\t\tisKey")
    if col in HIDDEN_KEYS and (table.startswith("fct_") or col == "ordem_sinal_risco"):
        lines.append("\t\tisHidden")
    lines += [f"\t\tlineageTag: {tag('column', table, col)}", "\t\tsummarizeBy: none", f"\t\tsourceColumn: {col}"]
    if (table, col) in SORT_BY:
        lines.append(f"\t\tsortByColumn: {SORT_BY[(table, col)]}")
    lines += ["", "\t\tannotation SummarizationSetBy = Automatic"]
    if dtype == "DATE":
        lines += ["", "\t\tannotation UnderlyingDateTimeDataType = Date"]
    return lines + [""]


def tmdl_table(name: str, cols: list[tuple[str, str]], docs: dict) -> str:
    d = docs.get(name, {})
    lines = [f"/// {d['_table']}"] if d.get("_table") else []
    lines += [f"table {name}", f"\tlineageTag: {tag('table', name)}"]
    if name == "dim_calendario":
        lines.append("\tdataCategory: Time")
    lines.append("")
    for col, dtype in cols:
        lines += _column(name, col, dtype, d.get(col))
    if name == "dim_calendario":
        lines += ["\thierarchy 'Ano e mês'", f"\t\tlineageTag: {tag('hier', name)}", ""]
        for lvl in ("ano", "mes_ano"):
            lines += [f"\t\tlevel {lvl}", f"\t\t\tlineageTag: {tag('level', name, lvl)}", f"\t\t\tcolumn: {lvl}", ""]
    lines += _partition(name, ["let", f'    Fonte = Parquet.Document(File.Contents(pGoldPath & "{name}.parquet"))', "in", "    Fonte"])
    lines += ["\tannotation PBI_ResultType = Table", ""]
    return "\n".join(lines) + "\n"


def tmdl_measures() -> str:
    lines = ["table _Medidas", f"\tlineageTag: {tag('table', '_Medidas')}", ""]
    for m_name, dax, fmt, folder, desc in MEASURES:
        lines += [f"\t/// {desc}", f"\tmeasure '{m_name}' = {dax}"]
        if fmt:
            lines.append(f"\t\tformatString: {fmt}")
        lines += [f"\t\tdisplayFolder: {folder}", f"\t\tlineageTag: {tag('measure', m_name)}", ""]
    lines += _partition("_Medidas", ["let", "    Fonte = #table(type table [Coluna = text], {})", "in", "    Fonte"])
    return "\n".join(lines) + "\n"


def tmdl_comparativo() -> str:
    cols = [("grupo", "string"), ("ordem", "int64"), ("indicador", "string"), ("formato", "string"), ("melhor", "int64")]
    lines = ["/// Linhas da matriz de comparativos por página (grupo), com o formato e se maior ou menor é melhor.",
             "table d_Comparativo", f"\tlineageTag: {tag('table', 'd_Comparativo')}", ""]
    for c, t in cols:
        lines += [f"\tcolumn {c}", f"\t\tdataType: {t}"]
        if c in ("ordem", "formato", "melhor"):
            lines.append("\t\tisHidden")
        lines += [f"\t\tlineageTag: {tag('column', 'd_Comparativo', c)}", "\t\tsummarizeBy: none", f"\t\tsourceColumn: {c}"]
        if c == "indicador":
            lines.append("\t\tsortByColumn: ordem")
        lines += ["", "\t\tannotation SummarizationSetBy = Automatic", ""]
    rows = ", ".join(f'{{"{g}", {o}, "{i}", "{f}", {m}}}' for g, o, i, f, m in COMPARATIVOS)
    m = ["let",
         f"    Fonte = #table(type table [grupo = text, ordem = Int64.Type, indicador = text, formato = text, melhor = Int64.Type], {{{rows}}})",
         "in", "    Fonte"]
    lines += _partition("d_Comparativo", m)
    lines += ["\tannotation PBI_ResultType = Table", ""]
    return "\n".join(lines) + "\n"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_json(path: Path, obj) -> None:
    write(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def build_model(schemas: dict) -> list[str]:
    docs = read_docs()
    if SM.exists():
        shutil.rmtree(SM)
    defn = SM / "definition"
    tables = list(schemas) + ["d_Comparativo", "_Medidas"]
    write_json(SM / "definition.pbism", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
        "version": "4.2", "settings": {}})
    write_json(SM / ".platform", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "SemanticModel", "displayName": NAME},
        "config": {"version": "2.0", "logicalId": tag("logical", "sm")}})
    write(defn / "database.tmdl", "database\n\tcompatibilityLevel: 1600\n")
    model = [
        "model Model", "\tculture: pt-BR", "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
        "\tsourceQueryCulture: pt-BR", "\tdataAccessOptions", "\t\tlegacyRedirects", "\t\treturnErrorValuesAsNull", "",
        "\tannotation __PBI_TimeIntelligenceEnabled = 0", "",
        f"\tannotation PBI_QueryOrder = {json.dumps(['pGoldPath'] + tables)}", "",
    ]
    model += [f"ref table {t}" for t in tables]  # ref fica no nível 0, fora do bloco model
    write(defn / "model.tmdl", "\n".join(model) + "\n")
    write(defn / "expressions.tmdl", (
        "/// Pasta com os Parquet da Gold (scripts/export_gold.py). Para ler do BigQuery, troque as partições\n"
        "/// por GoogleBigQuery.Database (ver powerbi/README.md).\n"
        f'expression pGoldPath = "{DEFAULT_GOLD_PATH}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
        f"\tlineageTag: {tag('expr', 'pGoldPath')}\n\n"
        "\tannotation PBI_ResultType = Text\n"
    ))
    for t in schemas:
        write(defn / "tables" / f"{t}.tmdl", tmdl_table(t, schemas[t], docs))
    write(defn / "tables" / "d_Comparativo.tmdl", tmdl_comparativo())
    write(defn / "tables" / "_Medidas.tmdl", tmdl_measures())
    rels = []
    for f_t, f_c, d_t, d_c in RELATIONSHIPS:
        assert f_c in dict(schemas[f_t]), f"{f_t}.{f_c} não existe"
        rels += [f"relationship {tag('rel', f_t, f_c)}", f"\tfromColumn: {f_t}.{f_c}", f"\ttoColumn: {d_t}.{d_c}", ""]
    write(defn / "relationships.tmdl", "\n".join(rels))
    return tables


# ================================================================ relatório

def lit(v: str) -> dict:
    return {"expr": {"Literal": {"Value": v}}}


def color(hex_: str) -> dict:
    return {"solid": {"color": lit(f"'{hex_}'")}}


def measure_expr(name: str) -> dict:
    return {"expr": {"Measure": {"Expression": {"SourceRef": {"Entity": "_Medidas"}}, "Property": name}}}


def col(entity: str, prop: str, display: str | None = None) -> dict:
    p = {"field": {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}},
         "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}
    if display:
        p["displayName"] = display
    return p


def mea(prop: str, display: str | None = None) -> dict:
    p = {"field": {"Measure": {"Expression": {"SourceRef": {"Entity": "_Medidas"}}, "Property": prop}},
         "queryRef": f"_Medidas.{prop}", "nativeQueryRef": prop}
    if display:
        p["displayName"] = display
    return p


SHADOW = [{"properties": {"show": lit("true"), "preset": lit("'Custom'"), "transparency": lit("92D"), "shadowSpread": lit("1D"),
                          "shadowBlur": lit("10D"), "angle": lit("0L"), "shadowDistance": lit("0L")}}]
FONT_TITLE = lit("'''Segoe UI Semibold'', wf_segoe-ui_semibold, helvetica, arial, sans-serif'")


def card_container(title: str, subtitle_measure: str | None = None) -> dict:
    """Visual transparente sobre o cartão desenhado no fundo.

    A pergunta (title) já está no fundo; o título do visual mostra o achado, vindo de uma medida.
    """
    _ = title
    obj = {
        "background": [{"properties": {"show": lit("false")}}],
        "border": [{"properties": {"show": lit("false")}}],
        "dropShadow": [{"properties": {"show": lit("false")}}],
        "padding": [{"properties": {k: lit("4D") for k in ("top", "bottom", "left", "right")}}],
        "visualHeader": [{"properties": {"show": lit("true")}}],
        "title": [{"properties": {"show": lit("false")}}],
    }
    if subtitle_measure:
        obj["title"] = [{"properties": {"show": lit("true"), "titleWrap": lit("true"), "fontColor": color(L.INK_SOFT),
                                        "fontSize": lit("15D"), "text": measure_expr(subtitle_measure)}}]
    return obj


class Page:
    def __init__(self, key: str, display: str):
        self.key, self.display = key, display
        self.name = hexid("page", key)
        self.visuals: list[tuple[str, dict]] = []
        self.no_filter: list[tuple[str, str]] = []

    def add(self, vkey: str, vtype: str, x, y, w, h, query: dict | None = None, objects: dict | None = None,
            container: dict | None = None, filters: list | None = None) -> str:
        name = hexid("visual", self.key, vkey)
        z = 1000 + len(self.visuals) * 10
        v = {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.4.0/schema.json",
             "name": name, "position": {"x": x, "y": y, "z": z, "height": h, "width": w, "tabOrder": z},
             "visual": {"visualType": vtype}}
        if query:
            v["visual"]["query"] = {"queryState": query}
        if objects:
            v["visual"]["objects"] = objects
        if container:
            v["visual"]["visualContainerObjects"] = container
        if vtype not in ("shape", "textbox"):
            v["visual"]["drillFilterOtherVisuals"] = True
        if filters:
            v["filterConfig"] = {"filters": filters}
        self.visuals.append((name, v))
        return name


def in_filter(entity: str, prop: str, values: list[str], key: str) -> dict:
    return {
        "name": hexid("filter", key),
        "field": {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}},
        "type": "Categorical",
        "filter": {"Version": 2, "From": [{"Name": "t", "Entity": entity, "Type": 0}],
                   "Where": [{"Condition": {"In": {
                       "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": prop}}],
                       "Values": [[lit(v)["expr"]] for v in values]}}}]},
    }


def nav_button(p: Page, vkey: str, r: tuple[int, int, int, int], target_key: str) -> None:
    """Botão transparente sobre a aba ou o botão desenhado no fundo: navega para a página."""
    x, y, w, h = r
    p.add(vkey, "actionButton", x, y, w, h,
          objects={"icon": [{"properties": {"shapeType": lit("'blank'")}, "selector": {"id": "default"}},
                            {"properties": {"show": lit("false")}}],
                   "outline": [{"properties": {"show": lit("false")}}],
                   "fill": [{"properties": {"show": lit("false")}}]},
          container={"visualLink": [{"properties": {"show": lit("true"), "type": lit("'PageNavigation'"),
                                                    "navigationSection": lit(f"'{hexid('page', target_key)}'")}}],
                     "background": [{"properties": {"show": lit("false")}}],
                     "title": [{"properties": {"show": lit("false")}}],
                     "visualHeader": [{"properties": {"show": lit("false")}}]})


def header(p: Page, period_default: str = "2026.2") -> list[str]:
    """O cabeçalho é desenhado no fundo; aqui entram só os segmentadores e a navegação."""
    slicer_style = {"background": [{"properties": {"show": lit("false")}}],
                    "visualHeader": [{"properties": {"show": lit("false")}}],
                    "padding": [{"properties": {k: lit("10D") for k in ("top", "bottom", "left", "right")}}]}
    slicer_objects = {"data": [{"properties": {"mode": lit("'Dropdown'")}}],
                      "header": [{"properties": {"show": lit("true"), "textSize": lit("13D"), "fontColor": color(L.INK_SOFT)}}],
                      "items": [{"properties": {"textSize": lit("13D"), "fontColor": color(L.INK)}}]}
    (x1, y1, w1, h1), (x2, y2, w2, h2) = L.FILTER_RECTS
    s1 = p.add("hdr_periodo", "slicer", x1, y1, w1, h1,
               query={"Values": {"projections": [{**col("dim_calendario", "periodo_letivo", "Período letivo"), "active": True}]}},
               objects={**slicer_objects,
                        "general": [{"properties": {"filter": {"filter": in_filter("dim_calendario", "periodo_letivo", [f"'{period_default}'"], p.key + "s")["filter"]}}}]},
               container=slicer_style)
    s2 = p.add("hdr_area", "slicer", x2, y2, w2, h2,
               query={"Values": {"projections": [{**col("dim_area", "area", "Área"), "active": True}]}},
               objects=slicer_objects, container=slicer_style)
    for key, _label, x, w in L.NAV_TABS:
        if key != p.key:
            nav_button(p, f"nav_{key}", (x, L.NAV_Y, w, L.NAV_H), key)
    prev_key, next_key = L.PAGES[p.key]["footer"]
    if prev_key:
        nav_button(p, "nav_prev", L.FOOTER_PREV_RECT, prev_key)
    if next_key:
        nav_button(p, "nav_next", L.FOOTER_NEXT_RECT, next_key)
    return [s1, s2]


def _kpi_card(p: Page, vkey: str, rect_: tuple, measures: list[str], value_props: dict, labels: list | None,
              value_colors: list[tuple[str, str]] | None = None, accent: bool = True) -> str:
    x, y, w, h = rect_
    value = [{"properties": value_props, "selector": {"id": "default"}}]
    for m, color_m in value_colors or []:
        value.append({"properties": {"fontColor": {"solid": {"color": measure_expr(color_m)}}}, "selector": {"metadata": f"_Medidas.{m}"}})
    objects = {"value": value,
               "outline": [{"properties": {"show": lit("false")}, "selector": {"id": "default"}}],
               # sem fundo em cada cartão (sem seletor, como o Power BI grava): o painel escuro do fundo aparece
               "fillCustom": [{"properties": {"show": lit("false")}}],
               "divider": [{"properties": {"show": lit("false")}}],
               "accentBar": [{"properties": {"show": lit("true" if accent else "false"), "position": lit("'Left'"),
                                             "width": lit("4D"), "color": color(L.ACCENT)}, "selector": {"id": "default"}}],
               "padding": [{"properties": {"paddingUniform": lit("10D")}, "selector": {"id": "default"}}],
               "layout": [{"properties": {"style": lit("'Table'"), "customizeLines": lit("true"), "gridlineWidth": lit("1D"),
                                          "gridlineColor": color("#2B6070" if accent else L.KPI_PANEL), "gridlineStyle": lit("'solid'")},
                           "selector": {"id": "default"}}]}
    objects["label"] = labels if labels else [{"properties": {"show": lit("false")}, "selector": {"id": "default"}}]
    return p.add(vkey, "cardVisual", x, y, w, h, query={"Data": {"projections": [mea(m) for m in measures]}}, objects=objects,
                 container={"background": [{"properties": {"show": lit("false")}}],
                            "border": [{"properties": {"show": lit("false")}}],
                            "title": [{"properties": {"show": lit("false")}}],
                            "visualHeader": [{"properties": {"show": lit("false")}}]})


def kpi_row(p: Page, items: list[tuple[str, str, str, str]]) -> list[str]:
    """Duas linhas alinhadas no painel escuro: o valor do KPI e a comparação (verde melhora, vermelho piora)."""
    labels = [{"properties": {"fontSize": lit("15D"), "show": lit("true"), "color": color(L.ON_DARK_SOFT), "italic": lit("false")},
               "selector": {"id": "default"}}]
    labels += [{"properties": {"text": lit(f"'{lbl}'")}, "selector": {"metadata": f"_Medidas.{m}"}} for m, lbl, _, _ in items]
    v = _kpi_card(p, "kpis", L.KPI_VISUAL_RECT, [m for m, *_ in items],
                  {"fontSize": lit("32D"), "fontFamily": lit("'''Segoe UI Semibold'''"), "fontColor": color(L.ON_DARK)}, labels)
    d = _kpi_card(p, "kpis_delta", L.KPI_DELTA_RECT, [dm for _, _, dm, _ in items],
                  {"fontSize": lit("13D"), "fontFamily": lit("'''Segoe UI Semibold'''"), "fontColor": color(L.ON_DARK_SOFT)}, None,
                  value_colors=[(dm, cm) for _, _, dm, cm in items], accent=False)
    return [v, d]


def _dyn_value(vid: str, measure: str) -> dict:
    """Valor dinâmico de caixa de texto: a medida entra no meio do texto (como o resumo do case NC)."""
    return {"properties": {"expr": {"expr": {"Min": {"Expression": {"Column": {
        "Expression": {"Subquery": {"Query": {"Version": 2, "From": [{"Name": "m", "Entity": "_Medidas", "Type": 0}],
                                              "Select": [{"Measure": {"Expression": {"SourceRef": {"Source": "m"}}, "Property": measure},
                                                          "Name": f"_Medidas.{measure}"}]}}},
        "Property": f"_Medidas.{measure}"}}, "IncludeAllTypes": 1}}}},
        "selector": {"id": vid}}


def text_box(p: Page, vkey: str, rect_: tuple, paragraphs: list[list[tuple[str, object]]], size: str = "17pt") -> str:
    """Caixa de texto com valores dinâmicos em negrito. Run = (texto, negrito?) ou (medida, 'v')."""
    values, paras, n = [], [], 0
    for runs in paragraphs:
        text_runs = []
        for content, kind in runs:
            style = {"fontFamily": "Segoe UI", "fontSize": size, "color": L.INK}
            if kind == "v":
                n += 1
                vid = f"Valor {n}"
                values.append(_dyn_value(vid, content))
                style["fontFamily"] = "Segoe UI Bold"
                style["color"] = "#0E7C79"
                text_runs.append({"value": {"propertyIdentifier": {"objectName": "values", "propertyName": "expr"},
                                            "selector": {"id": vid}}, "textStyle": style})
            else:
                if kind:
                    style["fontFamily"] = "Segoe UI Semibold"
                text_runs.append({"value": content, "textStyle": style})
        paras.append({"textRuns": text_runs})
    objects = {"general": [{"properties": {"paragraphs": paras}}]}
    if values:
        objects["values"] = values
    return p.add(vkey, "textbox", *rect_, objects=objects,
                 container={"background": [{"properties": {"show": lit("false")}}],
                            "visualHeader": [{"properties": {"show": lit("false")}}]})


def resumo_e_acoes(p: Page) -> list[str]:
    r = text_box(p, "resumo", L.visual_rect(L.RESUMO_RECT[0]), RESUMO[p.key], "17pt")
    a = text_box(p, "acoes", L.visual_rect(L.ACOES_RECT[0]), [[(m, "v")] for m in ACOES[p.key]], "14pt")
    return [r, a]


def bar_objects(fill: str = ACCENT, value_fmt_axis: bool = False) -> dict:
    return {"labels": [{"properties": {"show": lit("true"), "fontSize": lit("14D"), "color": color(INK)}}],
            "categoryAxis": [{"properties": {"fontSize": lit("14D"), "showAxisTitle": lit("false"), "labelColor": color(INK)}}],
            "valueAxis": [{"properties": {"show": lit("true" if value_fmt_axis else "false"), "showAxisTitle": lit("false"),
                                          "gridlineShow": lit("false")}}],
            "dataPoint": [{"properties": {"fill": color(fill)}}],
            "legend": [{"properties": {"show": lit("false")}}]}


def comparativo(p: Page, grupo: str, x, y, w, h) -> None:
    font_rules = [
        {"properties": {"fontColor": {"solid": {"color": measure_expr(color_m)}}},
         "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": f"_Medidas.{delta_m}"}}
        for delta_m, color_m in (("COMP Δ Período Anterior", "COMP Cor Δ Período Anterior"),
                                 ("COMP Δ Ano Anterior", "COMP Cor Δ Ano Anterior"))]
    p.add("comparativo", "pivotTable", x, y, w, h,
          query={"Rows": {"projections": [{**col("d_Comparativo", "indicador", "Indicador"), "active": True}]},
                 "Values": {"projections": [mea("COMP Período", "Período"), mea("COMP Período Anterior", "Anterior"),
                                            mea("COMP Δ Período Anterior", "Δ"), mea("COMP Ano Anterior", "Ano ant."),
                                            mea("COMP Δ Ano Anterior", "Δ ano")]}},
          objects={"columnHeaders": [{"properties": {"fontColor": color("#FFFFFF"), "backColor": color(L.HEADER),
                                                     "fontSize": lit("14D"), "autoSizeColumnWidth": lit("true")}}],
                   "rowHeaders": [{"properties": {"fontSize": lit("14D"), "fontColor": color(INK)}}],
                   "values": [{"properties": {"fontSize": lit("14D"), "backColorPrimary": color("#FFFFFF"),
                                              "backColorSecondary": color("#F5F8F9")}}] + font_rules,
                   "grid": [{"properties": {"rowPadding": lit("8D")}}],
                   "subTotals": [{"properties": {"rowSubtotals": lit("false"), "columnSubtotals": lit("false")}}]},
          container=card_container("", "Subtítulo Comparativo"),
          filters=[in_filter("d_Comparativo", "grupo", [f"'{grupo}'"], p.key + "comp")])


def place(page_key: str, card_key: str) -> tuple[int, int, int, int]:
    return L.visual_rect(L.PAGES[page_key]["cards"][card_key][0])


def table_objects() -> dict:
    return {"columnHeaders": [{"properties": {"fontColor": color("#FFFFFF"), "backColor": color(L.HEADER), "fontSize": lit("14D")}}],
            "rowHeaders": [{"properties": {"fontSize": lit("14D")}}],
            "values": [{"properties": {"fontSize": lit("14D"), "backColorPrimary": color("#FFFFFF"),
                                       "backColorSecondary": color("#F5F8F9")}}],
            "grid": [{"properties": {"rowPadding": lit("8D")}}],
            "subTotals": [{"properties": {"rowSubtotals": lit("false")}}]}


LINE_OBJECTS = {"legend": [{"properties": {"show": lit("true"), "position": lit("'Top'"), "fontSize": lit("13D")}}],
                "categoryAxis": [{"properties": {"fontSize": lit("13D"), "showAxisTitle": lit("false")}}],
                "valueAxis": [{"properties": {"show": lit("true"), "showAxisTitle": lit("false"), "gridlineShow": lit("true"),
                                              "fontSize": lit("13D")}}]}


def pages_spec() -> list[Page]:
    # ---- 1. Visão geral: estamos batendo a meta e de onde vêm as matrículas?
    k = "visao_geral"
    p1 = Page(k, L.PAGES[k]["display"])
    s1, _ = header(p1)
    kpi_row(p1, KPIS[k])
    resumo_e_acoes(p1)
    trend = p1.add("tendencia", "clusteredColumnChart", *place(k, "tendencia"),
                   query={"Category": {"projections": [{**col("dim_calendario", "mes_ano", "Mês"), "active": True}]},
                          "Y": {"projections": [mea("Matrículas"), mea("Meta de Matrículas", "Meta"),
                                                mea("Matrículas Ano Anterior", "Ano anterior")]}},
                   objects={**LINE_OBJECTS, "labels": [{"properties": {"show": lit("false")}}],
                            "dataPoint": [{"properties": {"fill": color(ACCENT)}, "selector": {"metadata": "_Medidas.Matrículas"}},
                                          {"properties": {"fill": color(CONTEXT)}, "selector": {"metadata": "_Medidas.Meta de Matrículas"}},
                                          {"properties": {"fill": color(L.HEADER)}, "selector": {"metadata": "_Medidas.Matrículas Ano Anterior"}}]},
                   container=card_container("", "Subtítulo Matrículas"))
    p1.no_filter.append((s1, trend))
    comparativo(p1, "Visão geral", *place(k, "comparativo"))
    p1.add("canal", "clusteredBarChart", *place(k, "canal"),
           query={"Category": {"projections": [{**col("dim_canal", "canal", "Canal"), "active": True}]},
                  "Y": {"projections": [mea("Matrículas")]}},
           objects=bar_objects(), container=card_container("", "Subtítulo Canal"))
    p1.add("area", "clusteredBarChart", *place(k, "area"),
           query={"Category": {"projections": [{**col("dim_area", "area", "Área"), "active": True}]},
                  "Y": {"projections": [mea("% Atingimento da Meta", "% da meta")]}},
           objects=bar_objects(L.HEADER), container=card_container(""))
    p1.add("cursos", "tableEx", *place(k, "cursos"),
           query={"Values": {"projections": [col("dim_curso", "nome_curso", "Curso"), mea("Matrículas"),
                                             mea("Mensalidade Média", "Mensalidade"), mea("% Atraso na 1ª Parcela", "Atraso 1ª")]}},
           objects=table_objects(), container=card_container(""))

    # ---- 2. Permanência: por que os alunos saem? (a página do achado)
    k = "permanencia"
    p2 = Page(k, L.PAGES[k]["display"])
    s2, _ = header(p2, period_default="2026.1")
    kpi_row(p2, KPIS[k])
    resumo_e_acoes(p2)
    v_risco = p2.add("risco", "clusteredBarChart", *place(k, "risco"),
                     query={"Category": {"projections": [{**col("fct_matriculas", "sinal_risco", "Sinal de risco"), "active": True}]},
                            "Y": {"projections": [mea("Evasão em 6 Meses (safras completas)", "Evasão em 6 meses")]}},
                     objects=bar_objects(ACCENT), container=card_container("", "Subtítulo Evasão"))
    v_ret = p2.add("retencao", "lineChart", *place(k, "retencao"),
                   query={"Category": {"projections": [{**col("fct_permanencia_mensal", "mes_desde_ingresso", "Meses desde o ingresso"), "active": True}]},
                          "Series": {"projections": [col("fct_permanencia_mensal", "safra", "Safra")]},
                          "Y": {"projections": [mea("Retenção")]}},
                   objects=LINE_OBJECTS, container=card_container("", "Subtítulo Retenção"))
    v_pag = p2.add("pagamento", "clusteredBarChart", *place(k, "pagamento"),
                   query={"Category": {"projections": [{**col("fct_matriculas", "forma_pagamento", "Forma de pagamento"), "active": True}]},
                          "Y": {"projections": [mea("% Atraso na 1ª Parcela", "Atraso na 1ª parcela")]}},
                   objects=bar_objects(L.HEADER), container=card_container("", "Subtítulo Pagamento"))
    v_saf = p2.add("safras", "pivotTable", *place(k, "safras"),
                   query={"Rows": {"projections": [{**col("fct_matriculas", "safra", "Safra"), "active": True}]},
                          "Values": {"projections": [mea("Matrículas"), mea("% Atraso na 1ª Parcela", "Atraso 1ª parcela"),
                                                     mea("% Baixo Engajamento no AVA", "Pouco acesso AVA"),
                                                     mea("Evasão em 6 Meses", "Evasão 6 meses"), mea("Taxa de Evasão", "Evasão total")]}},
                   objects=table_objects(), container=card_container(""))
    # a história desta página usa todas as safras: o filtro de período não se aplica aos gráficos dela
    p2.no_filter += [(s2, v) for v in (v_risco, v_ret, v_pag, v_saf)]

    # ---- 3. Captação e mídia: quanto custa captar e qual canal converte?
    k = "captacao_midia"
    p3 = Page(k, L.PAGES[k]["display"])
    s3, _ = header(p3)
    kpi_row(p3, KPIS[k])
    resumo_e_acoes(p3)
    t3 = p3.add("leads_mes", "lineChart", *place(k, "leads_mes"),
                query={"Category": {"projections": [{**col("dim_calendario", "mes_ano", "Mês"), "active": True}]},
                       "Y": {"projections": [mea("Leads"), mea("Leads Qualificados", "Qualificados")]}},
                objects={**LINE_OBJECTS,
                         "dataPoint": [{"properties": {"fill": color(ACCENT)}, "selector": {"metadata": "_Medidas.Leads"}},
                                       {"properties": {"fill": color(L.HEADER)}, "selector": {"metadata": "_Medidas.Leads Qualificados"}}]},
                container=card_container("", "Subtítulo Captação"))
    t3b = p3.add("invest_mes", "clusteredColumnChart", *place(k, "invest_mes"),
                 query={"Category": {"projections": [{**col("dim_calendario", "mes_ano", "Mês"), "active": True}]},
                        "Y": {"projections": [mea("Investimento em Mídia", "Investimento")]}},
                 objects={**bar_objects(L.HEADER), "labels": [{"properties": {"show": lit("false")}}],
                          "valueAxis": [{"properties": {"show": lit("true"), "showAxisTitle": lit("false"), "gridlineShow": lit("true")}}]},
                 container=card_container(""))
    p3.no_filter += [(s3, t3), (s3, t3b)]
    comparativo(p3, "Captação", *place(k, "comparativo"))
    p3.add("conv_canal", "clusteredBarChart", *place(k, "conv_canal"),
           query={"Category": {"projections": [{**col("dim_canal", "canal", "Canal"), "active": True}]},
                  "Y": {"projections": [mea("Conversão Lead em Matrícula", "Lead → matrícula")]}},
           objects=bar_objects(), container=card_container("", "Subtítulo Canal"))
    p3.add("sessoes_canal", "clusteredBarChart", *place(k, "sessoes_canal"),
           query={"Category": {"projections": [{**col("dim_canal", "canal", "Canal"), "active": True}]},
                  "Y": {"projections": [mea("Conversão do Site em Lead", "Sessão → lead")]}},
           objects=bar_objects(CONTEXT), container=card_container(""))
    return [p1, p2, p3]


def build_report() -> None:
    if RP.exists():
        shutil.rmtree(RP)
    write_json(RP / "definition.pbir", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
        "version": "4.0", "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}})
    write_json(RP / ".platform", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "Report", "displayName": NAME},
        "config": {"version": "2.0", "logicalId": tag("logical", "report")}})
    d = RP / "definition"
    write_json(d / "version.json", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/versionMetadata/1.0.0/schema.json",
        "version": "2.0.0"})
    corte = in_filter("dim_calendario", "fl_ate_data_corte", ["true"], "corte")
    corte["isHiddenInViewMode"] = True
    write_json(d / "report.json", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/report/3.0.0/schema.json",
        "themeCollection": {
            "baseTheme": {"name": "CY24SU10", "reportVersionAtImport": {"visual": "1.8.95", "report": "2.0.95", "page": "1.3.95"},
                          "type": "SharedResources"},
            "customTheme": {"name": "edu-theme.json", "reportVersionAtImport": {"visual": "1.8.95", "report": "2.0.95", "page": "1.3.95"},
                            "type": "RegisteredResources"}},
        "filterConfig": {"filters": [corte]},
        "resourcePackages": [
            {"name": "SharedResources", "type": "SharedResources",
             "items": [{"name": "CY24SU10", "path": "BaseThemes/CY24SU10.json", "type": "BaseTheme"}]},
            {"name": "RegisteredResources", "type": "RegisteredResources",
             "items": [{"name": "edu-theme.json", "path": "edu-theme.json", "type": "CustomTheme"}]
                      + [{"name": f"bg_{k}.png", "path": f"bg_{k}.png", "type": "Image"} for k in L.PAGE_ORDER]}],
        "settings": {"useStylableVisualContainerHeader": True, "exportDataMode": "AllowSummarized",
                     "defaultFilterActionIsDataFilter": True, "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True, "useDefaultAggregateDisplayName": True}})
    base = RP / "StaticResources" / "SharedResources" / "BaseThemes"
    base.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "powerbi" / "theme" / "CY24SU10.json", base / "CY24SU10.json")
    reg = RP / "StaticResources" / "RegisteredResources"
    reg.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "powerbi" / "theme" / "edu-theme.json", reg / "edu-theme.json")
    for k in L.PAGE_ORDER:  # fundos desenhados por scripts/make_backgrounds.py
        shutil.copy(ROOT / "powerbi" / "theme" / "backgrounds" / f"{k}.png", reg / f"bg_{k}.png")
    pages = pages_spec()
    write_json(d / "pages" / "pages.json", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json",
        "pageOrder": [p.name for p in pages], "activePageName": pages[0].name})
    for p in pages:
        pdir = d / "pages" / p.name
        page = {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.0.0/schema.json",
                "name": p.name, "displayName": p.display, "displayOption": "FitToWidth",
                "height": L.PAGE_HEIGHT, "width": L.WIDTH,
                "objects": {"background": [{"properties": {
                    "color": color(L.BG),
                    "image": {"image": {
                        "name": lit(f"'bg_{p.key}.png'"),
                        "url": {"expr": {"ResourcePackageItem": {"PackageName": "RegisteredResources", "PackageType": 1,
                                                                 "ItemName": f"bg_{p.key}.png"}}},
                        "scaling": lit("'Fit'")}},
                    "transparency": lit("0D")}}],
                    "outspace": [{"properties": {"color": color(L.BG)}}]}}
        if p.no_filter:
            page["visualInteractions"] = [{"source": s, "target": t, "type": "NoFilter"} for s, t in p.no_filter]
        write_json(pdir / "page.json", page)
        for vname, v in p.visuals:
            write_json(pdir / "visuals" / vname / "visual.json", v)


def main() -> None:
    # Depois da primeira geração, o PBIP passou a ser ajustado à mão no Power BI Desktop.
    # Regerar apagaria esses ajustes: só com --force, e de preferência sobre uma cópia.
    if (RP.exists() or SM.exists()) and "--force" not in sys.argv:
        raise SystemExit(
            "O PBIP já existe e pode ter ajustes feitos no Power BI Desktop; regerar apagaria esses ajustes.\n"
            "Mude o PBIP no Desktop (ou com um script de patch). Para recriar do zero: build_pbip.py --force"
        )
    schemas = read_schemas()
    if not schemas:
        raise SystemExit("powerbi/data vazio: rode scripts/export_gold.py antes.")
    tables = build_model(schemas)
    build_report()
    write_json(PBI / f"{NAME}.pbip", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}], "settings": {"enableAutoRecovery": True}})
    n_vis = sum(len(p.visuals) for p in pages_spec())
    print(f"PBIP gerado: {len(tables)} tabelas, {len(MEASURES)} medidas, {len(RELATIONSHIPS)} relacionamentos, "
          f"3 páginas, {n_vis} visuais.")


if __name__ == "__main__":
    main()
