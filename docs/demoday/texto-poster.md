# Texto do pôster — Demo Day (v4, 2026-12-04)

Público: professores e visitantes que não conhecem o projeto. Fonte mínima: 24 pt.
Seções na ordem do template da Católica SC. Cabeçalho, logo, nome, e-mail e rodapé seguem o
`TEMPLATE_POSTER_PORTFOLIO.pptx`. Termos fixos: acórdão, tese, provimento. Todo número diz a origem.

Figuras e tabelas no padrão ABNT (NBR 14724): o texto cita a ilustração antes dela; o título
fica acima ("Figura N – Título"); a fonte fica abaixo. Citações no sistema numérico
(NBR 10520), em sobrescrito, na ordem em que aparecem no texto.

---

## Cabeçalho

**JuriSight**
Pesquisa de jurisprudência trabalhista alinhada à tese do advogado

*(nome, e-mail e curso no formato do template)*

---

## INTRODUÇÃO

Advogados trabalhistas pesquisam jurisprudência para fundamentar cada petição. As ferramentas
de busca, como o portal de Jurisprudência Nacional da Justiça do Trabalho (Falcão)¹ e o
Jusbrasil², retornam acórdãos sobre o tema, mas não indicam se a decisão favorece ou contraria
a tese que o advogado defende. Ferramentas de IA generativa entraram depressa nessa rotina, e
muitas vezes sem conferência das fontes. Em 2025, o TRT-3 multou por litigância de má-fé uma
parte cuja petição citava uma súmula do TST inexistente, com indícios de ter sido gerada por
IA³. Em entrevista, uma assistente jurídica de um escritório com cerca de 300 processos ativos
relatou gastar cerca de 5 horas por semana nessa pesquisa. As ferramentas de IA que ela testou
também citavam acórdãos inexistentes. A saída que ela propôs orienta este projeto:

> "Eu colocaria o contexto e a intenção argumentativa, assim poderiam ser localizados recursos
> para fortalecer a manifestação."
> — Alexia S. Rebello, assistente jurídica

O JuriSight é um sistema web que recebe o PDF ou a descrição do caso e a tese do advogado, e
retorna acórdãos reais da Justiça do Trabalho, semelhantes ao caso e ordenados pela relevância
para essa tese, com o resultado de cada recurso. Todo resultado vem de um acervo próprio, com
número do processo e link para o tribunal, sem nenhum acórdão gerado por IA.

---

## DESENVOLVIMENTO

A entrevista com a assistente jurídica definiu o escopo do projeto. A Figura 1 mostra os principais casos de uso que saíram dessa entrevista. O advogado pesquisa pela tese, com ou sem o PDF do caso, e revisa a estrutura que o sistema extraiu. Em seguida, ele recebe os acórdãos ordenados por relevância para a tese.

**Figura 1 – Diagrama de casos de uso do JuriSight**
*[imagem: exportar de `docs/Diagramas/Jurisight UC Diagram atual.drawio`]*
Fonte: Elaborado pelo autor (2026).

**Principais funcionalidades** *(ícone + título + uma linha)*

- **Busca a partir do caso:** o advogado envia o PDF ou descreve o caso, e o sistema monta a consulta com o pedido, os fatos e as normas.
- **Revisão pelo advogado:** um modelo de IA local (Llama 3.2) extrai a estrutura do caso, e o advogado confere cada campo antes da busca.
- **Busca híbrida:** combina termos exatos, como "NR-15" e "art. 193 da CLT" (BM25⁴), com similaridade de sentido⁵, e funde as duas listas por RRF⁶.
- **Indexação jurídica:** cada trecho do acórdão leva a ementa como resumo (SAC⁷) e gera dois vetores, um do trecho e outro da ementa, buscados em separado (Poly-Vector⁸).
- **Triagem por IA:** cada acórdão recebe uma nota de 0 a 3 de relevância para a tese, e os de nota mais alta sobem para o topo.
- **Provimento:** o classificador Jev indica o resultado do recurso, quem recorreu e a quem a decisão favorece.

A Figura 2 mostra a arquitetura do sistema. A aplicação roda em contêineres Docker numa VPS da
MagnoHost. O Caddy é a única porta de entrada e serve a aplicação por HTTPS. O front-end usa
Next.js, e a API usa FastAPI. O PostgreSQL, o Qdrant (busca vetorial), o índice BM25 e o
modelo local (Ollama) ficam numa rede interna. Um pipeline no Dagster coleta acórdãos do
Falcão¹ e atualiza os índices. Cada acórdão entra no índice com um resumo junto de cada
trecho (SAC⁷) e com mais de um vetor por documento (Poly-Vector⁸).

**Figura 2 – Arquitetura do JuriSight**
*[imagem: `docs/Diagramas/arquitetura-poster.svg`]*
Fonte: Elaborado pelo autor (2026).

A Tabela 1 mostra o que mudou em relação à proposta da RFC e o ganho medido em cada troca.

**Tabela 1 – Evolução em relação à RFC**

| Proposta na RFC | Sistema entregue | Ganho medido |
|---|---|---|
| ChromaDB | Qdrant + índice BM25, ambos em disco | busca de 80 a 330 s para 3 a 5 s |
| Regras de texto (regex) | Classificador Jev | provimento de 64,5% para 96% de acerto em 200 acórdãos |
| Reranker local | Triagem por IA | menos 3 a 9 s por busca |
| Acórdãos do TST | Acórdãos de 25 tribunais do trabalho | acervo de 69.349 acórdãos |

Fonte: Elaborado pelo autor (2026).

---

## RESULTADOS

A avaliação seguiu as metas da RFC. Uma estudante de Direito julgou o primeiro acórdão
retornado para 30 teses: 15 escritas pela assistente jurídica entrevistada e 15 geradas por
IA a partir delas. A avaliadora não sabia a origem de cada tese. Em 23 das 30 teses, o
primeiro acórdão era relevante para a tese (P@1 = 0,77). O classificador Jev acertou o
resultado do recurso em 96% de 200 acórdãos sorteados e conferidos à mão. A Tabela 2
compara os resultados com as metas da RFC.

**Tabela 2 – Resultados frente às metas da RFC**
*[imagem: `docs/demoday/tabela-resultados.svg`]*

| Métrica da RFC | Meta | Resultado | Situação |
|---|---|---|---|
| Tempo de resposta | menos de 30 s | 3 a 5 s no acervo inteiro (69.349 acórdãos) | Atingida |
| Acórdãos com fonte real | 100% | 100%: todo resultado vem do acervo | Atingida |
| Provimento correto | 90% ou mais | 96% em 200 acórdãos conferidos à mão | Atingida |
| Precisão da busca | P@5 de 0,70 ou mais | P@1 = 0,77 (23 de 30 teses); P@5 na próxima etapa | Parcial |

Fonte: Elaborado pelo autor (2026), com as metas da RFC do projeto.

A Figura 3 mostra a tela de resultados de uma busca, com dados fictícios.

**Figura 3 – Tela de resultados da busca**
*[imagem: captura da tela de resultados, com caso fictício]*
Fonte: Elaborado pelo autor (2026).

**Engenharia e qualidade** *(4 cartões com ícone)*

- **Qualidade:** testes com pytest e Jest exercitam a busca híbrida, os filtros, o provimento e a autenticação, e cobrem 80,5% do código. Quality Gate aprovado no SonarCloud, com nota A em confiabilidade, segurança e manutenibilidade.
- **Entrega contínua:** cada mudança entra por branch e pull request no GitHub. O GitHub Actions testa cada pull request e implanta a branch main na VPS por um runner próprio, sem SSH.
- **Observabilidade:** Prometheus, Grafana e Loki acompanham a disponibilidade, a latência e os logs de todos os serviços.
- **Segurança e LGPD:** HTTPS com HSTS, sessão em cookie HttpOnly e senhas com Argon2id. Só o modelo local lê o PDF do cliente. A OpenAI recebe apenas os campos de busca que o advogado revisou.

A aplicação está em produção e abre pelo QR Code da Figura 4.

**Figura 4 – QR Code para acesso à aplicação**
*[imagem: `docs/demoday/qrcode-jurisight.svg` → https://jurisight.16-5-6-82.sslip.io]*
Fonte: Elaborado pelo autor (2026).

---

## CONCLUSÕES

O JuriSight cumpre o objetivo da RFC: a partir do caso e da tese, o advogado recebe acórdãos
reais, ordenados pela relevância e com o resultado de cada recurso. A medição de cada troca de
componente reduziu a busca de 80 a 330 s para 3 a 5 s e elevou o acerto do provimento de 64,5%
para 96%.

Os resultados têm limitações. Uma única avaliadora julgou só o primeiro acórdão de 30 teses, e o
P@5 da RFC ainda não foi medido. O acervo tem 69.349 acórdãos, 96% de 2025. Ferramentas
comerciais com curadoria humana, como Lexis+ AI e Westlaw, alucinaram em 17% a 33% das perguntas
de um estudo de Stanford⁹, restrito a três produtos e 202 perguntas nos EUA. O próximo passo é
dois advogados julgarem os dez primeiros resultados de cada tese, para medir P@5 e P@10.

---

## REFERÊNCIAS

1. JUSTIÇA DO TRABALHO. **Jurisprudência Nacional (Falcão)**. 2026. Disponível em: https://jurisprudencia.jt.jus.br. Acesso em: 4 dez. 2026.
2. JUSBRASIL. **Jurisprudência**. 2026. Disponível em: https://www.jusbrasil.com.br/jurisprudencia. Acesso em: 4 dez. 2026.
3. TRT-3. **Justiça do Trabalho aplica multa após advogado citar súmula inexistente gerada por inteligência artificial**. 27 out. 2025. Disponível em: https://portal.trt3.jus.br/internet/conheca-o-trt/comunicacao/noticias-juridicas/justica-do-trabalho-aplica-multa-apos-advogado-citar-sumula-inexistente-gerada-por-inteligencia-artificial. Acesso em: 4 dez. 2026.
4. ROBERTSON, S.; ZARAGOZA, H. The probabilistic relevance framework: BM25 and beyond. **Foundations and Trends in Information Retrieval**, v. 3, n. 4, p. 333-389, 2009.
5. KARPUKHIN, V. *et al*. Dense passage retrieval for open-domain question answering. *In*: **EMNLP**, 2020. p. 6769-6781.
6. CORMACK, G. V.; CLARKE, C. L. A.; BÜTTCHER, S. Reciprocal rank fusion outperforms Condorcet and individual rank learning methods. *In*: **SIGIR**, 2009. p. 758-759.
7. REUTER, M. *et al*. **Towards reliable retrieval in RAG systems for large legal datasets**. arXiv, 2025. Disponível em: https://arxiv.org/abs/2510.06999. Acesso em: 4 dez. 2026.
8. LIMA, J. A. O. **Poly-vector retrieval**: reference and content embeddings for legal documents. arXiv, 2025. Disponível em: https://arxiv.org/abs/2504.10508. Acesso em: 4 dez. 2026.
9. MAGESH, V. *et al*. Hallucination-free? Assessing the reliability of leading AI legal research tools. **Journal of Empirical Legal Studies**, v. 22, p. 216-242, 2025.
