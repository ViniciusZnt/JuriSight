"""
Planilha de coleta: um arquivo só, com 30 linhas. Cada linha é uma tese (15 de advogados e 15
sintéticas inspiradas nelas, misturadas e sem rótulo) e o primeiro resultado que o JuriSight devolve
para ela, para pessoas reais darem relevância e stance. O retorno é importado por
`python -m avaliacao.planilha_julgamento importar ARQUIVO`.

    python -m avaliacao.planilha_coleta sinteticas         # uma nova por tese de advogado
    python -m avaliacao.planilha_coleta exportar [--saida ARQUIVO] [--seed 42]
    python -m avaliacao.planilha_coleta metricas ARQUIVO [--json SAIDA]   # P@1 do retorno

Cada sintética parte de uma tese de advogado (tema e tipo de problema) e defende o lado oposto; o
texto passa pelo mesmo caminho da real (QueryEnricher, depois a busca).
"""
from __future__ import annotations

import argparse
import json
import math
import random
import uuid
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Font, PatternFill, Protection
from openpyxl.worksheet.datavalidation import DataValidation

from avaliacao.geracao import gerar_tese_inspirada
from avaliacao.planilha_julgamento import (
    ABA_COLETA, ABA_INSTRUCOES_COLETA, AMARELO, COL_NOTA_COLETA, COL_STANCE_COLETA, ESCURO, STANCES, _QUEBRA,
    _trecho_ementa,
)

ROOT = Path(__file__).resolve().parent.parent
SAIDA_PADRAO = "data/eval/2-julgamento-relevancia-e-stance.xlsx"
RECLAMANTE, RECLAMADA = "A favor do reclamante (trabalhador)", "A favor da reclamada (empresa)"
OPOSTO = {"reclamante": ("reclamada", RECLAMADA), "reclamada": ("reclamante", RECLAMANTE)}
INSTRUCOES = (
    ("O que fazer", True),
    ("Na aba Julgamento há 30 linhas. Cada uma traz uma tese (o que um advogado digitaria em uma busca de "
     "jurisprudência) e o acórdão que o JuriSight, ferramenta de um TCC, devolveu para ela. Leia os dois e preencha "
     "as colunas amarelas. Leva cerca de 1 hora, e você pode parar e voltar depois.", False),
    ("Nota: o quanto o acórdão serve para a tese", True),
    ("0 = outro problema jurídico.", False),
    ("1 = mesmo tema, mas outro pedido ou outro fato central.", False),
    ("2 = mesmo pedido, mas o fato decisivo é diferente ou o acórdão cobre só parte da tese.", False),
    ("3 = mesmo problema e mesmo fato decisivo: você citaria na peça ou, se for contrário, teria de rebatê-lo.", False),
    ("Stance: só com nota 2 ou 3 (a célula fica vermelha se faltar)", True),
    ("fortalece = o acórdão apoia a tese. enfraquece = vai contra a tese. neutro = não pende para nenhum lado.", False),
    ("É sempre em relação à tese, não ao trabalhador: se a tese defende a empresa, uma decisão a favor da empresa fortalece.", False),
    ("Importante", True),
    ("Responda sozinho. Avalie se o acórdão serve para a tese, não se a tese está certa. Se a ementa não bastar, "
     "clique no número do processo para abrir o acórdão.", False),
    ("Algumas teses foram escritas por profissionais e outras geradas por IA a partir delas, misturadas de propósito. "
     "Isso não muda a forma de avaliar.", False),
    ("Como devolver", True),
    ("Salve e devolva o arquivo em .xlsx. No Google Planilhas: Arquivo > Fazer download > Microsoft Excel (não use CSV). "
     "Nome e e-mail servem só para identificar as respostas.", False),
)
_COLUNAS = (("Código", 38), ("Nº", 5), ("Tese", 55), ("Processo", 27), ("Ementa", 80),
            ("Nota", 8), ("Stance", 14), ("Comentário (opcional)", 30))
_VERMELHO = PatternFill("solid", bgColor="F4B6B6")


# --- sintéticas ---------------------------------------------------------------


def criar_sinteticas(store, enricher, client=None) -> int:
    """Cria uma sintética por tese de advogado que ainda não tem a sua. Devolve quantas criou."""
    teses = store.listar_teses()
    reais = [t for t in teses if t.origem == "advogado"]
    ja = {t.estrutura.get("_inspirada_em") for t in teses if t.origem == "sintetica"}
    criadas = 0
    for real in reais:
        if str(real.id) in ja:
            continue
        lado, lado_texto = OPOSTO[real.estrutura["_lado"]]
        outras = [t.estrutura["_texto_original"] for t in reais if t.id != real.id]
        texto = gerar_tese_inspirada(real.estrutura["_texto_original"], real.tema, lado_texto, outras, client)
        estrutura = enricher.extract_estrutura(texto, intencao=lado_texto).model_dump()
        estrutura.update(_texto_original=texto, _lado=lado, _inspirada_em=str(real.id))
        store.criar_tese(estrutura, "sintetica", real.tema, real.split)
        criadas += 1
        print(f"Sintética {criadas} ({real.tema}, {lado}): {texto[:90]}…")
    return criadas


def teses_da_coleta(store) -> list:
    """As teses de advogado e as sintéticas inspiradas nelas (as sintéticas antigas ficam de fora)."""
    return [
        t for t in store.listar_teses()
        if t.origem == "advogado" or (t.origem == "sintetica" and t.estrutura.get("_inspirada_em"))
    ]


# --- planilha -----------------------------------------------------------------


def caminho_no_projeto(caminho, raiz: Path | None = None) -> Path:
    """O caminho resolvido, desde que fique dentro do projeto: a CLI só grava arquivos no repositório.

    Raises: ValueError se o caminho (relativo à raiz, ou absoluto) sair da raiz, inclusive por "..".
    """
    raiz = (raiz or ROOT).resolve()
    destino = (raiz / caminho).resolve()
    if not destino.is_relative_to(raiz):
        raise ValueError(f"{caminho}: o arquivo de saída precisa ficar dentro de {raiz}")
    return destino



def _aba_instrucoes(wb: Workbook) -> None:
    ws = wb.active
    ws.title = ABA_INSTRUCOES_COLETA
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 92
    for i, rotulo in enumerate(("Seu nome", "Seu e-mail"), start=1):  # B2: lido na importação
        ws.cell(i, 1, rotulo).font = Font(bold=True, size=11)
        ws.cell(i, 2).fill, ws.cell(i, 2).protection = AMARELO, Protection(locked=False)
    for i, (texto, titulo) in enumerate(INSTRUCOES, start=4):
        ws.merge_cells(start_row=i, start_column=1, end_row=i, end_column=2)
        c = ws.cell(i, 1, texto)
        c.alignment = _QUEBRA
        c.font = Font(bold=True, size=12, color="1F3864") if titulo else Font(size=11)
        ws.row_dimensions[i].height = 20 if titulo else 15.5 * math.ceil(len(texto) / 115)
    ws.protection.sheet = True


def _aba_julgamento(wb: Workbook, itens: list) -> None:
    ws = wb.create_sheet(ABA_COLETA)
    for col, (titulo, largura) in enumerate(_COLUNAS, start=1):
        h = ws.cell(1, col, titulo)
        h.fill, h.font, h.alignment = ESCURO, Font(bold=True, color="FFFFFF", size=10), _QUEBRA
        ws.column_dimensions[h.column_letter].width = largura
    ws.column_dimensions["A"].hidden = True  # identifica o par na importação

    for n, (tese, par, doc) in enumerate(itens, start=1):
        linha = n + 1
        texto, ementa = tese.estrutura["_texto_original"], _trecho_ementa(doc)
        for col, valor in enumerate((str(par.id), n, texto, doc.numero_processo or "", ementa, None, None, None), start=1):
            c = ws.cell(linha, col, valor)
            c.alignment, c.font = _QUEBRA, Font(size=10)
            if col >= COL_NOTA_COLETA:
                c.fill, c.protection = AMARELO, Protection(locked=False)
        ws.cell(linha, 3).font = Font(bold=True, size=10)
        if doc.link_original:
            ws.cell(linha, 4).hyperlink = doc.link_original
            ws.cell(linha, 4).font = Font(size=10, color="0563C1", underline="single")
        # cerca de 55 e 80 caracteres por linha nas colunas; 409 é o máximo do Excel
        ws.row_dimensions[linha].height = min(409, 14 * (max(len(texto) // 55, len(ementa) // 80) + 2))

    fim = len(itens) + 1
    nota, stance = ws.cell(1, COL_NOTA_COLETA).column_letter, ws.cell(1, COL_STANCE_COLETA).column_letter
    for letra, opcoes in ((nota, "0,1,2,3"), (stance, ",".join(STANCES))):
        dv = DataValidation(type="list", formula1=f'"{opcoes}"', allow_blank=True, showErrorMessage=True,
                            errorTitle="Valor inválido", error="Escolha um valor da lista.")
        ws.add_data_validation(dv)
        dv.add(f"{letra}2:{letra}{fim}")
    ws.conditional_formatting.add(
        f"{stance}2:{stance}{fim}",
        FormulaRule(formula=[f'AND(OR(${nota}2=2,${nota}2=3,${nota}2="2",${nota}2="3"),${stance}2="")'], fill=_VERMELHO),
    )
    ws.freeze_panes = "A2"
    # formatColumns/Rows liberados para o avaliador poder redimensionar
    ws.protection.sheet = True
    ws.protection.formatColumns = False
    ws.protection.formatRows = False


def exportar_coleta(itens: list, caminho, seed: int = 42, raiz: Path | None = None) -> None:
    """Grava a planilha dentro de `raiz` (padrão: o projeto). `itens`: (tese, par, documento), um por linha, em ordem sorteada."""
    destino = caminho_no_projeto(caminho, raiz)
    ordem = sorted(itens, key=lambda i: str(i[0].id))
    random.Random(seed).shuffle(ordem)
    wb = Workbook()
    _aba_instrucoes(wb)
    _aba_julgamento(wb, ordem)
    destino.parent.mkdir(parents=True, exist_ok=True)
    wb.save(destino)


def primeiro_resultado(tese, store, deps) -> tuple:
    """(par, documento) do 1º resultado do /query para a tese: o topo do RRF, sem a triagem por IA.

    Pede os mesmos 50 do /query, e não 1: o RRF de listas mais curtas pode trocar o primeiro.
    A planilha julgada em 01/12 veio da busca de 04/11, ainda com o reranker FlashRank.
    """
    from query.enrichment.schema import EstruturaArgumentativa
    from query.search.pipeline import N_RESULTADOS_TRIAGEM, buscar

    cards = buscar(EstruturaArgumentativa.model_validate(tese.estrutura),
                   hybrid=deps.hybrid, retriever=deps.retriever, n_resultados=N_RESULTADOS_TRIAGEM)
    if not cards:
        raise ValueError(f"tese {tese.id}: a busca não devolveu nada")
    # upsert: a busca não é 100% repetível, e o 1º resultado pode estar fora do pool montado antes
    par = store.adicionar_pares(tese.id, {cards[0].id: ["hibrido"]})[0]
    return par, deps.retriever.fetch([cards[0].id])[cards[0].id]


# --- métricas do retorno --------------------------------------------------------


def _wilson(acertos: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """IC95% de uma proporção (Wilson), melhor que o normal com n pequeno."""
    p, den = acertos / n, 1 + z * z / n
    centro, meia = (p + z * z / (2 * n)) / den, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return round(centro - meia, 4), round(centro + meia, 4)


def metricas_coleta(linhas: list[dict]) -> dict:
    """Uma linha por tese ({nota, stance, origem}), com o 1º resultado julgado. Relevante = nota >= 2,
    como no benchmark; P@1 estrito = nota 3. O stance só conta nos relevantes."""
    n = len(linhas)
    rel = [l for l in linhas if l["nota"] >= 2]
    r = {
        "n": n,
        "p1": round(len(rel) / n, 4),
        "p1_ic95": _wilson(len(rel), n),
        "p1_estrito": round(sum(l["nota"] == 3 for l in linhas) / n, 4),
        "nota_media": round(sum(l["nota"] for l in linhas) / n, 4),
        "distribuicao": {k: sum(l["nota"] == k for l in linhas) for k in range(4)},
        "stance_relevantes": {s: sum(l["stance"] == s for l in rel) for s in STANCES},
    }
    origens = sorted({l["origem"] for l in linhas})
    if len(origens) > 1:
        r["por_origem"] = {o: metricas_coleta([l for l in linhas if l["origem"] == o]) for o in origens}
    return r


def ler_retorno(caminho, store) -> list[dict]:
    """Linhas com nota da planilha devolvida, com a origem da tese (advogado/sintética) tirada do banco."""
    origem = {p.id: t.origem for t in store.listar_teses() for p in store.pares_da_tese(t.id)}
    ws = load_workbook(caminho, data_only=True)[ABA_COLETA]
    linhas = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row[COL_NOTA_COLETA - 1] in (None, ""):
            continue
        par = uuid.UUID(str(row[0]).strip())
        stance = str(row[COL_STANCE_COLETA - 1] or "").strip().lower()
        linhas.append({"nota": int(float(row[COL_NOTA_COLETA - 1])), "stance": stance, "origem": origem[par]})
    return linhas


def _imprimir(r: dict, rotulo: str) -> None:
    lo, hi = r["p1_ic95"]
    print(f"{rotulo:<10} n={r['n']:>2}  P@1={r['p1']:.3f} (IC95% {lo:.2f}–{hi:.2f})  "
          f"P@1 nota 3={r['p1_estrito']:.3f}  nota média={r['nota_media']:.2f}  "
          f"notas 0/1/2/3={'/'.join(str(v) for v in r['distribuicao'].values())}  "
          f"stance dos relevantes={r['stance_relevantes']}")


# --- CLI ----------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m avaliacao.planilha_coleta", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sinteticas", help="gera uma tese sintética por tese de advogado")
    exp = sub.add_parser("exportar", help="grava a planilha de coleta")
    exp.add_argument("--saida", default=SAIDA_PADRAO)
    exp.add_argument("--seed", type=int, default=42)
    met = sub.add_parser("metricas", help="P@1, notas e stance da planilha devolvida")
    met.add_argument("arquivo")
    met.add_argument("--json", help="grava o resultado também em JSON")
    args = parser.parse_args(argv)

    if args.cmd == "metricas":
        from avaliacao.contexto import carregar_store

        r = metricas_coleta(ler_retorno(args.arquivo, carregar_store()))
        _imprimir(r, "todas")
        for origem, sub_r in r.get("por_origem", {}).items():
            _imprimir(sub_r, origem)
        if args.json:
            destino = caminho_no_projeto(args.json)
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        return

    if args.cmd == "sinteticas":
        from avaliacao.contexto import carregar_store
        from query.enrichment.query_enrichment import QueryEnricher

        print(f"{criar_sinteticas(carregar_store(), QueryEnricher())} sintética(s) criada(s)")
        return

    from avaliacao.contexto import carregar_dependencias

    caminho_no_projeto(args.saida)  # falha antes das buscas, não depois
    deps = carregar_dependencias()
    itens = [(t, *primeiro_resultado(t, deps.store, deps)) for t in teses_da_coleta(deps.store)]
    exportar_coleta(itens, args.saida, args.seed)
    print(f"{args.saida}: {len(itens)} linhas")


if __name__ == "__main__":
    main()
