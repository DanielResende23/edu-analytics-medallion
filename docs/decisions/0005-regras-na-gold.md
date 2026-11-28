# 0005 · Regra de negócio na Gold, não em DAX

- **Status:** aceita
- **Data:** 2026-11-28

## Contexto

Em modelos que crescem só dentro do Power BI, as regras de linha (lead válido, venda líquida, evasão, canal de origem) acabam em colunas calculadas DAX com `LOOKUPVALUE` entre fatos. Isso deixa o refresh lento, quebra quando aparece chave duplicada e esconde a regra de quem consulta o dado fora do relatório.

## Decisão

- Flags e classificações de linha são calculadas na Gold: `fl_venda_liquida`, `fl_evasao`, `fl_atraso_1a_parcela`, `fl_baixo_engajamento`, `fl_qualificado`, `fl_oportunidade`, `fl_matricula`, `canal`, `safra`.
- Mapas que o negócio mantém (UTM → canal, código → status) são seeds versionados no Git, não `SWITCH` no DAX.
- O DAX só agrega e compara: contagem, soma, divisão, mês e ano anterior.

## Consequências

- A mesma regra vale para o Power BI, para o SQL ad hoc e para qualquer outro consumidor.
- Mudança de regra passa por pull request com teste, não por edição no Desktop.
