# Roteiro de defesa — Demo Day (2026-12-04)

Respostas para as perguntas que o pôster não responde. Não vão no pôster; ficam na ponta da língua.

---

## 1. Por que o acervo tem "só" 69.349 acórdãos?

Por dois limites, um de infraestrutura e um da fonte.

**Infraestrutura (resolvido).** A RFC propunha o ChromaDB. Ele carregava o índice HNSW inteiro
em RAM e, junto com o índice BM25 da biblioteca `rank_bm25` (~7 GB de dicionários Python em
RAM), a busca levava de 80 a 330 s e a VPS travava nessa escala. A troca:

- **Qdrant**: vetores em disco (mmap) e uma cópia quantizada em int8 na RAM para a busca
  inicial; só o grafo HNSW fica em RAM.
- **BM25 com `bm25s`**: matriz esparsa em disco (mmap). O backend caiu de ~7 GB para ~300 MB.
- Resultado: a mesma busca caiu para 3 a 5 s. Hoje o acervo tem ~470 mil vetores nas duas
  coleções, com memória previsível.

**Fonte (limite do Falcão).** A API do Falcão devolve 10 acórdãos por página e no máximo
19 páginas por consulta. A coleta filtra por dia de julgamento, então cada filtro alcança no
máximo 190 acórdãos por dia. O coletor (`scraper/orchestrator.py`, `page_size=10`,
`max_page_index=19`) espera 1 s entre as páginas para não sobrecarregar o portal.

**Recorte do acervo:** julgados de abr/2024 a mai/2026, 96% de 2025, 25 tribunais. Não tem
súmulas, OJs nem sentenças, e o próprio app avisa isso na tela do guia.

---

## 2. A meta de provimento da RFC

A RFC define a meta assim: "quando o advogado pedir só decisões favoráveis, pelo menos 90% dos
acórdãos retornados têm provimento correto". O pôster mostra a acurácia do Jev: 96% de acerto
numa amostra aleatória de 200 acórdãos do acervo.

As duas medidas não são idênticas. A da RFC olha só os acórdãos que o filtro devolve; a do Jev
olha uma amostra do acervo inteiro. Se perguntarem, a resposta é: o filtro usa o rótulo do Jev,
então o filtro herda o acerto do Jev, e a conferência mediu esse acerto numa amostra aleatória.
A medida exata da RFC pediria conferir só os acórdãos que o filtro devolve, e a próxima rodada
pode fazer isso.
Com confiança do Jev ≥ 0,8 (180 dos 200 casos), o acerto sobe para 98,9%.

Detalhe que convém saber: os 96% valem para o **resultado do recurso**. "Quem recorreu" acertou
96,7% e "a quem favorece" acertou 90,8%, os dois com confiança ≥ 0,8. A regex antiga tinha 64,5%
e dizia só se o recurso foi aceito, não quem ganhou: "recurso negado" é vitória do trabalhador
quando quem recorreu foi a empresa.

---

## 3. Por que P@1 e não P@5, P@10 e RAGAS, como a RFC previa?

**Escolha de desenho: amplitude de temas em vez de profundidade por tema.** O recurso escasso
da avaliação foi o tempo de julgamento humano: cada par (tese × acórdão) exige ler a ementa e
decidir se o advogado a citaria na peça.

| Métrica | Pares a julgar em 30 teses |
|---|---|
| P@1 | 30 |
| P@5 | 150 |
| P@10 | 300 |

Com o mesmo tempo, P@1 em 30 teses de temas diferentes cobre mais do domínio que P@5 em 6
teses. Uma avaliação concentrada em poucos temas diria pouco sobre a busca em geral.

**P@1 mede a posição que mais importa.** O advogado lê o primeiro resultado primeiro, e a
triagem por IA existe justamente para pôr o melhor acórdão no topo. P@1 é a métrica mais
exigente para essa posição: o primeiro resultado acerta ou erra, sem média que compense.

**A avaliação foi cega.** Metade das teses veio da assistente jurídica, e a outra metade foi
gerada por IA a partir delas. A avaliadora não sabia a origem de cada tese.

**A infraestrutura para P@5, P@10 e nDCG@10 já existe** (`avaliacao/`, manual em
`docs/avaliacao/README.md`):

- conjunto-ouro com relevância de 0 a 3 e posicionamento (fortalece, enfraquece, neutro);
- pool de 50 candidatos por tese, com o top-10 do BM25 e o top-10 do denso;
- planilhas embaralhadas sem pista do sistema de origem, dois avaliadores e adjudicação;
- concordância (kappa, alfa, AC2), teste t pareado com correção de Holm e IC95% por bootstrap;
- comparação entre sistemas: BM25 sozinho (S0), denso (S1), híbrido RRF (S2) e produção (S7).

O que falta é tempo de julgamento de advogados, e esse é o próximo passo do pôster.

**RAGAS (Faithfulness e Answer Relevance).** As duas medem texto gerado por LLM. No JuriSight,
a resposta gerada é curta e a garantia é por construção: cada frase cita o número do cartão
(#1 a #N) que a sustenta, e o código descarta frase sem citação ou com número fora das decisões
enviadas (`query/search/resposta.py`). Nenhum acórdão sai do modelo; todos saem do acervo.

**Limitação que vale admitir:** uma avaliadora só, então não há medida de concordância nesta
rodada.

---

## 4. LGPD: o que sai do servidor?

- **PDF do cliente:** não sai. Só o modelo local (Ollama, Llama 3.2 3B) lê o PDF.
- **OpenAI:** recebe apenas os campos da busca que o advogado revisou (a estrutura do caso:
  pedido, fatos, normas, tese), para o embedding, a triagem e a resposta, além das ementas
  públicas dos resultados. Nunca recebe o PDF.
- **Typesafe (Jev):** recebe só acórdãos, que são públicos.

---

## 5. Por que 25 tribunais?

O acervo tem os 24 Tribunais Regionais do Trabalho (TRT-1 a TRT-24) e mais um tribunal. Na tela,
cada tribunal aparece como "TRT-4", por exemplo.

---

## 6. O caso de litigância de má-fé citado na introdução

TRT-3, 9ª Turma, por unanimidade, com relatoria do desembargador Weber Leite de Magalhães Pinto
Filho, mantendo a sentença da Vara do Trabalho de Araçuaí (notícia oficial do TRT-3 de
2025-10-27, referência 3 do pôster). A petição usava uma súmula do
TST inexistente para contestar um laudo de perícia médica, com indícios de ter sido gerada pela
IA que o advogado usou. **Quem pagou foi o trabalhador**: R$ 1.200 com base no art. 793-B,
incisos II e V, da CLT, descontados do crédito dele. O número do processo não foi divulgado.

Esse é o argumento do JuriSight: quem sofre a sanção é o cliente, e a ferramenta não deixa a IA
gerar acórdão. Todo resultado sai do acervo, com número do processo e link.
