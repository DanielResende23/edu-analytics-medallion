"""Patch pontual do relatório salvo: completa as regras de rótulo e de cor dos KPIs de cada página.

Não regera nada: lê o visual.json atual de cada cartão de KPI e só acrescenta os seletores que faltam
para as medidas daquela página (rótulo curto na linha de valor, cor da comparação na linha de baixo).
Seletores que já existem, inclusive ajustes feitos no Power BI Desktop, ficam como estão.

Uso (Desktop fechado, ou depois clicar em "Aplicar alterações externas"):
    uv run python scripts/patch_kpi_selectors.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from build_pbip import KPIS, L, hexid  # noqa: E402  (importar não regera o PBIP)

PAGES = ROOT / "powerbi" / "EduAnalytics.Report" / "definition" / "pages"


def lit(v: str) -> dict:
    return {"expr": {"Literal": {"Value": v}}}


def measure_color(m: str) -> dict:
    return {"solid": {"color": {"expr": {"Measure": {"Expression": {"SourceRef": {"Entity": "_Medidas"}}, "Property": m}}}}}


def has_selector(entries: list, metadata: str, prop: str) -> bool:
    return any(e.get("selector", {}).get("metadata") == metadata and prop in e.get("properties", {}) for e in entries)


def patch_page(page_key: str) -> int:
    page_dir = PAGES / hexid("page", page_key)
    changes = 0
    items = KPIS[page_key]
    for vkey, kind in (("kpis", "value"), ("kpis_delta", "delta")):
        path = page_dir / "visuals" / hexid("visual", page_key, vkey) / "visual.json"
        if not path.exists():
            print(f"  {page_key}/{vkey}: visual não encontrado, nada feito")
            continue
        v = json.loads(path.read_text(encoding="utf-8"))
        objects = v["visual"].setdefault("objects", {})
        if kind == "value":
            labels = objects.setdefault("label", [])
            for m, lbl, _dm, _cm in items:
                md = f"_Medidas.{m}"
                if not has_selector(labels, md, "text"):
                    labels.append({"properties": {"text": lit(f"'{lbl}'")}, "selector": {"metadata": md}})
                    changes += 1
            if page_key == "captacao_midia":  # investimento em milhares para caber na coluna
                values = objects.setdefault("value", [])
                md = "_Medidas.Investimento em Mídia"
                if not has_selector(values, md, "labelDisplayUnits"):
                    values.append({"properties": {"labelDisplayUnits": lit("'1000'")}, "selector": {"metadata": md}})
                    changes += 1
        else:
            values = objects.setdefault("value", [])
            for _m, _lbl, dm, cm in items:
                md = f"_Medidas.{dm}"
                if not has_selector(values, md, "fontColor"):
                    values.append({"properties": {"fontColor": measure_color(cm)}, "selector": {"metadata": md}})
                    changes += 1
        path.write_text(json.dumps(v, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return changes


def main() -> None:
    for page_key in L.PAGE_ORDER:
        print(f"  {page_key}: {patch_page(page_key)} regra(s) acrescentada(s)")


if __name__ == "__main__":
    main()
