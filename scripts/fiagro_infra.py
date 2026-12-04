"""Fiagros e FI-Infra negociados na B3 (código BDI 14, fora dos que a B3 chama de "FII ...").

Entram no mesmo arquivo dos FIIs (data/fii/fiis.json.gz), com o campo "classe" ("fiagro" ou "infra") e o informe mensal
no mesmo formato de colunas (MENSAL_COLS), para que as páginas usem as mesmas contas de DY, P/VP e rendimentos.

- Fiagro: informe mensal próprio da CVM (dados abertos, desde maio/2025), ligado à cota negociada pelo ISIN
  (o código de 4 letras do ISIN; a CVM às vezes informa o ISIN de uma classe nova) e conferido pela quantidade de cotas.
- FI-Infra: são fundos financeiros (FIF), sem ISIN nos dados da CVM. O fundo certo é achado pela quantidade de cotas:
  patrimônio ÷ valor da cota no informe diário da CVM = cotas emitidas que a B3 informa para o código. O histórico
  mensal (último dia de cada mês do informe diário) fica guardado em data/fii/infra_mensal.json.gz.
Correções à mão (cnpj, classe, segmento, nome) em data/manuais/fundos_outros.json.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import statistics
import time
import unicodedata
import zipfile

from comum import DADOS, baixa, grava_json, le_json, log
from fiis import FUNDOS, MENSAL_COLS, PASTA, b64, num

FIAGRO = "https://dados.cvm.gov.br/dados/FIAGRO/DOC/INF_MENSAL/DADOS/inf_mensal_fiagro_{am}.zip"
DIARIO = "https://dados.cvm.gov.br/dados/FI/DOC/INF_DIARIO/DADOS/inf_diario_fi_{am}.zip"
CADASTRO = "https://dados.cvm.gov.br/dados/FI/CAD/DADOS/registro_fundo_classe.zip"
FIAGRO_INI = "2025-05"
INFRA_INI = "2025-01"
HOJE = dt.date.today()


def sem_acento(t: str) -> str:
    return unicodedata.normalize("NFD", t or "").encode("ascii", "ignore").decode().upper()


def so_num(c: str) -> str:
    return re.sub(r"\D", "", c or "")


def fmt_cnpj(c: str) -> str:
    c = so_num(c).zfill(14)
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}"


def meses(ini: str) -> list:
    out, y, m = [], int(ini[:4]), int(ini[5:7])
    while (y, m) <= (HOJE.year, HOJE.month):
        out.append(f"{y}{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def classe_pelo_nome(nome: str) -> str | None:
    n = sem_acento(nome)
    if n.startswith("FII "):
        return None   # a B3 chama de FII: entra pelo robô dos FIIs
    if re.match(r"FIAGRO\b|FI AGRO\b", n):
        return "fiagro"
    if n.startswith("FIP"):
        return None   # FIP-IE: outro tipo de fundo (participações), fica para depois
    if re.search(r"INFRA|INFR\b|\bIE\b|^FIC\b|^FIRF\b|^FI\b|^SPARTA\b|^SUNO FIC", n):
        return "infra"
    return None


def candidatos(liq_min: float, manual: dict) -> dict:
    """{ticker: {"classe", "isin", "nome", "vol"}} das cotas do BDI 14 com liquidez (mediana de 60 pregões) ≥ liq_min."""
    ativos = le_json(DADOS / "precos" / "ativos.json", {}) or {}
    series = {}
    for ano in (HOJE.year - 1, HOJE.year):
        for tk, ls in (le_json(DADOS / "precos" / f"{ano}.json.gz", {}) or {}).items():
            a = ativos.get(tk) or {}
            if a.get("bdi") == "14" and (a.get("especie") or "").startswith("CI"):
                series.setdefault(tk, []).extend(ls)
    datas = sorted({l[0] for v in series.values() for l in v[-80:]})[-60:]
    out = {}
    for tk, ls in series.items():
        a = ativos[tk]
        if (manual.get(tk) or {}).get("ignorar"):
            continue
        cl = (manual.get(tk) or {}).get("classe") or classe_pelo_nome(a.get("nome") or "")
        if not cl or not datas:
            continue
        v = sorted(l[5] for l in ls if l[0] >= datas[0])
        vol = statistics.median(v) if v else 0
        if vol >= liq_min:
            out[tk] = {"classe": cl, "isin": a.get("isin") or "", "nome": a.get("nome") or tk, "vol": vol, "preco": ls[-1][4]}
    return out


def quantidade_b3(cod: str) -> float | None:
    """Cotas emitidas que a B3 informa para o fundo (código de 4 letras)."""
    try:
        d = json.loads(baixa(FUNDOS.format(b64({"cnpj": "0", "identifierFund": cod, "typeFund": 7})), tentativas=3, timeout=60))
        q = str(d.get("quantity") or "").replace(".", "").replace(",", ".")
        return float(q) if q else None
    except Exception as e:  # noqa: BLE001
        log(f"  quantidade {cod}: {e}")
        return None


def zip_csv(conteudo: bytes, contem: str = "") -> list:
    z = zipfile.ZipFile(io.BytesIO(conteudo))
    nome = next(n for n in z.namelist() if contem in n)
    return list(csv.DictReader(io.StringIO(z.read(nome).decode("latin-1")), delimiter=";"))


# ---------------------------------------------------------------- Fiagro
def fiagro_mensal() -> dict:
    """{cnpj: {"cad": {...}, "m": {"AAAA-MM": [MENSAL_COLS]}}} de todos os informes mensais de Fiagro desde maio/2025."""
    arq = PASTA / "fiagro_mensal.json.gz"
    cache = le_json(arq, {}) or {}
    lidos = set(cache.get("_lidos", []))
    fundos = cache.get("fundos", {})
    for am in meses(FIAGRO_INI):
        recente = am >= (HOJE - dt.timedelta(days=150)).strftime("%Y%m")   # a CVM reapresenta informes dos últimos meses
        if am in lidos and not recente:
            continue
        try:
            rows = zip_csv(baixa(FIAGRO.format(am=am), timeout=120), "fiagro_" + am)
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, FileNotFoundError):
                log(f"  fiagro {am}: {e}")
            continue
        versao = {}
        for r in rows:
            c = so_num(r.get("CNPJ_Classe"))
            mes = (r.get("Data_Referencia") or "")[:7]
            ver = int(r.get("Versao") or 1)
            if not c or not mes or ver < versao.get((c, mes), 0):
                continue
            versao[(c, mes)] = ver
            pc = lambda k: (num(r.get(k)) or 0) / 100 if r.get(k) not in (None, "") else None   # noqa: E731 (a CVM informa em %)
            tx = None
            if r.get("Percentual_Despesas_Taxa_Administracao") not in (None, "") or r.get("Percentual_Despesas_Taxa_Gestao") not in (None, ""):
                tx = (pc("Percentual_Despesas_Taxa_Administracao") or 0) + (pc("Percentual_Despesas_Taxa_Gestao") or 0)
            v = {"cotas": num(r.get("Cotas_Emitidas")), "cotistas": num(r.get("Numero_Cotistas")), "ativo": num(r.get("Valor_Ativo")),
                 "pl": num(r.get("Patrimonio_Liquido")), "vp_cota": num(r.get("Valor_Patrimonial_Cotas")), "tx_adm": tx,
                 "dy_mes": pc("Dividend_Yield_Mes"), "rent_mes": pc("Rentabilidade_Efetiva_Mes"), "imoveis": num(r.get("Imoveis_Rurais")),
                 "caixa": num(r.get("Total_Necessidades_Liquidez")), "investido": num(r.get("Total_Investido"))}
            f = fundos.setdefault(c, {"cad": {}, "m": {}})
            f["m"][mes] = [v.get(k) for k in MENSAL_COLS]
            if mes >= f["cad"].get("_mes", ""):
                f["cad"] = {"_mes": mes, "nome": r.get("Nome_Classe"), "isin": r.get("Codigo_ISIN"), "admin": r.get("Nome_Administrador"),
                            "gestor": r.get("Nome_Gestor"), "publico": r.get("Publico_Alvo"), "inicio": r.get("Data_Registro"),
                            "prazo": r.get("Prazo_Duracao"), "site": r.get("Site"), "exercicio": r.get("Encerramento_Exercicio_Social")}
        lidos.add(am)
    grava_json(arq, {"_lidos": sorted(lidos), "fundos": fundos}, gz=True)
    return fundos


def segmento_fiagro(f: dict) -> str:
    n = sem_acento(f["cad"].get("nome") or "")
    ult = next((dict(zip(MENSAL_COLS, l)) for _, l in sorted(f["m"].items(), reverse=True) if l), {})
    im, inv = ult.get("imoveis") or 0, ult.get("investido") or 0
    if inv and im / inv >= 0.5:
        return "Terras agrícolas"
    if "PARTICIPA" in n or re.search(r"\bFIP\b", n):
        return "Participações (FIP)"
    return "Crédito do agro (CRA)"


# ---------------------------------------------------------------- FI-Infra
def diario(am: str) -> dict:
    """{cnpj: (data, cota, patrimônio, cotistas, ativo total)} do último dia de cada fundo no informe diário do mês."""
    out = {}
    z = zipfile.ZipFile(io.BytesIO(baixa(DIARIO.format(am=am), timeout=300)))
    with z.open(z.namelist()[0]) as fb:
        for r in csv.DictReader(io.TextIOWrapper(fb, encoding="latin-1"), delimiter=";"):
            if r.get("ID_SUBCLASSE"):
                continue
            c = so_num(r.get("CNPJ_FUNDO_CLASSE") or r.get("CNPJ_FUNDO"))
            d = r.get("DT_COMPTC") or ""
            if c and (c not in out or d >= out[c][0]):
                out[c] = (d, num(r.get("VL_QUOTA")), num(r.get("VL_PATRIM_LIQ")), num(r.get("NR_COTST")), num(r.get("VL_TOTAL")))
    return out


def cadastro() -> dict:
    """{cnpj da classe: {...}} do cadastro de fundos da CVM (nome, gestor, administrador, indicador de desempenho)."""
    c = baixa(CADASTRO, timeout=300)
    fu = {r["ID_Registro_Fundo"]: r for r in zip_csv(c, "registro_fundo.csv")}
    out = {}
    for r in zip_csv(c, "registro_classe.csv"):
        f = fu.get(r.get("ID_Registro_Fundo")) or {}
        out[so_num(r.get("CNPJ_Classe"))] = {"nome": r.get("Denominacao_Social"), "gestor": f.get("Gestor"), "admin": f.get("Administrador"),
                                             "publico": r.get("Publico_Alvo"), "inicio": r.get("Data_Inicio") or r.get("Data_Registro"),
                                             "indicador": r.get("Indicador_Desempenho"), "anbima": r.get("Classificacao_Anbima"),
                                             "situacao": r.get("Situacao"), "condominio": r.get("Forma_Condominio")}
    return out


def segmento_infra(cad: dict) -> str:
    ind = sem_acento((cad.get("indicador") or "") + " " + (cad.get("nome") or ""))
    if re.search(r"\bCDI\b|\bDI\b", ind):
        return "Debêntures incentivadas (CDI)"
    if re.search(r"IPCA|NTN|IMA-B|IMAB|INFLA", ind):
        return "Debêntures incentivadas (IPCA)"
    return "Debêntures incentivadas"


def infra(cands: dict, manual: dict) -> dict:
    """{cnpj: {"cad", "m", "tickers"}} dos FI-Infra, com o CNPJ achado pela quantidade de cotas."""
    arq = PASTA / "infra_mensal.json.gz"
    cache = le_json(arq, {}) or {}
    mapa = dict(cache.get("mapa", {}))   # ticker -> cnpj (guardado: se a B3 falhar num dia, vale o de antes)
    tks = sorted(t for t, x in cands.items() if x["classe"] == "infra")
    if not tks:
        return {}
    # último mês com informe diário
    ult, am = None, None
    for am in reversed(meses((HOJE - dt.timedelta(days=70)).strftime("%Y-%m"))):
        try:
            ult = diario(am)
            break
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, FileNotFoundError):
                log(f"  informe diário {am}: {e}")
    if not ult:
        log("  FI-Infra: sem informe diário da CVM nesta rodada; fica o que já estava guardado")
        return {}
    try:
        cad = cadastro()
    except Exception as e:  # noqa: BLE001
        log(f"  cadastro CVM: {e}")
        cad = {}
    if not cad:
        cad = cache.get("cad", {})
    # só fundos de infraestrutura (pelo nome no cadastro), com cotistas e cota compatível com a cotação
    infra_nome = lambda c: bool(re.search(r"INFRA|INCENTIV|12\.?431|DEBENT", sem_acento((cad.get(c) or {}).get("nome") or "")))   # noqa: E731
    cotas = {c: v[2] / v[1] for c, v in ult.items() if v[1] and v[2] and v[1] > 0 and (v[3] or 0) >= 100 and infra_nome(c)}
    achados, sem, dif = 0, [], {}
    for tk in tks:
        corr = so_num((manual.get(tk) or {}).get("cnpj"))
        if corr:
            mapa[tk] = corr
            continue
        time.sleep(0.2)
        q = quantidade_b3(tk[:4])
        if not q:
            if tk not in mapa:
                sem.append(tk)
            continue
        p = cands[tk].get("preco")
        cand = [c for c, n in cotas.items() if abs(n / q - 1) < 0.02 and (not p or 0.6 <= p / ult[c][1] <= 1.6)]
        if cand:   # a quantidade da B3 pode estar um pouco defasada (emissão recente): vale a mais próxima
            mapa[tk] = min(cand, key=lambda c: abs(cotas[c] / q - 1))
            dif[tk] = abs(cotas[mapa[tk]] / q - 1)
            achados += 1
        else:   # não bate mais com nenhum fundo: sai (melhor sem página do que com o fundo errado)
            mapa.pop(tk, None)
            sem.append(tk)
    # um fundo para um código: se dois códigos caíram no mesmo fundo, fica o de quantidade mais próxima
    por_c = {}
    for tk, c in list(mapa.items()):
        por_c.setdefault(c, []).append(tk)
    for c, ts in por_c.items():
        if len(ts) > 1:
            fica = min(ts, key=lambda t: dif.get(t, 0 if so_num((manual.get(t) or {}).get("cnpj")) else 1))
            for t in ts:
                if t != fica and not so_num((manual.get(t) or {}).get("cnpj")):
                    mapa.pop(t)
                    sem.append(t)
    for tk in tks:
        if tk in mapa and mapa[tk] in ult:
            v = ult[mapa[tk]]
            log(f"    {tk} -> {fmt_cnpj(mapa[tk])} cotas {dif.get(tk, 0) * 100:.2f}% P/VP {cands[tk]['preco'] / v[1]:.2f} cotistas {v[3]:.0f} {((cad.get(mapa[tk]) or {}).get('nome') or '')[:60]}")
    if sem:
        log(f"  FI-Infra sem fundo achado pela quantidade de cotas (corrigir em data/manuais/fundos_outros.json): {', '.join(sem)}")
    cnpjs = set(mapa.values())
    # histórico mensal: último dia de cada mês; refaz tudo se entrou fundo novo, senão só os dois últimos meses
    hist = cache.get("m", {})
    lidos = set(cache.get("_lidos", []))
    if not cnpjs <= set(cache.get("cnpjs", [])):
        lidos = set()
    for a in meses(INFRA_INI):
        if a in lidos and a < (HOJE - dt.timedelta(days=45)).strftime("%Y%m"):
            continue
        try:
            d = ult if a == am else diario(a)
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, FileNotFoundError):
                log(f"  informe diário {a}: {e}")
            continue
        for c in cnpjs:
            if c in d:
                dd, q, pl, cot, tot = d[c]
                v = {"cotas": pl / q if q else None, "cotistas": cot, "ativo": tot, "pl": pl, "vp_cota": q}
                hist.setdefault(c, {})[f"{a[:4]}-{a[4:]}"] = [v.get(k) for k in MENSAL_COLS]
        lidos.add(a)
    cad = {c: cad[c] for c in cnpjs if c in cad} or cache.get("cad", {})
    grava_json(arq, {"mapa": mapa, "cnpjs": sorted(cnpjs), "_lidos": sorted(lidos), "m": {c: hist[c] for c in cnpjs if c in hist}, "cad": cad}, gz=True)
    out = {}
    for tk, c in mapa.items():
        if tk not in cands:
            continue
        x = out.setdefault(c, {"cad": cad.get(c) or {}, "m": hist.get(c, {}), "tickers": []})
        x["tickers"].append(tk)
    log(f"FI-Infra: {len(out)} fundos ({achados} achados hoje pela quantidade de cotas)")
    return out


# ---------------------------------------------------------------- tudo
def coletar(liq_min: float) -> dict:
    """{cnpj: registro no formato de fiis.json.gz} dos Fiagros e FI-Infra com liquidez."""
    manual = {k: v for k, v in (le_json(DADOS / "manuais" / "fundos_outros.json", {}) or {}).items() if not k.startswith("_")}
    cands = candidatos(liq_min, manual)
    log(f"Fiagro e FI-Infra negociados com liquidez: {sum(1 for x in cands.values() if x['classe'] == 'fiagro')} Fiagros, "
        f"{sum(1 for x in cands.values() if x['classe'] == 'infra')} FI-Infra")
    out = {}
    # Fiagro
    try:
        fg = fiagro_mensal()
    except Exception as e:  # noqa: BLE001
        log(f"  informe mensal Fiagro: {e}")
        fg = {}
    por_cod = {}
    for c, f in fg.items():
        i = (f["cad"].get("isin") or "").strip()
        if len(i) >= 6:
            por_cod.setdefault(i[2:6], []).append(c)
    sem = []
    for tk, x in sorted(cands.items()):
        if x["classe"] != "fiagro":
            continue
        corr = manual.get(tk) or {}
        c = so_num(corr.get("cnpj"))
        if not c:
            cs = por_cod.get(x["isin"][2:6], [])
            c = max(cs, key=lambda k: max(fg[k]["m"] or [""])) if cs else None
        if not c or c not in fg:
            sem.append(tk)
            continue
        f = fg[c]
        r = out.setdefault(c, {"classe": "fiagro", "cad": f["cad"], "m": f["m"], "tickers": []})
        r["tickers"].append(tk)
        r["segmento"] = corr.get("segmento") or segmento_fiagro(f)
    if sem:
        log(f"  Fiagros sem informe mensal achado pelo ISIN (corrigir em data/manuais/fundos_outros.json): {', '.join(sem)}")
    # FI-Infra
    try:
        for c, f in infra(cands, manual).items():
            tk0 = f["tickers"][0]
            out[c] = {"classe": "infra", **f, "segmento": (manual.get(tk0) or {}).get("segmento") or segmento_infra(f["cad"])}
    except Exception as e:  # noqa: BLE001
        log(f"  FI-Infra: {e}")
    # formato de fiis.json.gz
    final = {}
    for c, r in out.items():
        tks = sorted(r["tickers"], key=lambda t: -cands[t]["vol"])
        cad = {k: v for k, v in (r.get("cad") or {}).items() if not k.startswith("_")}
        corr = manual.get(tks[0]) or {}
        final[fmt_cnpj(c)] = {**cad, "nome": corr.get("nome") or cad.get("nome") or cands[tks[0]]["nome"], "isin": cands[tks[0]]["isin"],
                              "classe": r["classe"], "segmento": r.get("segmento"), "tickers": tks, "liq": round(cands[tks[0]]["vol"]),
                              "colunas": MENSAL_COLS, "mensal": dict(sorted(r.get("m", {}).items()))}
    return final
