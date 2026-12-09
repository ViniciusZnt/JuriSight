"""Testes da planilha de coleta e das sintéticas inspiradas (store, documentos e LLM falsos; sem banco)."""
import uuid
from types import SimpleNamespace

import openpyxl
import pytest

from avaliacao import planilha_coleta as pc
from avaliacao import planilha_julgamento as pj
from avaliacao.geracao import gerar_tese_inspirada
from avaliacao.store import Par, Tese
from scraper.schema import DocumentoJuridico


def _tese(texto, origem="advogado", lado="reclamante", **extra):
    return Tese(uuid.uuid4(), {"tese_central": "tese do LLM, invertida", "_texto_original": texto, "_lado": lado, **extra},
                origem, "horas extras", "dev", None)


def _doc(i):
    return DocumentoJuridico(
        id_documento=f"d{i}", tipo_documento="ACORDAO", hierarquia_categoria=1,
        numero_processo=f"0000{i}-00.2020.5.01.0001", ementa=f"Ementa {i}", fundamentacao="F" * 4000,
        link_original=f"http://x/{i}",
    )


class _FakeStore:
    def __init__(self, teses, pares=None):
        self.teses, self.pares, self.julgamentos = list(teses), pares or {}, {}

    def listar_teses(self):
        return self.teses

    def pares_da_tese(self, tese_id):
        return self.pares.get(tese_id, [])

    def criar_tese(self, estrutura, origem, tema, split, documento_origem_id=None):
        self.teses.append(Tese(uuid.uuid4(), estrutura, origem, tema, split, documento_origem_id))

    def gravar_julgamento(self, j):
        self.julgamentos[(j.par_id, j.juiz, j.rodada)] = j


class _FakeOpenAI:
    def __init__(self):
        self.chamadas = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(parse=self._parse))

    def _parse(self, **kw):
        self.chamadas.append(kw)
        msg = SimpleNamespace(parsed=SimpleNamespace(texto=f"  nova tese {len(self.chamadas)} "))
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


class _FakeEnricher:
    def extract_estrutura(self, texto, intencao=None):
        return SimpleNamespace(model_dump=lambda: {"tese_central": texto, "lado_recebido": intencao})


def test_tese_inspirada_usa_a_real_e_os_exemplos():
    cli = _FakeOpenAI()
    assert gerar_tese_inspirada("tese real", "horas extras", pc.RECLAMADA, ["estilo 1", "estilo 2"], cli) == "nova tese 1"
    mensagens = cli.chamadas[0]["messages"]
    assert "estilo 1" in mensagens[0]["content"] and "estilo 2" in mensagens[0]["content"]
    assert "tese real" in mensagens[1]["content"] and "horas extras" in mensagens[1]["content"]
    assert "a favor da reclamada" in mensagens[1]["content"]


def test_uma_sintetica_por_real_do_lado_oposto_e_idempotente():
    a, b = _tese("real A", lado="reclamante"), _tese("real B", lado="reclamada")
    antiga = _tese("", origem="sintetica")  # sintética antiga não conta como já feita
    store = _FakeStore([a, b, antiga])
    cli = _FakeOpenAI()

    assert pc.criar_sinteticas(store, _FakeEnricher(), cli) == 2
    novas = [t for t in store.teses if t.estrutura.get("_inspirada_em")]
    assert {t.estrutura["_inspirada_em"]: t.estrutura["_lado"] for t in novas} == {str(a.id): "reclamada", str(b.id): "reclamante"}
    assert all(t.origem == "sintetica" and t.tema == "horas extras" and t.split == "dev" for t in novas)
    assert novas[0].estrutura["lado_recebido"] == pc.RECLAMADA
    assert "real A" not in cli.chamadas[0]["messages"][0]["content"]  # a própria não entra como estilo

    assert pc.criar_sinteticas(store, _FakeEnricher(), cli) == 0
    assert len(pc.teses_da_coleta(store)) == 4  # a antiga fica de fora


@pytest.fixture
def planilha(tmp_path):
    real = _tese("texto da real")
    sintetica = _tese("texto da sintética", origem="sintetica", _inspirada_em=str(real.id))
    pares = {t.id: [Par(uuid.uuid4(), t.id, f"d{i}", ["hibrido"])] for i, t in enumerate((real, sintetica))}
    itens = [(t, pares[t.id][0], _doc(i)) for i, t in enumerate((real, sintetica))]
    caminho = tmp_path / "coleta.xlsx"
    pc.exportar_coleta(itens, caminho, seed=1, raiz=tmp_path)
    return caminho, _FakeStore([real, sintetica], pares)


def test_uma_linha_por_tese_e_cegueira(planilha):
    caminho, _ = planilha
    wb = openpyxl.load_workbook(caminho)
    assert wb.sheetnames == [pj.ABA_INSTRUCOES_COLETA, pj.ABA_COLETA]
    ws = wb[pj.ABA_COLETA]
    linhas = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[0]]
    assert len(linhas) == 2
    assert {r[2] for r in linhas} == {"texto da real", "texto da sintética"}
    assert ws.cell(2, 4).hyperlink.target.startswith("http://x/")
    assert ws.column_dimensions["A"].hidden
    tudo = " ".join(str(c) for r in ws.iter_rows(values_only=True) for c in r if c)
    # nem a estrutura do LLM nem o corredor nem o tipo da tese aparecem
    for proibido in ("invertida", "hibrido", "sintetica", "advogado", "reclamante"):
        assert proibido not in tudo


def _responder(caminho, notas, stances=None, email="Ana@Exemplo.com"):
    wb = openpyxl.load_workbook(caminho)
    wb[pj.ABA_INSTRUCOES_COLETA]["B2"] = email
    ws = wb[pj.ABA_COLETA]
    ids = {}
    for i, nota in notas.items():
        ws.cell(2 + i, pj.COL_NOTA_COLETA, nota)
        ws.cell(2 + i, pj.COL_STANCE_COLETA, (stances or {}).get(i))
        ids[i] = uuid.UUID(ws.cell(2 + i, pj.COL_PAR).value)
    wb.save(caminho)
    return ids


def test_retorno_grava_cada_linha_na_sua_tese(planilha):
    caminho, store = planilha
    ids = _responder(caminho, {0: 3, 1: 0}, {0: "enfraquece"})
    assert pj.importar_arquivo(store, caminho) == (2, {})
    g = store.julgamentos
    assert (g[(ids[0], "humano:ana@exemplo.com", 1)].relevancia, g[(ids[0], "humano:ana@exemplo.com", 1)].stance) == (3, "enfraquece")
    assert g[(ids[1], "humano:ana@exemplo.com", 1)].stance == "neutro"


def test_retorno_avisa_stance_faltando(planilha, capsys):
    caminho, store = planilha
    _responder(caminho, {1: 3})
    assert pj.importar_arquivo(store, caminho)[0] == 0
    assert "stance vazio com nota 2 ou 3" in capsys.readouterr().err


def test_par_que_nao_e_de_nenhuma_tese_e_ignorado(planilha):
    caminho, store = planilha
    _responder(caminho, {0: 1})
    wb = openpyxl.load_workbook(caminho)
    wb[pj.ABA_COLETA].cell(2, pj.COL_PAR, str(uuid.uuid4()))
    wb.save(caminho)
    assert pj.importar_arquivo(store, caminho) == (0, {"sem nota": 1, "par fora da tese": 1})


def test_planilha_sem_nenhuma_nota_falha(planilha):
    caminho, store = planilha
    wb = openpyxl.load_workbook(caminho)
    wb[pj.ABA_INSTRUCOES_COLETA]["B2"] = "ana@exemplo.com"
    wb.save(caminho)
    with pytest.raises(ValueError, match="nenhuma nota"):
        pj.importar_arquivo(store, caminho)


def test_metricas_da_coleta_p1_stance_e_por_origem():
    linhas = (
        [{"nota": 3, "stance": "fortalece", "origem": "advogado"}] * 2
        + [{"nota": 2, "stance": "enfraquece", "origem": "advogado"}]
        + [{"nota": 1, "stance": "enfraquece", "origem": "sintetica"}]  # nota < 2: stance não conta
    )
    r = pc.metricas_coleta(linhas)
    assert r["n"] == 4 and r["p1"] == 0.75 and r["p1_estrito"] == 0.5
    assert r["distribuicao"] == {0: 0, 1: 1, 2: 1, 3: 2} and r["nota_media"] == 2.25
    assert r["stance_relevantes"] == {"fortalece": 2, "enfraquece": 1, "neutro": 0}
    lo, hi = r["p1_ic95"]
    assert 0.29 < lo < 0.31 and 0.95 < hi < 0.96  # Wilson, 3/4
    assert r["por_origem"]["advogado"]["p1"] == 1.0 and r["por_origem"]["sintetica"]["p1"] == 0.0


# --- caminhos de saída, 1º resultado e CLI ---------------------------------------


def test_caminho_de_saida_fica_dentro_do_projeto(tmp_path):
    assert pc.caminho_no_projeto("data/eval/x.xlsx", tmp_path) == tmp_path.resolve() / "data" / "eval" / "x.xlsx"
    assert pc.caminho_no_projeto(tmp_path / "y.json", tmp_path) == tmp_path.resolve() / "y.json"
    for fora in ("../fora.xlsx", "data/../../fora.xlsx", "/etc/passwd"):
        with pytest.raises(ValueError, match="dentro de"):
            pc.caminho_no_projeto(fora, tmp_path)


def test_exportar_recusa_saida_fora_do_projeto(tmp_path):
    with pytest.raises(ValueError, match="dentro de"):
        pc.exportar_coleta([], "../fora.xlsx", raiz=tmp_path)
    assert not (tmp_path.parent / "fora.xlsx").exists()


class _FakeRetriever:
    def __init__(self):
        self.docs = {"d1": _doc(1)}

    def fetch(self, ids, completo=True):
        return {i: self.docs[i] for i in ids}


class _StorePares:
    def __init__(self):
        self.chamadas = []

    def adicionar_pares(self, tese_id, canais):
        self.chamadas.append((tese_id, canais))
        return [Par(uuid.uuid4(), tese_id, next(iter(canais)), ["hibrido"])]


def test_primeiro_resultado_pede_os_50_do_query_e_grava_o_par(monkeypatch):
    from query.search import pipeline

    chamadas = []

    def buscar(estrutura, **kw):
        chamadas.append(kw)
        return [SimpleNamespace(id="d1"), SimpleNamespace(id="d2")]

    monkeypatch.setattr(pipeline, "buscar", buscar)
    tese, store, deps = _tese("texto"), _StorePares(), SimpleNamespace(hybrid="h", retriever=_FakeRetriever())
    par, doc = pc.primeiro_resultado(tese, store, deps)
    assert chamadas == [{"hybrid": "h", "retriever": deps.retriever, "n_resultados": pipeline.N_RESULTADOS_TRIAGEM}]
    assert store.chamadas == [(tese.id, {"d1": ["hibrido"]})]
    assert par.documento_id == "d1" and doc.id_documento == "d1"


def test_primeiro_resultado_sem_resultado_falha(monkeypatch):
    from query.search import pipeline

    monkeypatch.setattr(pipeline, "buscar", lambda estrutura, **kw: [])
    with pytest.raises(ValueError, match="não devolveu nada"):
        pc.primeiro_resultado(_tese("texto"), _StorePares(), SimpleNamespace(hybrid=None, retriever=_FakeRetriever()))


def test_cli_metricas_imprime_e_grava_json(planilha, monkeypatch, tmp_path, capsys):
    import json

    from avaliacao import contexto

    caminho, store = planilha
    _responder(caminho, {0: 3, 1: 1}, {0: "fortalece"})
    monkeypatch.setattr(contexto, "carregar_store", lambda: store)
    monkeypatch.setattr(pc, "ROOT", tmp_path)
    pc.main(["metricas", str(caminho), "--json", "saida/p1.json"])
    r = json.loads((tmp_path / "saida" / "p1.json").read_text(encoding="utf-8"))
    assert r["n"] == 2 and r["p1"] == 0.5 and set(r["por_origem"]) == {"advogado", "sintetica"}
    out = capsys.readouterr().out
    assert "todas" in out and "advogado" in out and "P@1=0.500" in out


def test_cli_metricas_recusa_json_fora_do_projeto(planilha, monkeypatch, tmp_path):
    from avaliacao import contexto

    caminho, store = planilha
    _responder(caminho, {0: 3})
    monkeypatch.setattr(contexto, "carregar_store", lambda: store)
    monkeypatch.setattr(pc, "ROOT", tmp_path)
    with pytest.raises(ValueError, match="dentro de"):
        pc.main(["metricas", str(caminho), "--json", "../fora.json"])


def test_cli_sinteticas(monkeypatch, capsys):
    from avaliacao import contexto
    from query.enrichment import query_enrichment

    store = _FakeStore([])
    monkeypatch.setattr(contexto, "carregar_store", lambda: store)
    monkeypatch.setattr(query_enrichment, "QueryEnricher", _FakeEnricher)
    pc.main(["sinteticas"])
    assert "0 sintética(s) criada(s)" in capsys.readouterr().out


def test_cli_exportar_grava_uma_linha_por_tese(monkeypatch, tmp_path, capsys):
    from avaliacao import contexto

    real = _tese("texto da real")
    store = _FakeStore([real])
    par = Par(uuid.uuid4(), real.id, "d1", ["hibrido"])
    monkeypatch.setattr(contexto, "carregar_dependencias", lambda: SimpleNamespace(store=store))
    monkeypatch.setattr(pc, "primeiro_resultado", lambda tese, st, deps: (par, _doc(1)))
    monkeypatch.setattr(pc, "ROOT", tmp_path)
    pc.main(["exportar", "--saida", "eval/coleta.xlsx"])
    ws = openpyxl.load_workbook(tmp_path / "eval" / "coleta.xlsx")[pj.ABA_COLETA]
    assert ws.cell(2, 3).value == "texto da real"
    assert "1 linhas" in capsys.readouterr().out


def test_cli_exportar_recusa_saida_fora_antes_de_buscar(monkeypatch, tmp_path):
    from avaliacao import contexto

    def nao_chame():
        raise AssertionError("carregou as dependências antes de validar a saída")

    monkeypatch.setattr(contexto, "carregar_dependencias", nao_chame)
    monkeypatch.setattr(pc, "ROOT", tmp_path)
    with pytest.raises(ValueError, match="dentro de"):
        pc.main(["exportar", "--saida", "../fora.xlsx"])
