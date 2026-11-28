# 0003 · Um cupom por candidato

- **Status:** aceita
- **Data:** 2026-11-28

## Contexto

Desde set/2026 o ERP permite mais de um cupom por candidato. O join direto da matrícula com a tabela de cupons passou a gerar uma linha de venda por cupom: em set–out/2026 seriam 450 vendas em vez de 399 (+13%). O comercial percebeu antes do time de dados.

## Opções

| Opção | Prós | Contras |
|---|---|---|
| Contagem distinta no Power BI | Rápida | Venda líquida, receita e cupons continuam duplicados para todo consumidor da tabela |
| Corrigir na Silver | Corrige para todos | Exige regra de qual cupom vale |

## Decisão

Corrigir na Silver: `slv_erp_cupom_candidato` guarda **um cupom por candidato, o registrado por último** (`ROW_NUMBER() ... ORDER BY incluido_em DESC` + `QUALIFY`), e mantém `qtd_cupons_do_candidato` para auditoria. A matrícula também é garantida como uma linha por curso + matrícula + status.

## Consequências

- O teste `assert_cupom_nao_duplica_matricula` falha se a Gold tiver mais matrículas que a Silver.
- Se o negócio decidir que vale o maior desconto (e não o último cupom), a mudança é uma linha no `ORDER BY`.
