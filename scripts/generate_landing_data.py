"""Gera os arquivos brutos (landing zone) de uma escola de pós-graduação online fictícia.

Tudo é sintético e reproduzível (seed fixa). Os arquivos imitam o jeito que cada
sistema exporta, com os problemas que aparecem em projetos reais de educação:

- CRM (leads e oportunidades): UTM sem padrão, lead que reentra, e-mail repetido.
- ERP acadêmico: data dd/mm/aaaa, valor com vírgula decimal, status por código,
  matrícula sem oportunidade no CRM (checkout direto no site) e, a partir de
  set/2026, candidato com mais de um cupom (o join ingênuo duplica a venda).
- Financeiro: mensalidades com atraso; desde jan/2026 existe a opção
  "boleto com 1ª parcela em 30 dias", que aumenta o atraso da primeira parcela.
- AVA (ambiente virtual): atividade semanal nas primeiras 12 semanas.
- GA4: export no formato do BigQuery (event_params aninhado) e uma janela em que
  a sincronização gravou cópias das linhas com event_date nulo.
- Google Ads: custo em micros; a plataforma reporta mais conversões que o CRM.
- Metas: planilha do comercial com vírgula decimal.

Uso: uv run python scripts/generate_landing_data.py
"""

from __future__ import annotations

import csv
import math
import random
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb

SEED = 42
START = date(2025, 1, 1)
END = date(2026, 10, 31)
GA4_START = date(2025, 11, 19)
GA4_DUP_START, GA4_DUP_END = date(2025, 12, 1), date(2026, 5, 31)
NEW_BOLETO_START = date(2026, 1, 1)
MULTI_COUPON_START = date(2026, 9, 1)

ROOT = Path(__file__).resolve().parents[1]
LANDING = ROOT / "data" / "landing"

rng = random.Random(SEED)

COURSES = [
    # id, nome, area, nivel, duracao_meses, mensalidade
    ("C01", "Direito Digital e Proteção de Dados", "Direito", "Pós-graduação", 12, 389.0),
    ("C02", "Direito Tributário", "Direito", "Pós-graduação", 18, 429.0),
    ("C03", "Direito do Trabalho", "Direito", "Pós-graduação", 12, 359.0),
    ("C04", "Gestão de Projetos", "Gestão", "Pós-graduação", 12, 329.0),
    ("C05", "MBA em Gestão de Pessoas", "Gestão", "Pós-graduação", 18, 399.0),
    ("C06", "MBA em Finanças", "Gestão", "Pós-graduação", 18, 449.0),
    ("C07", "Ciência de Dados", "Tecnologia", "Pós-graduação", 18, 469.0),
    ("C08", "Engenharia de Software", "Tecnologia", "Pós-graduação", 12, 419.0),
    ("C09", "Psicopedagogia", "Educação", "Pós-graduação", 12, 299.0),
    ("C10", "Docência no Ensino Superior", "Educação", "Pós-graduação", 6, 249.0),
    ("C11", "Oratória e Escrita Jurídica", "Direito", "Extensão", 3, 189.0),
    ("C12", "Excel para Negócios", "Gestão", "Extensão", 3, 149.0),
]
COURSE_WEIGHTS = [10, 7, 8, 9, 7, 6, 9, 6, 7, 5, 4, 5]

# canal "verdadeiro" -> grafias que chegam na UTM
CHANNELS = {
    "Google Ads": (0.38, ["google", "Google", "google-ads", "adwords", "gads"]),
    "Meta Ads": (0.30, ["facebook", "Facebook", "fb", "instagram", "ig", "m.facebook.com"]),
    "Orgânico": (0.17, ["organic", "seo", "google-organic", ""]),
    "E-mail": (0.08, ["email", "e-mail", "newsletter", "sfmc"]),
    "Indicação": (0.07, ["indicacao", "referral", "member-get-member"]),
}
CONSULTANTS = [f"CONS{n:02d}" for n in range(1, 16)]
PAYMENT_METHODS = ["Cartão de crédito", "Pix", "Boleto"]
NEW_BOLETO = "Boleto - 1ª parcela em 30 dias"
COUPONS = ["BEMVINDO10", "ALUMNI15", "BLACK20", "PARCEIRO25", "INDICA10"]


def seasonal(d: date) -> float:
    """Captação concentrada nas entradas de semestre (jan-mar e jul-ago)."""
    month_factor = {1: 1.35, 2: 1.45, 3: 1.25, 4: 0.9, 5: 0.85, 6: 0.85,
                    7: 1.25, 8: 1.3, 9: 0.95, 10: 0.9, 11: 0.8, 12: 0.6}[d.month]
    weekday_factor = [1.1, 1.08, 1.05, 1.0, 0.92, 0.7, 0.65][d.weekday()]
    growth = 1.0 + 0.10 * ((d - START).days / 365)
    return month_factor * weekday_factor * growth


def days(a: date, b: date):
    for n in range((b - a).days + 1):
        yield a + timedelta(n)


def br_money(v: float) -> str:
    s = f"{v:,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def write_csv(path: Path, header: list[str], rows: list[list], delimiter: str = ",") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=delimiter)
        w.writerow(header)
        w.writerows(rows)
    print(f"  {path.relative_to(ROOT)}: {len(rows):,} linhas")


def pick_channel() -> tuple[str, str]:
    r, acc = rng.random(), 0.0
    for name, (share, spellings) in CHANNELS.items():
        acc += share
        if r <= acc:
            return name, rng.choice(spellings)
    return "Orgânico", ""


def gen_crm_and_erp():
    leads, opps, candidates, enrollments, coupons_rows = [], [], [], [], []
    installments, lms_rows = [], []
    lead_n = opp_n = cand_n = enr_n = tit_n = 0
    emails_seen: list[str] = []
    course_ids = [c[0] for c in COURSES]
    course_by_id = {c[0]: c for c in COURSES}

    for d in days(START, END):
        n_leads = int(rng.gauss(120 * seasonal(d), 12))
        for _ in range(max(n_leads, 0)):
            lead_n += 1
            channel, utm = pick_channel()
            course = rng.choices(course_ids, COURSE_WEIGHTS)[0]
            created = datetime(d.year, d.month, d.day, rng.randint(7, 23), rng.randint(0, 59), rng.randint(0, 59))
            # 4% dos leads são a mesma pessoa enviando o formulário de novo (novo registro)
            if emails_seen and rng.random() < 0.04:
                email = rng.choice(emails_seen[-3000:])
            else:
                email = f"lead{lead_n:06d}@exemplo.com.br"
                emails_seen.append(email)
            # reentrada: o lead volta semanas depois (a data de reentrada é a que o funil usa)
            reentry = created + timedelta(days=rng.randint(5, 90)) if rng.random() < 0.18 else created
            reentry = min(reentry, datetime(END.year, END.month, END.day, 23, 0))
            qualified = rng.random() < (0.47 if channel in ("Indicação", "Orgânico") else 0.42)
            status = "Qualificado" if qualified else rng.choice(["Novo", "Em atendimento", "Desqualificado", "Desqualificado"])
            motivo = rng.choice(["Sem interesse", "Telefone inválido", "Já é aluno", "Preço"]) if status == "Desqualificado" else ""
            lead_id = f"00Q{lead_n:012d}"
            produto = course if rng.random() > 0.08 else course_by_id[course][1].upper()  # às vezes vem o nome, não o código
            leads.append([
                lead_id, created.strftime("%Y-%m-%dT%H:%M:%S.000+0000"), reentry.strftime("%Y-%m-%dT%H:%M:%S.000+0000"),
                email, utm, rng.choice(["cpc", "paid_social", "organic", "email", "referral", ""]),
                f"{course.lower()}-{rng.choice(['captacao', 'remarketing', 'institucional'])}" if channel in ("Google Ads", "Meta Ads") else "",
                produto, status, motivo, rng.choice(CONSULTANTS),
            ])
            if not qualified or rng.random() > 0.31:
                continue

            opp_n += 1
            opp_created = reentry + timedelta(days=rng.randint(0, 10))
            if opp_created.date() > END:
                continue
            p_win = 0.36
            won = rng.random() < p_win
            lost_or_open = rng.choice(["Fechada perdida", "Fechada perdida", "Proposta enviada"])
            stage = "Fechada ganha" if won else lost_or_open
            opp_id = f"006{opp_n:012d}"
            mensal = course_by_id[course][5]
            opps.append([opp_id, lead_id, opp_created.strftime("%Y-%m-%dT%H:%M:%S.000+0000"), stage, course, f"{mensal:.2f}"])
            if not won:
                continue
            cand_n += 1
            enroll_date = opp_created.date() + timedelta(days=rng.randint(0, 7))
            if enroll_date > END:
                continue
            cand_id = f"CAND{cand_n:07d}"
            candidates.append([cand_id, email, opp_id, enroll_date.strftime("%d/%m/%Y")])
            enr_n, tit_n = _enroll(cand_id, course, enroll_date, enrollments, coupons_rows, installments, lms_rows, enr_n, tit_n)

        # matrícula direta no site, sem oportunidade no CRM (~10% das vendas)
        for _ in range(max(int(rng.gauss(0.55 * seasonal(d), 0.5)), 0)):
            cand_n += 1
            course = rng.choices(course_ids, COURSE_WEIGHTS)[0]
            cand_id = f"CAND{cand_n:07d}"
            candidates.append([cand_id, f"site{cand_n:06d}@exemplo.com.br", "", d.strftime("%d/%m/%Y")])
            enr_n, tit_n = _enroll(cand_id, course, d, enrollments, coupons_rows, installments, lms_rows, enr_n, tit_n)

    # registros com erro de digitação no ERP: a Silver manda para a quarentena
    for k in range(1, 9):
        enr_n += 1
        bad = [f"ALUN{enr_n:07d}", f"CAND{cand_n:07d}", "C04", "15/03/2026", "A", "", br_money(329.0), "Pix"]
        if k <= 3:
            bad[2] = "C99"  # curso inexistente
        elif k <= 6:
            bad[3] = rng.choice(["31/02/2026", "00/00/0000", "2026-03-15"])  # data inválida ou fora do padrão
        else:
            bad[6] = ""  # mensalidade vazia
        enrollments.append(bad)

    return leads, opps, candidates, enrollments, coupons_rows, installments, lms_rows


def _enroll(cand_id, course, enroll_date, enrollments, coupons_rows, installments, lms_rows, enr_n, tit_n):
    course_row = next(c for c in COURSES if c[0] == course)
    duration, base_price = course_row[4], course_row[5]
    enr_n += 1
    mat_id = f"ALUN{enr_n:07d}"

    if enroll_date >= NEW_BOLETO_START:
        methods, weights = PAYMENT_METHODS + [NEW_BOLETO], [0.33, 0.15, 0.18, 0.34]
    else:
        methods, weights = PAYMENT_METHODS, [0.42, 0.18, 0.40]
    method = rng.choices(methods, weights)[0]

    # cupom: 35% dos candidatos usam; a partir de set/2026 o sistema permite mais de um
    coupon_pct = 0.0
    if rng.random() < 0.35:
        code = rng.choice(COUPONS)
        coupon_pct = int("".join(ch for ch in code if ch.isdigit())) / 100
        incl = enroll_date - timedelta(days=rng.randint(0, 5))
        coupons_rows.append([cand_id, code, incl.strftime("%d/%m/%Y %H:%M:%S")])
        if enroll_date >= MULTI_COUPON_START and rng.random() < 0.30:
            code2 = rng.choice([c for c in COUPONS if c != code])
            coupons_rows.append([cand_id, code2, (incl + timedelta(hours=rng.randint(1, 48))).strftime("%d/%m/%Y %H:%M:%S")])
    price = round(base_price * (1 - coupon_pct), 2)

    # devolução: desiste em até 7 dias com reembolso (não é venda líquida nem evasão)
    if rng.random() < 0.04:
        status_date = enroll_date + timedelta(days=rng.randint(1, 7))
        enrollments.append([mat_id, cand_id, course, enroll_date.strftime("%d/%m/%Y"), "D",
                            status_date.strftime("%d/%m/%Y"), br_money(price), method])
        return enr_n, tit_n

    # sinais de risco
    p_late_first = {"Cartão de crédito": 0.05, "Pix": 0.10, "Boleto": 0.14, NEW_BOLETO: 0.50}[method]
    late_first = rng.random() < p_late_first
    low_engagement = rng.random() < 0.24

    # permanência: risco mensal de evasão
    status, status_date = "A", None
    months_active = 0
    today_months = (END.year - enroll_date.year) * 12 + (END.month - enroll_date.month)
    for m in range(1, min(duration, today_months) + 1):
        hazard = 0.018
        if m <= 6:
            hazard *= (3.2 if late_first else 1.0) * (2.6 if low_engagement else 1.0)
        if rng.random() < hazard:
            status = "T" if rng.random() < 0.3 else "C"
            status_date = enroll_date + timedelta(days=30 * m - rng.randint(0, 25))
            break
        months_active = m
    else:
        if duration <= today_months:
            status, status_date = "F", enroll_date + timedelta(days=30 * duration)
    if status == "A":
        months_active = min(duration, today_months)

    enrollments.append([mat_id, cand_id, course, enroll_date.strftime("%d/%m/%Y"), status,
                        status_date.strftime("%d/%m/%Y") if status_date else "", br_money(price), method])

    # mensalidades até a saída (ou até hoje)
    n_parcels = max(1, months_active + (1 if status in ("C", "T") else 0))
    first_due_offset = 30 if method == NEW_BOLETO else 5
    for p in range(1, n_parcels + 1):
        due = enroll_date + timedelta(days=first_due_offset + 30 * (p - 1))
        if due > END:
            break
        tit_n += 1
        is_last_before_exit = status in ("C", "T") and p == n_parcels
        if p == 1 and late_first:
            paid = None if rng.random() < 0.45 else due + timedelta(days=rng.randint(31, 75))
        elif is_last_before_exit:
            paid = None if rng.random() < 0.7 else due + timedelta(days=rng.randint(10, 60))
        else:
            paid = due + timedelta(days=rng.choice([-3, -1, 0, 0, 1, 2, 5, 12]))
        if paid and paid > END:
            paid = None
        installments.append([f"TIT{tit_n:08d}", mat_id, p, due.strftime("%d/%m/%Y"), br_money(price),
                             paid.strftime("%d/%m/%Y") if paid else ""])

    # AVA: atividade nas 12 primeiras semanas (enquanto ativo)
    weeks = min(12, max(1, months_active * 4 + (2 if status in ("C", "T") else 0)))
    for w in range(weeks):
        week_start = enroll_date + timedelta(days=7 * w)
        if week_start > END:
            break
        if low_engagement and w < 4:
            minutes = rng.choice([0, 0, 0, 5, 12])
        else:
            minutes = max(0, int(rng.gauss(140, 50)))
        activities = 0 if minutes < 20 else rng.randint(1, 4)
        lms_rows.append([mat_id, week_start.isoformat(), minutes, activities])
    return enr_n, tit_n


def gen_google_ads():
    campaigns = [(f"{c[0].lower()}-captacao", c[0]) for c in COURSES[:10]] + [("institucional-marca", None)]
    rows = []
    for d in days(START, END):
        for camp, _course in campaigns:
            clicks = max(0, int(rng.gauss(95 * seasonal(d), 15)))
            cpc = rng.uniform(2.2, 3.4) if d < date(2026, 8, 1) else rng.uniform(2.9, 4.1)
            cost = clicks * cpc
            conv = sum(1 for _ in range(clicks) if rng.random() < 0.055)
            rows.append([d.strftime("%Y-%m-%d"), "123-456-7890", camp, int(cost * 1_000_000),
                         clicks * rng.randint(9, 16), clicks, conv])
    return rows


def gen_targets():
    rows = []
    areas = ["Direito", "Gestão", "Tecnologia", "Educação"]
    base = {"Direito": 60, "Gestão": 52, "Tecnologia": 34, "Educação": 26}
    for y in (2025, 2026):
        for m in range(1, 13):
            sf = seasonal(date(y, m, 15))
            for a in areas:
                meta = round(base[a] * sf * (1.12 if y == 2026 else 1.0))
                rows.append([f"{m:02d}/{y}", a, meta, br_money(meta * 380.0 * 12)])
    return rows


def gen_ga4(con: duckdb.DuckDBPyConnection, out_dir: Path) -> None:
    """GA4 no formato do export do BigQuery, gerado em SQL (rápido e reproduzível)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    con.execute("SET threads = 1")
    con.execute(f"SELECT setseed({SEED / 100})")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE sessions AS
        WITH d AS (
            SELECT CAST(dt AS DATE) AS dt FROM range(DATE '{GA4_START}', DATE '{END}' + 1, INTERVAL 1 DAY) t(dt)
        ),
        s AS (
            SELECT dt, UNNEST(range(CAST(620 * (CASE month(dt) WHEN 1 THEN 1.35 WHEN 2 THEN 1.45 WHEN 3 THEN 1.25
                WHEN 7 THEN 1.25 WHEN 8 THEN 1.3 WHEN 12 THEN 0.6 ELSE 0.9 END) AS INT))) AS n FROM d
        )
        SELECT
            dt, n,
            'u' || CAST(CAST(random() * 180000 AS INT) AS VARCHAR) || '.' || CAST(CAST(random() * 999999 AS INT) AS VARCHAR) AS user_pseudo_id,
            CAST(epoch(dt) + random() * 86399 AS BIGINT) AS session_ts,
            CASE WHEN random() < 0.40 THEN 'google' WHEN random() < 0.55 THEN 'facebook' WHEN random() < 0.6 THEN '(direct)'
                 WHEN random() < 0.7 THEN 'instagram' ELSE 'newsletter' END AS source,
            CASE WHEN random() < 0.68 THEN 'mobile' WHEN random() < 0.9 THEN 'desktop' ELSE 'tablet' END AS device,
            list_element(['São Paulo','Minas Gerais','Rio de Janeiro','Paraná','Bahia','Rio Grande do Sul','Pernambuco','Goiás'],
                         1 + CAST(floor(random() * 8) AS INT)) AS region,
            1 + CAST(floor(random() * 4) AS INT) AS n_pages,
            random() AS r_funnel,
            list_element(['/cursos/direito-digital','/cursos/gestao-de-projetos','/cursos/ciencia-de-dados',
                          '/cursos/direito-tributario','/','/blog/como-escolher-uma-pos'], 1 + CAST(floor(random() * 6) AS INT)) AS landing
        FROM s
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE events AS
        WITH base AS (
            SELECT *, CAST(session_ts AS BIGINT) AS ga_session_id FROM sessions
        ),
        ev AS (
            SELECT b.*, 'session_start' AS event_name, 0 AS seq, landing AS page FROM base b
            UNION ALL
            SELECT b.*, 'page_view', p, CASE WHEN p = 1 THEN landing ELSE '/cursos' END
            FROM base b, range(1, b.n_pages + 1) t(p)
            UNION ALL SELECT b.*, 'view_item', 10, landing FROM base b WHERE r_funnel < 0.30
            UNION ALL SELECT b.*, 'generate_lead', 11, '/inscricao' FROM base b WHERE r_funnel < 0.065
            UNION ALL SELECT b.*, 'begin_checkout', 12, '/checkout' FROM base b WHERE r_funnel < 0.018
            UNION ALL SELECT b.*, 'purchase', 13, '/checkout/obrigado' FROM base b WHERE r_funnel < 0.0045
        )
        SELECT
            strftime(dt, '%Y%m%d') AS event_date,
            (session_ts + seq * 20) * 1000000 AS event_timestamp,
            event_name,
            user_pseudo_id,
            [
                {'key': 'ga_session_id', 'value': {'string_value': NULL, 'int_value': ga_session_id}},
                {'key': 'page_location', 'value': {'string_value': 'https://www.escolahorizonte.example' || page, 'int_value': NULL}},
                {'key': 'session_engaged', 'value': {'string_value': CASE WHEN n_pages > 1 THEN '1' ELSE '0' END, 'int_value': NULL}}
            ] AS event_params,
            {'source': source, 'medium': CASE source WHEN 'google' THEN 'cpc' WHEN 'facebook' THEN 'paid_social'
                 WHEN 'instagram' THEN 'paid_social' WHEN 'newsletter' THEN 'email' ELSE '(none)' END,
             'name': CASE WHEN source IN ('google', 'facebook', 'instagram') THEN 'captacao-2026' ELSE '(direct)' END} AS traffic_source,
            {'category': device} AS device,
            {'country': 'Brazil', 'region': region} AS geo
        FROM ev
    """)
    # a sincronização gravou cópias das linhas com event_date nulo nesta janela
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE events_final AS
        SELECT * FROM events
        UNION ALL
        SELECT * REPLACE (CAST(NULL AS VARCHAR) AS event_date) FROM events
        WHERE event_date BETWEEN '{GA4_DUP_START:%Y%m%d}' AND '{GA4_DUP_END:%Y%m%d}'
          AND random() < 0.97
    """)
    total = con.execute("SELECT count(*), count(*) FILTER (WHERE event_date IS NULL) FROM events_final").fetchone()
    for f in out_dir.glob("*.parquet"):
        f.unlink()
    con.execute(f"""
        COPY (SELECT *, coalesce(substr(event_date, 1, 6), strftime(make_timestamp(event_timestamp), '%Y%m')) AS _month FROM events_final)
        TO '{out_dir.as_posix()}' (FORMAT PARQUET, PARTITION_BY (_month), OVERWRITE_OR_IGNORE)
    """)
    print(f"  data/landing/ga4/events: {total[0]:,} eventos ({total[1]:,} cópias com event_date nulo)")


def main() -> None:
    print("Gerando landing zone (seed fixa)...")
    leads, opps, cands, enrs, coups, insts, lms = gen_crm_and_erp()
    write_csv(LANDING / "crm" / "leads.csv",
              ["Id", "CreatedDate", "Data_Ultima_Reentrada__c", "Email", "UTM_Source__c", "UTM_Medium__c",
               "UTM_Campaign__c", "Produto_Interesse__c", "Status", "Motivo_Desqualificacao__c", "OwnerId"], leads)
    write_csv(LANDING / "crm" / "opportunities.csv",
              ["Id", "Lead__c", "CreatedDate", "StageName", "Curso__c", "Amount"], opps)
    write_csv(LANDING / "erp" / "candidatos.csv", ["CAND_ID", "EMAIL", "ID_OPORTUNIDADE_CRM", "DT_INSCRICAO"], cands, ";")
    write_csv(LANDING / "erp" / "matriculas.csv",
              ["ALUN_MATRICULA", "CAND_ID", "CURS_ID", "DT_MATRICULA", "ST_MATRICULA", "DT_STATUS", "VL_MENSALIDADE",
               "DS_FORMA_PAGAMENTO"], enrs, ";")
    write_csv(LANDING / "erp" / "candidato_cupom.csv", ["CAND_ID", "COD_CUPOM", "DATA_HORA_INC"], coups, ";")
    write_csv(LANDING / "erp" / "cursos.csv", ["CURS_ID", "NM_CURSO", "DS_AREA", "DS_NIVEL", "NR_DURACAO_MESES", "VL_MENSALIDADE"],
              [[c[0], c[1], c[2], c[3], c[4], br_money(c[5])] for c in COURSES], ";")
    write_csv(LANDING / "financeiro" / "mensalidades.csv",
              ["ID_TITULO", "ALUN_MATRICULA", "NR_PARCELA", "DT_VENCIMENTO", "VL_TITULO", "DT_PAGAMENTO"], insts, ";")
    write_csv(LANDING / "ava" / "atividade_semanal.csv", ["matricula", "semana_inicio", "minutos", "atividades_entregues"], lms)
    write_csv(LANDING / "ads" / "google_ads_campaign_daily.csv",
              ["segments_date", "customer_id", "campaign_name", "metrics_cost_micros", "metrics_impressions",
               "metrics_clicks", "metrics_conversions"], gen_google_ads())
    write_csv(LANDING / "metas" / "metas_comerciais.csv", ["Mes", "Area", "Meta_Matriculas", "Meta_Receita"], gen_targets(), ";")
    with duckdb.connect() as con:
        gen_ga4(con, LANDING / "ga4" / "events")
    print("Pronto.")


if __name__ == "__main__":
    main()
