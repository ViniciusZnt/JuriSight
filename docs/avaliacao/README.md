# Avaliação da busca

Para saber se uma mudança na busca melhorou ou piorou o resultado, o projeto tem uma
régua: um **conjunto-ouro** de pares (tese × acórdão) com **relevância 0–3** e **stance**
(fortalece / enfraquece / neutro), julgados por pessoas. O `benchmark` roda a busca (e o
pipeline de produção, S7) para cada tese e reporta as métricas. Só mede, não muda a busca.

Precisa do Postgres no ar e do índice Qdrant/BM25 construído (README, "Rodar localmente";
detalhes na Wiki, página Operação). Variáveis do `.env` (ver `.env.example`): `OPENAI_GEN_MODEL` (escreve as
teses sintéticas e atribui o tema), `AVALIACAO_SEED` (sorteios; padrão 42) e
`AVALIACAO_ADJUDICADOR` (e-mail de quem decide os pares em que os avaliadores discordam).

## 1. `construir`: o conjunto-ouro

```bash
uv run python -m avaliacao.construir [--teses 100] [--sim]
```

Duas etapas **idempotentes** (dá para interromper e retomar):

1. **teses**: completa até `--teses` (reais das conversas e sintéticas; conversas de contas
   `@example.com`, dos testes E2E, ficam de fora). A OpenAI escreve as sintéticas e atribui o
   tema, que decide o split dev/teste. Mostra a estimativa e pede confirmação (`--sim` pula);
2. **pool**: para cada tese, une os 50 candidatos do híbrido, o top-10 do BM25 e o top-10 do denso.
   O pool era de 30 até a triagem por IA: os pares das posições 31 a 50 precisam ser julgados
   (o `exportar` só traz os pares sem rótulo) antes da medição final.

## 2. Benchmark de sistemas (S0, S1, S2, S7)

Compara os sistemas sobre as mesmas teses, com rótulos de duas pessoas:

1. **Teses dos advogados:** `uv run python -m avaliacao.teses_advogados importar ARQUIVO...`, com
   `docs/avaliacao/1-producao-de-teses.xlsx` preenchida (origem `advogado`; idempotente).
2. **`construir`** (seção 1): completa com teses sintéticas e monta o pool.
3. **Exportar os lotes:** `uv run python -m avaliacao.planilha_julgamento exportar [--teses id,... | --todas] [--pasta data/eval/lotes] [--seed 42]`
   gera um `.xlsx` por tese, embaralhado e sem pista do sistema de origem. Envie cada lote a **duas pessoas**.
4. **Importar:** `... planilha_julgamento importar ARQUIVO...` grava `humano:<email>`, rodada 1
   (linhas inválidas são avisadas e ignoradas; reimportar não duplica). Os pares pendentes vão
   ao adjudicador num lote exportado de novo; `... importar --adjudicacao ARQUIVO` grava a
   **rodada 2** e falha sem gravar se o e-mail do arquivo não for o do adjudicador.
5. **Rodar:** `uv run python -m avaliacao.benchmark rodar [--sistemas S0,S1,S2,S7] [--split dev|teste|todos] [--saida DIR]`
   grava `data/eval/runs/<data>_runs.json`.
6. **Relatório:** `uv run python -m avaliacao.benchmark relatorio data/eval/runs/<data>_runs.json`.

**Escala (0–3):** 0 outro problema jurídico; 1 mesmo ramo, mas outro pedido ou fato central;
2 mesmo pedido, com fato decisivo diferente ou só em parte; 3 mesmo problema e mesmo fato
decisivo ("eu citaria na peça"). O **stance** só vale para nota 2 ou 3; com 0 ou 1 grava-se `neutro`.

**Rótulo final** de um par com vários humanos: se o adjudicador julgou na rodada 2, vale o
dele. Senão, notas iguais valem a nota; diferença de 1 fica com a **menor**; diferença de 2 ou
mais (ou stance diferente com as duas notas >= 2) fica **pendente** e sai das métricas. Com um
só humano, vale o dele. O relatório lista cada pendente; **zere-os antes da medição final**. A
concordância (kappa, alfa, AC2) usa só a rodada 1.

**Sistemas.** Todos devolvem o top-20. S2 e S7 partem dos mesmos 50 candidatos do híbrido (os
do `/query`). O S7 avalia os 50 com a triagem de produção (`query/search/triagem.py`, lotes de 10,
`OPENAI_TRIAGEM_MODEL`) e reaproveita o `public.triagem_cache`: rodar de novo não paga de novo.
O embedding da OpenAI é calculado uma vez por texto e reaproveitado, então a latência medida
exclui o embedding repetido. Cada tese/sistema S2 e S7 grava `fora_dos_candidatos` (deve vir
vazio) e falhas isoladas ficam em `teses_com_erro`, sem abortar a run.

| Sistema | O que é |
|---------|---------|
| S0 | BM25 sozinho |
| S1 | Denso sozinho (2 coleções, RRF) |
| S2 | Híbrido RRF (os 50 do `/query`, na ordem do RRF) |
| S7 | S2 + triagem por IA (nota 0–3; o que a tela mostra) |

Para escolher entre 40 e 50 decisões por busca, rode o S7 no split `dev` com cada valor de
`N_RESULTADOS_TRIAGEM` (`query/search/pipeline.py`) e compare o nDCG@10.

**Métricas.** A principal é o **nDCG@10** (ganho 2^nota − 1). As demais: MRR@10, P@5, P@10,
Recall@10, Recall@20 e MAP@10 (relevante = nota >= 2) e **Judged@10** (fração do top-10 com
rótulo). Tese sem nenhum relevante fica fora das médias que dependem disso. O **teto** é o
nDCG@10 da melhor ordem possível dos 50 candidatos; os **perdidos** são os relevantes que BM25
ou denso trouxeram no top-10 e o híbrido deixou fora dos 50.

**Limitação:** o Recall@20 de S0 e S1 é enviesado para baixo, porque as posições 11 a 20 deles
só têm rótulo se caírem nos 50 do híbrido. Compare-os por Judged@10 e nDCG@10.

**Estatística.** Diferenças pareadas por tese (S7×S2, S0×S2, S1×S2): teste t
pareado com correção de **Holm**, Wilcoxon com Benjamini-Hochberg como checagem e IC95% por
bootstrap (10.000 reamostragens, seed fixa). Como a correção depende de quantos contrastes
entram (`m_holm` no JSON), **só cite p ajustado de uma run com todos os sistemas**.

## Resultados medidos: 1º resultado (P@1)

A coleta final é a planilha simples de `avaliacao.planilha_coleta`: 30 teses (15 de advogados e
15 sintéticas inspiradas nelas, misturadas e sem rótulo), cada uma com o 1º resultado da busca de
produção de 04/11/2026 (híbrido RRF com o FlashRank `ms-marco-MultiBERT-L-12` sobre 30 candidatos;
a triagem S7 veio depois). Uma avaliadora (estudante de Direito) julgou os 30 pares.
O número vale para essa versão da busca, não para a de hoje com a triagem por IA.

Arquivos desta pasta:

- `2-julgamento-relevancia-e-stance(Final).xlsx`: a planilha devolvida pela avaliadora (30 linhas).
- `2-origem-das-teses.csv`: origem de cada linha (`advogado` ou `sintetica`) e, nas sintéticas,
  a tese de advogado que a inspirou. A planilha não mostra a origem para não influenciar quem julga;
  com este arquivo dá para conferir a divisão 15/15 sem o banco.
- `2-resultado-p1-2026-12-01.json`: a saída de `metricas --json` da tabela abaixo.

```bash
uv run python -m avaliacao.planilha_coleta metricas "docs/avaliacao/2-julgamento-relevancia-e-stance(Final).xlsx" [--json SAIDA]
```

O comando lê a origem das teses do banco de avaliação.

| Teses | n | P@1 (nota >= 2) | IC95% (Wilson) | P@1 só nota 3 | Nota média |
|-------|---|-----------------|----------------|---------------|------------|
| Todas | 30 | **0,767** | 0,59–0,88 | 0,467 | 2,10 |
| Advogados | 15 | 0,800 | 0,55–0,93 | 0,533 | 2,20 |
| Sintéticas | 15 | 0,733 | 0,48–0,89 | 0,400 | 2,00 |

Notas 0/1/2/3: 4/3/9/14. Stance dos 23 relevantes: 16 fortalecem, 7 enfraquecem (busca sem filtro
de provimento). Uma linha por tese mede só o P@1: P@5, P@10 (metas da RFC), nDCG@10 e a comparação
entre sistemas ficam sem medição. Sem segundo avaliador, não há kappa nem adjudicação; a planilha
não tem e-mail em B2, então ela não foi importada com `planilha_julgamento importar`.

## Resultados medidos: latência por sistema

Mediana / p95, em segundos, de um smoke em 5 teses; inclui a busca inteira, medida nesta
máquina, sem GPU. S3 a S6 eram os rerankers (FlashRank, gte, bge, monoPTT5), removidos quando a
triagem por IA (S7) os substituiu; os números ficam como registro do porquê. Exclui o embedding repetido da OpenAI (ver "Sistemas"), então a latência
em produção é um pouco maior.

| Sistema | Latência (mediana / p95) |
|---------|--------------------------|
| S0 | 0,01 / 0,01 |
| S1 | 0,36 / 1,48 |
| S2 | 0,43 / 0,50 |
| S3 | 3,14 / 3,62 |
| S4 | 6,85 / 10,13 |
| S5 | 5,66 / 6,71 |
| S6 | 8,83 / 15,48 |
