"""Gera o projeto Power BI (PBIP: modelo em TMDL + relatório em PBIR) a partir da Gold.

- Colunas e tipos vêm do schema real dos Parquet exportados (powerbi/data), então o TMDL
  nunca referencia coluna que não existe.
- Descrições de tabelas e colunas vêm do _gold.yml do dbt (uma fonte só de documentação).
- lineageTags são determinísticos (uuid5): rodar de novo não gera diff no Git.
- Medidas DAX, relacionamentos e páginas ficam declarados aqui, revisáveis em pull request.

Uso: uv run python scripts/build_pbip.py
"""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

import duckdb
import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "powerbi" / "data"
PBI = ROOT / "powerbi"
NAME = "EduAnalytics"
SM = PBI / f"{NAME}.SemanticModel"
RP = PBI / f"{NAME}.Report"
DEFAULT_GOLD_PATH = r"C:\edu-analytics-medallion\powerbi\data\\"
NS = uuid.UUID("6f1c2a52-1d0e-4c6e-9a51-0d6b1d2f8e10")


def tag(*parts: str) -> str:
    return str(uuid.uuid5(NS, "/".join(parts)))


def hexid(*parts: str) -> str:
    return uuid.uuid5(NS, "/".join(parts)).hex[:20]


# ---------------------------------------------------------------- modelo semântico

TYPE_MAP = {
    "VARCHAR": "string", "BIGINT": "int64", "INTEGER": "int64", "DOUBLE": "double",
    "DATE": "dateTime", "TIMESTAMP": "dateTime", "TIMESTAMP WITH TIME ZONE": "dateTime", "BOOLEAN": "boolean",
}
HIDDEN_KEYS = {"curso_id", "canal", "matricula_id", "candidato_id", "lead_id", "oportunidade_id", "titulo_id",
               "usuario_hash", "data_matricula", "data_entrada", "data_vencimento", "mes"}

RELATIONSHIPS = [
    # (tabela fato, coluna, dimensão, coluna)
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
]

INT, PCT, BRL, DEC = "#,0", "0.0%;-0.0%;0.0%", r"R$\ #,0;-R$\ #,0;R$\ #,0", "#,0.0"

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
    ("Matrículas Mês Anterior", "CALCULATE ( [Matrículas], DATEADD ( dim_calendario[data], -1, MONTH ) )", INT, "2. Matrículas", "Matrículas no mês anterior ao período filtrado."),
    ("Matrículas Ano Anterior", "CALCULATE ( [Matrículas], SAMEPERIODLASTYEAR ( dim_calendario[data] ) )", INT, "2. Matrículas", "Matrículas no mesmo período do ano anterior."),
    ("Var % Matrículas vs Ano Anterior", "DIVIDE ( [Matrículas] - [Matrículas Ano Anterior], [Matrículas Ano Anterior] )", PCT, "2. Matrículas", "Variação das matrículas contra o mesmo período do ano anterior."),
    ("Meta de Matrículas", "SUM ( fct_metas[meta_matriculas] )", INT, "2. Matrículas", "Meta mensal de matrículas da planilha do comercial."),
    ("% Atingimento da Meta", "DIVIDE ( [Matrículas], [Meta de Matrículas] )", PCT, "2. Matrículas", "Matrículas sobre a meta."),
    ("Mensalidade Média", "CALCULATE ( AVERAGE ( fct_matriculas[valor_mensalidade] ), fct_matriculas[fl_venda_liquida] = TRUE () )", BRL, "2. Matrículas", "Mensalidade média contratada, já com desconto de cupom."),
    # Permanência
    ("Alunos Evadidos", "CALCULATE ( [Matrículas], fct_matriculas[fl_evasao] = TRUE () )", INT, "3. Permanência", "Matrículas canceladas ou trancadas sem retorno até a data de corte."),
    ("Taxa de Evasão", "DIVIDE ( [Alunos Evadidos], [Matrículas] )", PCT, "3. Permanência", "Evadidos sobre matrículas da mesma safra ou período de ingresso."),
    ("Evasão em 6 Meses", "DIVIDE ( CALCULATE ( [Matrículas], fct_matriculas[fl_evasao] = TRUE (), fct_matriculas[meses_ate_evasao] <= 6 ), [Matrículas] )", PCT, "3. Permanência", "Evadidos nos 6 primeiros meses sobre matrículas. Compare só safras com 6 meses de observação."),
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
]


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


def tmdl_table(name: str, cols: list[tuple[str, str]], docs: dict) -> str:
    d = docs.get(name, {})
    lines = []
    if d.get("_table"):
        lines.append(f"/// {d['_table']}")
    lines.append(f"table {name}")
    lines.append(f"\tlineageTag: {tag('table', name)}")
    if name == "dim_calendario":
        lines.append("\tdataCategory: Time")
    lines.append("")
    if name == "_Medidas":
        for m_name, dax, fmt, folder, desc in MEASURES:
            lines.append(f"\t/// {desc}")
            lines.append(f"\tmeasure '{m_name}' = {dax}")
            lines.append(f"\t\tformatString: {fmt}")
            lines.append(f"\t\tdisplayFolder: {folder}")
            lines.append(f"\t\tlineageTag: {tag('measure', m_name)}")
            lines.append("")
        lines.append("\tpartition _Medidas = m")
        lines.append("\t\tmode: import")
        lines.append("\t\tsource =")
        lines.append("\t\t\t\tlet")
        lines.append('\t\t\t\t    Fonte = #table(type table [Coluna = text], {})')
        lines.append("\t\t\t\tin")
        lines.append("\t\t\t\t    Fonte")
        lines.append("")
        return "\n".join(lines) + "\n"

    for col, dtype in cols:
        tm_type = TYPE_MAP.get(dtype, "string")
        if col in d:
            lines.append(f"\t/// {d[col]}")
        lines.append(f"\tcolumn {col}")
        lines.append(f"\t\tdataType: {tm_type}")
        if dtype == "DATE":
            lines.append("\t\tformatString: dd/MM/yyyy")
        elif tm_type == "double":
            lines.append("\t\tformatString: #,0.00")
        elif tm_type == "int64":
            lines.append("\t\tformatString: 0")
        if name == "dim_calendario" and col == "data":
            lines.append("\t\tisKey")
        if col in HIDDEN_KEYS and name.startswith("fct_"):
            lines.append("\t\tisHidden")
        lines.append(f"\t\tlineageTag: {tag('column', name, col)}")
        lines.append("\t\tsummarizeBy: none")
        lines.append(f"\t\tsourceColumn: {col}")
        lines.append("")
        lines.append("\t\tannotation SummarizationSetBy = Automatic")
        if dtype == "DATE":
            lines.append("")
            lines.append("\t\tannotation UnderlyingDateTimeDataType = Date")
        lines.append("")
    if name == "dim_calendario":
        lines.append("\thierarchy 'Ano e mês'")
        lines.append(f"\t\tlineageTag: {tag('hier', name)}")
        lines.append("")
        for lvl in ("ano", "mes_ano"):
            lines.append(f"\t\tlevel {lvl}")
            lines.append(f"\t\t\tlineageTag: {tag('level', name, lvl)}")
            lines.append(f"\t\t\tcolumn: {lvl}")
            lines.append("")
    lines.append(f"\tpartition {name} = m")
    lines.append("\t\tmode: import")
    lines.append("\t\tsource =")
    lines.append("\t\t\t\tlet")
    lines.append(f'\t\t\t\t    Fonte = Parquet.Document(File.Contents(pGoldPath & "{name}.parquet"))')
    lines.append("\t\t\t\tin")
    lines.append("\t\t\t\t    Fonte")
    lines.append("")
    lines.append("\tannotation PBI_ResultType = Table")
    lines.append("")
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
    tables = list(schemas) + ["_Medidas"]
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
    write(defn / "tables" / "_Medidas.tmdl", tmdl_table("_Medidas", [], docs))
    rels = []
    for f_t, f_c, d_t, d_c in RELATIONSHIPS:
        assert f_c in dict(schemas[f_t]), f"{f_t}.{f_c} não existe"
        rels += [f"relationship {tag('rel', f_t, f_c)}", f"\tfromColumn: {f_t}.{f_c}", f"\ttoColumn: {d_t}.{d_c}", ""]
    write(defn / "relationships.tmdl", "\n".join(rels))
    return tables


# ---------------------------------------------------------------- relatório

def col(entity: str, prop: str) -> dict:
    return {"field": {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}},
            "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}


def mea(prop: str, display: str | None = None) -> dict:
    p = {"field": {"Measure": {"Expression": {"SourceRef": {"Entity": "_Medidas"}}, "Property": prop}},
         "queryRef": f"_Medidas.{prop}", "nativeQueryRef": prop}
    if display:
        p["displayName"] = display
    return p


def lit(v: str) -> dict:
    return {"expr": {"Literal": {"Value": v}}}


def visual(page: str, key: str, vtype: str, x, y, w, h, query: dict, title: str | None, objects: dict | None = None) -> tuple[str, dict]:
    name = hexid("visual", page, key)
    v = {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.4.0/schema.json",
        "name": name,
        "position": {"x": x, "y": y, "z": int(y * 10 + x), "height": h, "width": w, "tabOrder": int(y * 10 + x)},
        "visual": {"visualType": vtype, "query": {"queryState": query}, "drillFilterOtherVisuals": True},
    }
    if objects:
        v["visual"]["objects"] = objects
    if title:
        v["visual"]["visualContainerObjects"] = {
            "title": [{"properties": {"show": lit("true"), "text": lit(f"'{title}'"), "fontSize": lit("12D")}}]}
    return name, v


def slicer(page: str, key: str, x, y, w, h, entity: str, prop: str, title: str) -> tuple[str, dict]:
    return visual(page, key, "slicer", x, y, w, h, {"Values": {"projections": [{**col(entity, prop), "active": True}]}}, title,
                  {"data": [{"properties": {"mode": lit("'Dropdown'")}}]})


def card(page: str, key: str, x, y, w, h, measures: list[str]) -> tuple[str, dict]:
    return visual(page, key, "cardVisual", x, y, w, h, {"Data": {"projections": [mea(m) for m in measures]}}, None)


def pages_spec() -> list[dict]:
    p1, p2, p3 = "visao_geral", "permanencia", "captacao_midia"
    labels_on = {"labels": [{"properties": {"show": lit("true")}}]}
    return [
        {"name": hexid("page", p1), "display": "Visão geral", "visuals": [
            slicer(p1, "s_periodo", 24, 16, 240, 56, "dim_calendario", "periodo_letivo", "Período letivo"),
            slicer(p1, "s_area", 280, 16, 240, 56, "dim_curso", "area", "Área"),
            card(p1, "kpis", 24, 88, 1232, 120, ["Matrículas", "% Atingimento da Meta", "Var % Matrículas vs Ano Anterior",
                                                 "Taxa de Evasão", "% Inadimplência", "CAC Google Ads"]),
            visual(p1, "linha_meta", "lineChart", 24, 224, 800, 472, {
                "Category": {"projections": [{**col("dim_calendario", "inicio_mes"), "active": True}]},
                "Y": {"projections": [mea("Matrículas"), mea("Meta de Matrículas")]}},
                "Matrículas e meta por mês"),
            visual(p1, "barra_canal", "clusteredBarChart", 840, 224, 416, 472, {
                "Category": {"projections": [{**col("dim_canal", "canal"), "active": True}]},
                "Y": {"projections": [mea("Matrículas")]}},
                "Matrículas por canal de origem", labels_on),
        ]},
        {"name": hexid("page", p2), "display": "Permanência e evasão", "visuals": [
            slicer(p2, "s_area", 24, 16, 240, 56, "dim_curso", "area", "Área"),
            card(p2, "kpis", 24, 88, 1232, 120, ["Taxa de Evasão", "Evasão em 6 Meses", "% Atraso na 1ª Parcela",
                                                 "% Baixo Engajamento no AVA", "Inadimplência"]),
            visual(p2, "curva_retencao", "lineChart", 24, 224, 640, 472, {
                "Category": {"projections": [{**col("fct_permanencia_mensal", "mes_desde_ingresso"), "active": True}]},
                "Series": {"projections": [col("fct_permanencia_mensal", "safra")]},
                "Y": {"projections": [mea("Retenção")]}},
                "Retenção por mês desde o ingresso, por safra"),
            visual(p2, "evasao_pagamento", "clusteredBarChart", 680, 224, 576, 224, {
                "Category": {"projections": [{**col("fct_matriculas", "forma_pagamento"), "active": True}]},
                "Y": {"projections": [mea("% Atraso na 1ª Parcela")]}},
                "Atraso na 1ª parcela por forma de pagamento", labels_on),
            visual(p2, "matriz_safra", "pivotTable", 680, 464, 576, 232, {
                "Rows": {"projections": [{**col("fct_matriculas", "safra"), "active": True}]},
                "Values": {"projections": [mea("Matrículas"), mea("% Atraso na 1ª Parcela"), mea("Evasão em 6 Meses")]}},
                "Safras: atraso na 1ª parcela e evasão em 6 meses"),
        ]},
        {"name": hexid("page", p3), "display": "Captação e mídia", "visuals": [
            slicer(p3, "s_periodo", 24, 16, 240, 56, "dim_calendario", "periodo_letivo", "Período letivo"),
            card(p3, "funil", 24, 88, 1232, 120, ["Leads", "Leads Qualificados", "Oportunidades", "Matrículas do Funil",
                                                  "Conversão Lead em Matrícula", "Sessões", "Conversão do Site em Lead"]),
            visual(p3, "midia_mes", "lineClusteredColumnComboChart", 24, 224, 800, 472, {
                "Category": {"projections": [{**col("dim_calendario", "inicio_mes"), "active": True}]},
                "Y": {"projections": [mea("Investimento em Mídia")]},
                "Y2": {"projections": [mea("CAC Google Ads")]}},
                "Investimento e CAC do Google Ads por mês"),
            visual(p3, "conv_canal", "clusteredBarChart", 840, 224, 416, 472, {
                "Category": {"projections": [{**col("dim_canal", "canal"), "active": True}]},
                "Y": {"projections": [mea("Conversão Lead em Matrícula")]}},
                "Conversão de lead em matrícula por canal", labels_on),
        ]},
    ]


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
    write_json(d / "report.json", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/report/3.0.0/schema.json",
        "themeCollection": {"baseTheme": {"name": "CY24SU10",
                                          "reportVersionAtImport": {"visual": "1.8.95", "report": "2.0.95", "page": "1.3.95"},
                                          "type": "SharedResources"}},
        "resourcePackages": [{"name": "SharedResources", "type": "SharedResources",
                              "items": [{"name": "CY24SU10", "path": "BaseThemes/CY24SU10.json", "type": "BaseTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "exportDataMode": "AllowSummarized",
                     "defaultFilterActionIsDataFilter": True, "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True, "useDefaultAggregateDisplayName": True}})
    theme_src = ROOT / "powerbi" / "theme" / "CY24SU10.json"
    shutil.copy(theme_src, (RP / "StaticResources" / "SharedResources" / "BaseThemes").mkdir(parents=True, exist_ok=True)
                or RP / "StaticResources" / "SharedResources" / "BaseThemes" / "CY24SU10.json")
    pages = pages_spec()
    write_json(d / "pages" / "pages.json", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json",
        "pageOrder": [p["name"] for p in pages], "activePageName": pages[0]["name"]})
    for p in pages:
        pdir = d / "pages" / p["name"]
        write_json(pdir / "page.json", {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.0.0/schema.json",
            "name": p["name"], "displayName": p["display"], "displayOption": "FitToPage", "height": 720, "width": 1280})
        for vname, v in p["visuals"]:
            write_json(pdir / "visuals" / vname / "visual.json", v)


def main() -> None:
    schemas = read_schemas()
    if not schemas:
        raise SystemExit("powerbi/data vazio: rode scripts/export_gold.py antes.")
    tables = build_model(schemas)
    build_report()
    write_json(PBI / f"{NAME}.pbip", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}], "settings": {"enableAutoRecovery": True}})
    n_vis = sum(len(p["visuals"]) for p in pages_spec())
    print(f"PBIP gerado: {len(tables)} tabelas, {len(MEASURES)} medidas, {len(RELATIONSHIPS)} relacionamentos, "
          f"3 páginas, {n_vis} visuais.")


if __name__ == "__main__":
    main()
