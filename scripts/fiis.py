"""Fundos imobiliários (FIIs): informes da CVM, proventos e IFIX da B3, documentos do Fundos.NET e cidades dos imóveis.

Saídas (data/fii/):
- fiis.json.gz: por CNPJ, cadastro, série mensal do informe (cotas, cotistas, patrimônio, valor patrimonial da cota, DY do mês,
  composição do ativo), imóveis do último informe trimestral (com a cidade, nunca o endereço), setores dos inquilinos,
  resultado e rendimentos declarados por trimestre e a carteira de papel.
- proventos.json: rendimentos e amortizações da B3, acumulando o histórico (a B3 só devolve os ~12 meses mais recentes).
- ifix.json: carteira do IFIX.  - docs.json: últimos documentos do Fundos.NET.
- cvm_mensal_<ano>.json.gz: cache do informe mensal (anos fechados são baixados uma vez).
Uso: python scripts/fiis.py
"""
from __future__ import annotations

import base64
import csv
import datetime as dt
import io
import json
import math
import re
import statistics
import time
import unicodedata
import zipfile
from concurrent.futures import ThreadPoolExecutor

from comum import DADOS, baixa, grava_json, le_json, log
from proventos import IBOV

PASTA = DADOS / "fii"
CVM = "https://dados.cvm.gov.br/dados/FII/DOC/{tipo}/DADOS/{arq}_fii_{ano}.zip"
FUNDOS = "https://sistemaswebb3-listados.b3.com.br/fundsProxy/fundsCall/GetListedSupplementFunds/{}"
FNET = ("https://fnet.bmfbovespa.com.br/fnet/publico/pesquisarGerenciadorDocumentosDados?d=0&s=0&l=30"
        "&o%5B0%5D%5BdataEntrega%5D=desc&cnpjFundo={}")
LIQ_MIN = 20_000          # R$ por dia (mediana dos últimos 60 pregões) para ter página
ANO_INI = 2016
HOJE = dt.date.today()


def b64(d) -> str:
    return base64.b64encode(json.dumps(d, separators=(",", ":")).encode()).decode()


def num(v):
    try:
        return float(str(v).replace(",", ".")) if v not in (None, "") else None
    except ValueError:
        return None


def csvs(conteudo: bytes) -> dict:
    """{nome do arquivo sem ano: [linhas como dict]} de um zip da CVM."""
    z = zipfile.ZipFile(io.BytesIO(conteudo))
    out = {}
    for n in z.namelist():
        chave = re.sub(r"^inf_\w+?_fii_|_\d{4}\.csv$", "", n)
        out[chave] = list(csv.DictReader(io.StringIO(z.open(n).read().decode("latin-1")), delimiter=";"))
    return out


def g(linha: dict, *nomes):
    for n in nomes:
        if n in linha and linha[n] not in (None, ""):
            return linha[n]
    return None


# ---------------------------------------------------------------- liquidez e tickers
def negociados() -> tuple[dict, dict]:
    """{isin: [tickers]} e {ticker: volume mediano} dos FIIs negociados nos últimos 60 pregões.
    FII é BDI 12; no BDI 14 (fundos em geral: ETF, FIP, Fiagro...) entram só os que a B3 chama de "FII ..." (ex.: FII que virou
    Fiagro, como o BTRA11) e os listados à mão em fii_correcoes.json."""
    ativos = le_json(DADOS / "precos" / "ativos.json", {}) or {}
    manual = {k for k in (le_json(DADOS / "manuais" / "fii_correcoes.json", {}) or {}) if not k.startswith("_")}

    def e_fii(tk):
        a = ativos.get(tk) or {}
        return a.get("bdi") == "12" or (a.get("bdi") == "14" and ((a.get("nome") or "").startswith("FII ") or tk in manual))
    series = {}
    for ano in (HOJE.year - 1, HOJE.year):
        for tk, ls in (le_json(DADOS / "precos" / f"{ano}.json.gz", {}) or {}).items():
            if e_fii(tk):
                series.setdefault(tk, []).extend(ls)
    datas = sorted({l[0] for v in series.values() for l in v[-80:]})[-60:]
    vol, por_isin = {}, {}
    for tk, ls in series.items():
        if not datas or not (ativos[tk].get("especie") or "").startswith("CI"):
            continue   # só cotas (CI); recibos e direitos de subscrição ficam de fora
        v = {l[0]: l[5] for l in ls if l[0] >= datas[0]}
        if v:
            vol[tk] = statistics.median([v.get(d, 0.0) for d in datas])
            por_isin.setdefault(ativos[tk]["isin"], []).append(tk)
    return por_isin, vol


# ---------------------------------------------------------------- CVM: informe mensal
MENSAL_COLS = ["cotas", "cotistas", "ativo", "pl", "vp_cota", "tx_adm", "dy_mes", "rent_mes",
               "imoveis", "cri", "lci", "fii", "caixa", "investido", "rend_distribuir",
               # passivo (alavancagem): imóveis comprados a prazo, CRI emitido com os aluguéis do fundo e o passivo total
               "obr_imoveis", "obr_securitizacao", "passivo"]


def mensal(ano: int) -> dict:
    """{cnpj: {"cad": {...}, "m": {"AAAA-MM": [MENSAL_COLS]}}} dos fundos negociados em bolsa."""
    arq = PASTA / f"cvm_mensal_{ano}.json.gz"
    if arq.exists() and ano < HOJE.year - 1:
        d = le_json(arq, {})
        # cache de antes das colunas novas (passivo): baixa o ano de novo uma vez
        if all(len(l) >= len(MENSAL_COLS) for f in d.values() for l in f.get("m", {}).values()):
            return d
    fs = csvs(baixa(CVM.format(tipo="INF_MENSAL", arq="inf_mensal", ano=ano), timeout=300))
    out = {}
    ger = fs.get("geral", [])
    for r in ger:
        cnpj = g(r, "CNPJ_Fundo_Classe", "CNPJ_Fundo")
        if not cnpj or g(r, "Mercado_Negociacao_Bolsa") not in ("S", "Sim"):
            continue
        mes = (g(r, "Data_Referencia") or "")[:7]
        f = out.setdefault(cnpj, {"cad": {}, "m": {}, "_v": {}})
        ver = int(g(r, "Versao") or 1)
        if mes >= f["cad"].get("_mes", "") :
            f["cad"] = {"_mes": mes, "nome": g(r, "Nome_Fundo_Classe", "Nome_Fundo"), "isin": g(r, "Codigo_ISIN"),
                        "segmento": g(r, "Segmento_Atuacao"), "mandato": g(r, "Mandato"), "gestao": g(r, "Tipo_Gestao"),
                        "publico": g(r, "Publico_Alvo"), "inicio": g(r, "Data_Funcionamento"), "exercicio": g(r, "Encerramento_Exercicio_Social"),
                        "admin": g(r, "Nome_Administrador"), "site": g(r, "Site"), "prazo": g(r, "Prazo_Duracao")}
        f["_v"][mes] = max(f["_v"].get(mes, 0), ver)
    for nome, campos in (("complemento", {"cotas": ("Cotas_Emitidas",), "cotistas": ("Total_Numero_Cotistas",), "ativo": ("Valor_Ativo",),
                                          "pl": ("Patrimonio_Liquido",), "vp_cota": ("Valor_Patrimonial_Cotas",),
                                          "tx_adm": ("Percentual_Despesas_Taxa_Administracao",), "dy_mes": ("Percentual_Dividend_Yield_Mes",),
                                          "rent_mes": ("Percentual_Rentabilidade_Efetiva_Mes",)}),
                         ("ativo_passivo", {"imoveis": ("Direitos_Bens_Imoveis",), "cri": ("CRI", "CRI_CRA"), "lci": ("LCI", "LCI_LCA"),
                                            "fii": ("FII",), "caixa": ("Total_Necessidades_Liquidez",), "investido": ("Total_Investido",),
                                            "rend_distribuir": ("Rendimentos_Distribuir",),
                                            "obr_imoveis": ("Obrigacoes_Aquisicao_Imoveis",),
                                            "obr_securitizacao": ("Obrigacoes_Securitizacao_Recebiveis",),
                                            "passivo": ("Total_Passivo",)})):
        for r in fs.get(nome, []):
            cnpj = g(r, "CNPJ_Fundo_Classe", "CNPJ_Fundo")
            if cnpj not in out:
                continue
            mes = (g(r, "Data_Referencia") or "")[:7]
            if int(g(r, "Versao") or 1) < out[cnpj]["_v"].get(mes, 1):
                continue   # vale a última versão entregue
            lin = out[cnpj]["m"].setdefault(mes, [None] * len(MENSAL_COLS))
            for k, cols in campos.items():
                if k in ("cri", "lci"):
                    v = sum(num(r.get(c)) or 0 for c in cols)
                else:
                    v = num(g(r, *cols))
                lin[MENSAL_COLS.index(k)] = v
    for f in out.values():
        f.pop("_v", None)
        f["cad"].pop("_mes", None)
    grava_json(arq, out, gz=True)
    return out


# ---------------------------------------------------------------- CVM: informe trimestral
UFS = {"AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"}
NOMES_UF = {"acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM", "bahia": "BA", "ceara": "CE", "distrito federal": "DF",
            "espirito santo": "ES", "goias": "GO", "maranhao": "MA", "mato grosso do sul": "MS", "mato grosso": "MT", "minas gerais": "MG",
            "para": "PA", "paraiba": "PB", "parana": "PR", "pernambuco": "PE", "piaui": "PI", "rio de janeiro": "RJ",
            "rio grande do norte": "RN", "rio grande do sul": "RS", "rondonia": "RO", "roraima": "RR", "santa catarina": "SC",
            "sao paulo": "SP", "sergipe": "SE", "tocantins": "TO"}


def sem_acento(t: str) -> str:
    return unicodedata.normalize("NFD", t or "").encode("ascii", "ignore").decode().lower()


class Cidades:
    """Acha a cidade (e as coordenadas do centro da cidade, IBGE) num endereço escrito à mão."""

    def __init__(self):
        self.por_uf = {}
        self.todas = []
        with open(DADOS / "manuais" / "municipios.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                n = sem_acento(r["nome"])
                item = (n, r["nome"], r["uf"], float(r["lat"]), float(r["lon"]))
                self.por_uf.setdefault(r["uf"], []).append(item)
                self.todas.append(item)
        for v in self.por_uf.values():
            v.sort(key=lambda x: -len(x[0]))
        self.todas.sort(key=lambda x: -len(x[0]))
        cont = {}
        for x in self.todas:
            cont[x[0]] = cont.get(x[0], 0) + 1
        self.unicos = {x[0]: x for x in self.todas if cont[x[0]] == 1 and len(x[0]) >= 6}

    RUA = {"rua", "r", "av", "avenida", "rodovia", "rod", "estrada", "est", "alameda", "al", "praca", "travessa", "tv", "via", "marginal",
           "bairro", "jardim", "jd", "vila", "parque", "pq", "residencial", "condominio", "loteamento", "distrito", "shopping", "edificio",
           "torre", "centro", "galpao"}

    def _ocorre(self, n, t):
        """Posição da última ocorrência do nome como cidade (não como nome de rua, bairro ou prédio), ou -1."""
        pos = -1
        for m in re.finditer(f" {re.escape(n)} ", t):
            antes = t[:m.start()].split()[-1:] or [""]
            if antes[0] not in self.RUA:
                pos = m.start()
        return pos

    def acha(self, endereco: str):
        t = " " + re.sub(r"[^a-z0-9]+", " ", sem_acento(endereco)) + " "
        ufs = [u for u in re.findall(r"(?:[-/,]\s*|\s)([A-Z]{2})(?=\s*(?:[-,.;/)]|\d{5}|$|\s+CEP|\s+Brasil))", endereco or "") if u in UFS]
        for nome, sig in NOMES_UF.items():
            if f" {nome} " in t:
                ufs.append(sig)
        estado = {v: k for k, v in NOMES_UF.items()}
        for uf in reversed(ufs):   # a UF costuma vir no fim do endereço
            achou = [(self._ocorre(x[0], t), x) for x in self.por_uf.get(uf, []) if f" {x[0]} " in t]
            achou = [a for a in achou if a[0] >= 0]
            if len(achou) > 1:   # "Cajamar, São Paulo": São Paulo aí é o estado, não a cidade
                achou = [a for a in achou if a[1][0] != estado.get(uf)] or achou
            if achou:
                _, (n, nome, u, lat, lon) = max(achou, key=lambda a: (a[0], len(a[1][0])))
                return nome, u, lat, lon
        if ufs:
            return None
        # sem UF: só nome de cidade que não se repete no país, na segunda metade do texto e fora de nome de rua
        melhor = None
        for n, x in self.unicos.items():
            if f" {n} " in t:
                p = self._ocorre(n, t)
                if p >= len(t) * 0.4 and (not melhor or p > melhor[0]):
                    melhor = (p, x)
        return (melhor[1][1], melhor[1][2], melhor[1][3], melhor[1][4]) if melhor else None


def trimestral(cidades: Cidades, alvo: set) -> dict:
    """Último informe trimestral de cada fundo do alvo: imóveis, inquilinos, carteira de papel; e resultado por trimestre."""
    out = {}
    for ano in (HOJE.year - 1, HOJE.year):
        try:
            fs = csvs(baixa(CVM.format(tipo="INF_TRIMESTRAL", arq="inf_trimestral", ano=ano), timeout=300))
        except Exception as e:  # noqa: BLE001
            log(f"  trimestral {ano}: {e}")
            continue
        ultimo = {}
        for r in fs.get("geral", []):
            c = g(r, "CNPJ_Fundo_Classe", "CNPJ_Fundo")
            if c in alvo:
                d = g(r, "Data_Referencia") or ""
                ultimo[c] = max(ultimo.get(c, ""), d)
        for r in fs.get("resultado_contabil_financeiro", []):
            c = g(r, "CNPJ_Fundo_Classe", "CNPJ_Fundo")
            if c in alvo:
                out.setdefault(c, {}).setdefault("resultado", {})[g(r, "Data_Referencia")] = [
                    num(g(r, "Resultado_Trimestral_Liquido_Financeiro")), num(g(r, "Rendimentos_Declarados")), num(g(r, "Lucro_Contabil"))]
        imov, inq, ativos, setores_im = {}, {}, {}, {}
        for r in fs.get("imovel", []):
            c = g(r, "CNPJ_Fundo_Classe", "CNPJ_Fundo")
            if c not in ultimo or g(r, "Data_Referencia") != ultimo[c]:
                continue
            cid = cidades.acha(g(r, "Endereco") or "") or cidades.acha(g(r, "Nome_Imovel") or "")
            imov.setdefault(c, []).append({
                "nome": (g(r, "Nome_Imovel") or "").strip()[:80], "classe": g(r, "Classe"),
                "cidade": cid[0] if cid else None, "uf": cid[1] if cid else None, "lat": cid[2] if cid else None, "lon": cid[3] if cid else None,
                "area": num(g(r, "Area")), "vacancia": num(g(r, "Percentual_Vacancia")), "inadimplencia": num(g(r, "Percentual_Inadimplencia")),
                "receitas": num(g(r, "Percentual_Receitas_FII")), "investido": num(g(r, "Percentual_Imovel_Total_Investido")),
                "obs": re.sub(r"\s+", " ", g(r, "Outras_Caracteristicas_Relevantes") or "").strip()[:240]})
        for r in fs.get("imovel_renda_acabado_inquilino", []):
            c = g(r, "CNPJ_Fundo_Classe", "CNPJ_Fundo")
            if c not in ultimo or g(r, "Data_Referencia") != ultimo[c]:
                continue
            s = (g(r, "Setor_Atuacao") or "Não informado").strip().capitalize()
            inq.setdefault(c, {})
            inq[c][s] = inq[c].get(s, 0) + (num(g(r, "Percentual_Receitas_FII")) or 0)
            k = (c, (g(r, "Nome_Imovel") or "").strip()[:80])   # setor dos inquilinos de cada imóvel (a CVM não traz o nome do locatário)
            setores_im.setdefault(k, {})
            setores_im[k][s] = setores_im[k].get(s, 0) + (num(g(r, "Percentual_Receita_Imovel")) or 0)
        for r in fs.get("ativo", []):
            c = g(r, "CNPJ_Fundo_Classe", "CNPJ_Fundo")
            if c not in ultimo or g(r, "Data_Referencia") != ultimo[c]:
                continue
            t = (g(r, "Tipo") or "Outros").strip()
            ativos.setdefault(c, {})
            ativos[c][t] = ativos[c].get(t, 0) + (num(g(r, "Valor")) or 0)
        for c, lst in imov.items():
            for i in lst:
                st = setores_im.get((c, i["nome"]))
                if st:
                    i["setores"] = sorted(([k, round(v, 4)] for k, v in st.items() if v), key=lambda kv: -kv[1])[:5]
        for c, d in ultimo.items():
            o = out.setdefault(c, {})
            if d >= o.get("data", ""):
                o.update({"data": d, "imoveis": imov.get(c, []), "inquilinos": inq.get(c, {}), "ativos": ativos.get(c, {})})
    return out


# ---------------------------------------------------------------- B3
def proventos_fundo(cod: str) -> dict:
    d = json.loads(baixa(FUNDOS.format(b64({"cnpj": "0", "identifierFund": cod, "typeFund": 7})), tentativas=3, timeout=60))
    din = [{"isin": x.get("isinCode") or x.get("assetIssued"), "tipo": (x.get("label") or "").strip(), "com": x.get("lastDatePrior"),
            "pagamento": x.get("paymentDate"), "valor": x.get("rate"), "aprovado": x.get("approvedOn"), "ref": x.get("relatedTo")}
           for x in d.get("cashDividends") or []]
    aco = [{"isin": x.get("isinCode") or x.get("assetIssued"), "tipo": (x.get("label") or "").strip(), "com": x.get("lastDatePrior"),
            "fator": x.get("factor"), "aprovado": x.get("approvedOn")} for x in d.get("stockDividends") or []]
    return {"dinheiro": din, "acoes": aco, "acoes_totais": d.get("quantity"), "nome_pregao": d.get("fund"), "atualizado": HOJE.isoformat()}


def ifix() -> dict:
    ativos, pg = {}, 1
    while True:
        d = json.loads(baixa(IBOV.format(b64({"language": "pt-br", "pageNumber": pg, "pageSize": 120, "index": "IFIX", "segment": "1"})), timeout=60))
        for x in d.get("results") or []:
            ativos[x["cod"].strip()] = float(str(x.get("part") or "0").replace(".", "").replace(",", "."))
        if pg >= int((d.get("page") or {}).get("totalPages") or 1):
            break
        pg += 1
    return {"data": (d.get("header") or {}).get("date"), "ativos": ativos}


FNET_REND = ("https://fnet.bmfbovespa.com.br/fnet/publico/pesquisarGerenciadorDocumentosDados?d=0&s={s}&l=200"
             "&o%5B0%5D%5BdataEntrega%5D=desc&cnpjFundo={c}&idCategoriaDocumento=14&idTipoDocumento=41")
FNET_DOC = "https://fnet.bmfbovespa.com.br/fnet/publico/downloadDocumento?id={}"


def avisos_rendimento(cnpj: str) -> list:
    """Ids ativos dos avisos estruturados "Rendimentos e Amortizações" do fundo no Fundos.NET (todos, desde ~2016)."""
    ids, s = [], 0
    while True:
        d = json.loads(baixa(FNET_REND.format(s=s, c=re.sub(r"\D", "", cnpj)), headers={"X-Requested-With": "XMLHttpRequest"}, timeout=60))
        lote = d.get("data") or []
        ids += [x["id"] for x in lote if x.get("situacaoDocumento", "A") == "A"]
        s += len(lote)
        if not lote or s >= int(d.get("recordsTotal") or 0):
            return ids


def le_aviso(xml: str) -> list:
    """[[isin, ticker, tipo, data-com, pagamento, valor por cota]] de um aviso (há dois modelos de XML, antigo e novo)."""
    import xml.etree.ElementTree as ET
    raiz = ET.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    t = lambda el, *n: next(((el.findtext(x) or "").strip() for x in n if (el.findtext(x) or "").strip()), "")
    isin0 = t(raiz.find("DadosGerais"), "CodISINCota") if raiz.find("DadosGerais") is not None else ""
    tk0 = t(raiz.find("DadosGerais"), "CodNegociacaoCota") if raiz.find("DadosGerais") is not None else ""
    out = []

    def pega(el, isin, tk):
        for tipo, tag in (("RENDIMENTO", "Rendimento"), ("AMORTIZACAO", "Amortizacao")):
            for r in el.findall(tag):
                v = num(t(r, "ValorProvento", "ValorProventoCota"))
                db = t(r, "DataBase")
                if v and db:
                    out.append([isin, tk, tipo, db[:10], t(r, "DataPagamento")[:10] or None, v])
    inf = raiz.find("InformeRendimentos")
    if inf is None:
        return out
    provs = inf.findall("Provento")
    if provs:
        for p in provs:
            pega(p, t(p, "CodISIN"), t(p, "CodNegociacao"))
    else:
        pega(inf, isin0, tk0)
    return out


def rendimentos_fnet(alvo: dict, maximo: int) -> int:
    """Atualiza data/fii/rendimentos.json com os avisos novos (no máximo `maximo` downloads por rodada; o resto fica para a próxima)."""
    arq = PASTA / "rendimentos.json.gz"
    dados = le_json(arq, {}) or {}
    pend = []
    for c in sorted(alvo):
        try:
            time.sleep(0.15)
            ids = avisos_rendimento(c)
        except Exception as e:  # noqa: BLE001
            log(f"  avisos {c}: {e}")
            continue
        f = dados.setdefault(c, {"ativos": [], "docs": {}})
        f["ativos"] = ids
        pend += [(c, i) for i in ids if str(i) not in f["docs"]]
    log(f"avisos de rendimento: {sum(len(v['docs']) for v in dados.values())} já lidos, {len(pend)} novos")

    def baixa_um(ci):
        c, i = ci
        time.sleep(0.1)
        try:
            b = baixa(FNET_DOC.format(i), timeout=60)
            try:
                xml = base64.b64decode(b).decode("utf-8")
            except Exception:  # noqa: BLE001
                xml = b.decode("utf-8", "ignore") if isinstance(b, bytes) else b
            return c, i, le_aviso(xml)
        except Exception as e:  # noqa: BLE001
            return c, i, e
    import os
    limite = time.time() + 60 * float(os.environ.get("FII_REND_MINUTOS", "35"))   # tempo máximo; o resto fica para a próxima rodada
    feitos = erros = 0
    fila = pend[:maximo]
    with ThreadPoolExecutor(4) as ex:
        for k in range(0, len(fila), 400):   # grava a cada lote, para não perder o que já foi lido
            if time.time() > limite:
                break
            for c, i, r in ex.map(baixa_um, fila[k:k + 400]):
                if isinstance(r, Exception):
                    erros += 1
                    continue
                dados[c]["docs"][str(i)] = r
                feitos += 1
            grava_json(arq, dados, gz=True)
    grava_json(arq, dados, gz=True)
    pend = pend[feitos + erros:] if feitos + erros else pend
    maximo = 0
    log(f"avisos de rendimento: {feitos} lidos agora, {erros} erros, {len(pend)} para as próximas rodadas")
    return feitos


def documentos(cnpj: str) -> list:
    d = json.loads(baixa(FNET.format(re.sub(r"\D", "", cnpj)), headers={"X-Requested-With": "XMLHttpRequest"}, timeout=60))
    out = []
    for x in d.get("data") or []:
        cat = (x.get("categoriaDocumento") or "").strip()
        tipo = (x.get("tipoDocumento") or "").strip()
        if cat == "Informes Periódicos" and "Estruturado" in tipo:
            continue   # informes que já usamos pela CVM
        out.append([(x.get("dataEntrega") or "")[:10], cat, tipo, (x.get("dataReferencia") or ""), x.get("id")])
    return out


# ---------------------------------------------------------------- proventos e documentos (também na rodada de hora em hora)
def proventos_b3(cods: list) -> int:
    """Atualiza data/fii/proventos.json com os proventos da B3 dos fundos (códigos de 4 letras), acumulando o histórico."""
    prov = le_json(PASTA / "proventos.json", {}) or {}

    def um(cod):
        time.sleep(0.25)
        try:
            return cod, proventos_fundo(cod)
        except Exception as e:  # noqa: BLE001
            return cod, e
    erros = 0
    with ThreadPoolExecutor(4) as ex:
        for cod, r in ex.map(um, cods):
            if isinstance(r, Exception):
                erros += 1
                continue
            velho = (prov.get(cod) or {}).get("dinheiro", [])
            chave = lambda x: (x.get("isin"), x.get("com"), x.get("valor"), x.get("tipo"))
            vistos = {chave(x) for x in r["dinheiro"]}
            r["dinheiro"] += [x for x in velho if chave(x) not in vistos]
            prov[cod] = r
    grava_json(PASTA / "proventos.json", dict(sorted(prov.items())))
    log(f"proventos B3: {len(cods) - erros} fundos, {erros} erros")
    return erros


def documentos_fnet(fundos: dict) -> int:
    """Atualiza data/fii/docs.json com a lista de documentos do Fundos.NET de cada fundo com página."""
    docs = le_json(PASTA / "docs.json", {}) or {}

    def doc(c):
        time.sleep(0.2)
        try:
            return c, documentos(c)
        except Exception as e:  # noqa: BLE001
            return c, e
    erros = 0
    with ThreadPoolExecutor(4) as ex:
        for c, r in ex.map(doc, sorted(fundos)):
            if isinstance(r, Exception):
                erros += 1
            else:
                docs[c] = r
    grava_json(PASTA / "docs.json", {c: v for c, v in sorted(docs.items()) if c in fundos})
    log(f"Fundos.NET: {len(fundos) - erros} fundos, {erros} erros")
    return erros


def rapido() -> int:
    """Rodada de hora em hora: só proventos (B3) e documentos (Fundos.NET) dos fundos que já têm página (lista do último fiis.json.gz)."""
    fundos = (le_json(PASTA / "fiis.json.gz", {}) or {}).get("fundos") or {}
    if not fundos:
        log("FIIs (rápido): sem data/fii/fiis.json.gz; nada a fazer")
        return 1
    e1 = proventos_b3(sorted({t[:4] for f in fundos.values() for t in f["tickers"]}))
    e2 = documentos_fnet(fundos)
    return 1 if e1 + e2 >= len(fundos) else 0


# ---------------------------------------------------------------- principal
def main() -> int:
    PASTA.mkdir(parents=True, exist_ok=True)
    por_isin, vol = negociados()
    liq = {isin: sorted(tks, key=lambda t: -vol[t]) for isin, tks in por_isin.items() if vol[max(tks, key=lambda t: vol[t])] >= LIQ_MIN}
    log(f"FIIs negociados: {len(vol)} cotas; com liquidez ≥ R$ {LIQ_MIN:,.0f}/dia: {len(liq)}")

    # informe mensal (todos os anos), juntando por CNPJ
    fundos = {}
    for ano in range(ANO_INI, HOJE.year + 1):
        try:
            m = mensal(ano)
        except Exception as e:  # noqa: BLE001
            log(f"  mensal {ano}: {e}")
            continue
        for c, f in m.items():
            x = fundos.setdefault(c, {"cad": {}, "m": {}})
            if f["cad"]:
                x["cad"] = f["cad"]
            x["m"].update(f["m"])
    # liga ISIN da cota negociada ao CNPJ. Às vezes dois fundos informam o mesmo ISIN (um por engano):
    # vale o que informou nos últimos 6 meses e cujo valor patrimonial por cota é compatível com a cotação.
    recente = (HOJE - dt.timedelta(days=200)).isoformat()[:7]
    isin_cnpjs = {}
    for c, f in fundos.items():
        i = (f["cad"].get("isin") or "").strip()
        if i:
            isin_cnpjs.setdefault(i, []).append(c)
    ultimo_preco = {}
    for tk, ls in (le_json(DADOS / "precos" / f"{HOJE.year}.json.gz", {}) or {}).items():
        if ls:
            ultimo_preco[tk] = ls[-1][4]

    def vp(c):
        for _, lin in sorted(fundos[c]["m"].items(), reverse=True):
            v = lin[MENSAL_COLS.index("vp_cota")]
            if v:
                return v
        return None

    def escolhe(cands, tk):
        if not cands:
            return None
        p = ultimo_preco.get(tk)
        if len(cands) == 1:
            return cands[0]

        def nota(c):
            ok = bool(p and vp(c) and vp(c) > 0 and 0.2 <= p / vp(c) <= 5)
            return (not ok, max(fundos[c]["m"] or [""]) < recente, abs(math.log(p / vp(c))) if p and vp(c) and vp(c) > 0 else 99)
        return min(cands, key=nota)
    isin_cnpj = {i: cs[0] for i, cs in isin_cnpjs.items()}
    manual = {k: v for k, v in (le_json(DADOS / "manuais" / "fii_correcoes.json", {}) or {}).items() if not k.startswith("_")}
    out, sem, estranhos, sem_informe = {}, [], [], []
    for isin, tks in liq.items():
        c = (manual.get(tks[0]) or {}).get("cnpj") or escolhe(isin_cnpjs.get(isin, []), tks[0])
        if not c:   # ISIN do informe diferente do negociado (ex.: nova classe de cota): o mesmo código de 4 letras
            cand = sorted({v for k, cs in isin_cnpjs.items() if k[2:6] == isin[2:6] for v in cs})
            c = escolhe(cand, tks[0]) if cand else None
        if c and c not in fundos:   # CNPJ certo (corrigido à mão), mas sem informe mensal na CVM: página só com cotação e proventos
            mc = manual.get(tks[0]) or {}
            out[c] = {"nome": mc.get("nome") or tks[0], "isin": isin, "tickers": tks, "liq": round(vol[tks[0]]), "colunas": MENSAL_COLS,
                      "mensal": {}, "sem_informe": True, **{k: v for k, v in mc.items() if k not in ("cnpj", "nome")}}
            sem_informe.append(tks[0])
            continue
        if c and ultimo_preco.get(tks[0]) and vp(c) and not 0.2 <= ultimo_preco[tks[0]] / vp(c) <= 5:
            estranhos.append(f"{tks[0]} (P/VP {ultimo_preco[tks[0]] / vp(c):.2f}, {fundos[c]['cad'].get('nome', '')[:30]})")
        if not c:
            sem.append(tks[0])
            continue
        f = fundos[c]
        cad = dict(f["cad"])
        cad.update({k: v for k, v in (manual.get(tks[0]) or {}).items() if k != "cnpj"})
        out[c] = {**cad, "tickers": tks, "liq": round(vol[tks[0]]), "colunas": MENSAL_COLS,
                  "mensal": dict(sorted((k, v) for k, v in f["m"].items() if k >= f"{ANO_INI}-01"))}
    if estranhos:
        log(f"  ATENÇÃO: P/VP fora de 0,2 a 5 (fundo errado ou valor patrimonial informado errado?): {'; '.join(estranhos)}")
    if sem_informe:
        log(f"  Sem informe mensal na CVM (página só com cotação, proventos e documentos): {', '.join(sorted(sem_informe))}")
    if sem:
        log(f"  ATENÇÃO: FIIs negociados sem informe na CVM pelo ISIN: {', '.join(sorted(sem))} (corrigir em data/manuais/fii_correcoes.json)")

    # Fiagros e FI-Infra (BDI 14): mesmo formato, com o campo "classe"
    try:
        import fiagro_infra
        outros = fiagro_infra.coletar(LIQ_MIN)
        for c, f in outros.items():
            if c not in out:
                out[c] = f
        log(f"Fiagros e FI-Infra com página: {sum(1 for f in outros.values() if f['classe'] == 'fiagro')} Fiagros, "
            f"{sum(1 for f in outros.values() if f['classe'] == 'infra')} FI-Infra")
    except Exception as e:  # noqa: BLE001
        log(f"  Fiagro/FI-Infra: {e}")

    # informe trimestral (só FIIs)
    tri = trimestral(Cidades(), {c for c, f in out.items() if f.get("classe", "fii") == "fii"})
    sem_cid = 0
    for c, t in tri.items():
        if c in out:
            out[c]["trimestral"] = t
            sem_cid += sum(1 for i in t.get("imoveis", []) if not i["cidade"])
    n_imov = sum(len(t.get("imoveis", [])) for t in tri.values())
    log(f"informe trimestral: {len(tri)} fundos, {n_imov} imóveis ({n_imov - sem_cid} com cidade achada)")

    # proventos (B3), acumulando o histórico
    proventos_b3(sorted({tks[0][:4] for tks in liq.values()} | {t[:4] for f in out.values() for t in f["tickers"]}))

    try:
        ix = ifix()
        if len(ix["ativos"]) > 50:
            grava_json(PASTA / "ifix.json", ix)
        log(f"IFIX: {len(ix['ativos'])} fundos na carteira de {ix['data']}")
    except Exception as e:  # noqa: BLE001
        log(f"IFIX: {e}")

    documentos_fnet(out)

    import os
    rendimentos_fnet(out, int(os.environ.get("FII_REND_MAX", "4000")))

    grava_json(PASTA / "fiis.json.gz", {"atualizado": HOJE.isoformat(), "liq_min": LIQ_MIN, "fundos": dict(sorted(out.items()))}, gz=True)
    log(f"FIIs com página: {len(out)}")
    return 0


if __name__ == "__main__":
    import sys
    raise SystemExit(rapido() if "--rapido" in sys.argv[1:] else main())
