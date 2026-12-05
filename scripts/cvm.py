"""Dados abertos da CVM: cadastro, tickers, balanços (ITR/DFP), documentos (IPE) e acionistas (FRE).

Saídas em data/:
  empresas.json      {cnpj: {cd_cvm, nome, nome_social, setor, situacao, tickers: [{ticker, classe, segmento}]}}
  balancos.json.gz   {cnpj: {"fin": bool, "q": {fim_do_trimestre: {conta: valor em R$}}, "bal": {data: {...}}, "acoes": {data: {...}}}}
  documentos.json.gz {cnpj: [[data_entrega, categoria, tipo, especie, assunto, link], ...]}   (fatos relevantes, comunicados, avisos)
  acionistas.json    {cnpj: {"data", "lista": [{nome, tipo, doc, on, pn, total, controlador}]}}
Uso: python scripts/cvm.py
"""
from __future__ import annotations

import datetime as dt
import re
from collections import defaultdict

from comum import CVM, DADOS, baixa, csv_do_zip, grava_json, le_json, log, nomes_zip, num

HOJE = dt.date.today()
ANO_INI_BALANCO = 2015
CATEGORIAS_DOC = {"Fato Relevante", "Comunicado ao Mercado", "Aviso aos Acionistas"}


# ---------------------------------------------------------------- cadastro e tickers
def empresas() -> dict:
    import csv
    import io
    cad = {}
    txt = baixa(f"{CVM}/CAD/DADOS/cad_cia_aberta.csv").decode("latin-1")
    for r in csv.DictReader(io.StringIO(txt), delimiter=";"):
        if r["SIT"] != "ATIVO":
            continue
        cad[r["CNPJ_CIA"]] = {"cd_cvm": r["CD_CVM"], "nome": (r["DENOM_COMERC"] or r["DENOM_SOCIAL"]).strip(),
                              "nome_social": r["DENOM_SOCIAL"].strip(), "setor": r["SETOR_ATIV"].strip(), "situacao": r["SIT_EMISSOR"].strip(),
                              "tickers": []}
    vistos = {}
    for ano in (HOJE.year, HOJE.year - 1):
        try:
            z = baixa(f"{CVM}/DOC/FCA/DADOS/fca_cia_aberta_{ano}.zip")
        except FileNotFoundError:
            continue
        melhor = {}
        for r in csv_do_zip(z, f"fca_cia_aberta_valor_mobiliario_{ano}.csv"):
            chave = (r["Data_Referencia"], int(r["Versao"] or 0))
            if chave > melhor.get(r["CNPJ_Companhia"], ("", -1)):
                melhor[r["CNPJ_Companhia"]] = chave
        for r in csv_do_zip(z, f"fca_cia_aberta_valor_mobiliario_{ano}.csv"):
            cnpj, tk = r["CNPJ_Companhia"], r["Codigo_Negociacao"].strip().upper()
            if (r["Data_Referencia"], int(r["Versao"] or 0)) != melhor[cnpj] or cnpj not in cad or not tk:
                continue
            if r["Mercado"] != "Bolsa" or r["Data_Fim_Negociacao"] or r["Valor_Mobiliario"] not in ("Ações Ordinárias", "Ações Preferenciais", "Units"):
                continue
            if tk in vistos:
                continue
            vistos[tk] = cnpj
            classe = {"Ações Ordinárias": "ON", "Ações Preferenciais": "PN", "Units": "UNIT"}[r["Valor_Mobiliario"]]
            cad[cnpj]["tickers"].append({"ticker": tk, "classe": classe, "segmento": r["Segmento"].strip()})
        # ficha: o que a empresa declara fazer, fundação, tipo de controle e site (FCA, versão mais recente)
        try:
            ult = {}
            for r in csv_do_zip(z, f"fca_cia_aberta_geral_{ano}.csv"):
                chave = (r.get("Data_Referencia", ""), int(r.get("Versao") or 0))
                if r["CNPJ_Companhia"] in cad and chave > ult.get(r["CNPJ_Companhia"], (("", -1), None))[0]:
                    ult[r["CNPJ_Companhia"]] = (chave, r)
            for cnpj, (_, r) in ult.items():
                if "ficha" in cad[cnpj]:
                    continue
                cad[cnpj]["ficha"] = {"atividade": (r.get("Descricao_Atividade") or "").strip(),
                                      "fundacao": (r.get("Data_Constituicao") or "")[:4],
                                      "controle": (r.get("Especie_Controle_Acionario") or "").strip(),
                                      "site": (r.get("Pagina_Web") or "").strip(),
                                      "pais": (r.get("Pais_Origem") or "").strip()}
            tipos = set()
            for r in csv_do_zip(z, f"fca_cia_aberta_endereco_{ano}.csv"):
                tipos.add(r.get("Tipo_Endereco") or "")
                cnpj = r.get("CNPJ_Companhia")
                tipo = (r.get("Tipo_Endereco") or "").lower()
                if cnpj in cad and "ficha" in cad[cnpj] and "sede" in tipo and not cad[cnpj]["ficha"].get("sede"):
                    mun, uf = (r.get("Cidade") or r.get("Municipio") or "").strip(), (r.get("Sigla_UF") or "").strip()
                    if mun:
                        cad[cnpj]["ficha"]["sede"] = f"{mun.title()}{' (' + uf + ')' if uf else ''}"
            log(f"  FCA {ano}: tipos de endereço {sorted(tipos)[:6]}")
        except Exception as e:   # a ficha é um extra: se o formato mudar, segue sem ela
            log(f"  ficha da FCA {ano}: {e}")
    # correções manuais: empresas que preencheram errado o código de negociação no FCA
    corr = {k: v for k, v in (le_json(DADOS / "manuais" / "tickers_corrigidos.json", {}) or {}).items() if not k.startswith("_")}
    for cnpj, tks in corr.items():
        if cnpj not in cad:
            log(f"  correção de ticker: CNPJ {cnpj} não está ativo no cadastro")
            continue
        if isinstance(tks, dict):
            if tks.get("nome"):
                cad[cnpj]["nome"] = tks["nome"]
            tks = tks.get("tickers", [])
        for tk in tks:
            if tk in vistos and vistos[tk] != cnpj:
                continue
            if any(t["ticker"] == tk for t in cad[cnpj]["tickers"]):
                continue
            vistos[tk] = cnpj
            classe = "UNIT" if tk.endswith("11") else "ON" if tk.endswith("3") else "PN"
            cad[cnpj]["tickers"].append({"ticker": tk, "classe": classe, "segmento": ""})
    # outras classes negociadas com o mesmo código de 4 letras (ex.: o FCA só lista a unit KLBN11; KLBN3 e KLBN4 também negociam)
    ativos, vol = negociadas()
    raiz_de = defaultdict(set)
    for tk, cnpj in vistos.items():
        if PADRAO_TK.match(tk):
            raiz_de[tk[:4]].add(cnpj)
    extras = []
    for tk in sorted(vol):
        donos = raiz_de.get(tk[:4], set())
        if tk in vistos or len(donos) != 1:
            continue
        cnpj = next(iter(donos))
        vistos[tk] = cnpj
        cad[cnpj]["tickers"].append({"ticker": tk, "classe": classe_b3(tk, ativos), "segmento": ""})
        extras.append(tk)
    if extras:
        log(f"  classes incluídas pelo código de negociação: {', '.join(extras)}")
    out = {c: e for c, e in cad.items() if e["tickers"]}
    log(f"empresas com ações na bolsa: {len(out)} ({len(vistos)} tickers)")
    # alerta: ação do Ibovespa ou ação líquida sem empresa no cadastro (código errado no FCA, ticker novo, estreia...)
    ib = (le_json(DADOS / "ibovespa.json", {}) or {}).get("ativos", {})
    sem = sorted(t for t in ib if t not in vistos)
    if sem:
        log(f"  ATENÇÃO: ações do Ibovespa sem empresa: {', '.join(sem)} (incluir em data/manuais/tickers_corrigidos.json)")
    liq = sorted((t for t, v in vol.items() if v >= LIQUIDEZ_ALERTA and t not in vistos and t not in ib), key=lambda t: -vol[t])
    if liq:
        log("  ATENÇÃO: ações líquidas sem empresa: " + ", ".join(f"{t} ({ativos[t]['nome']}, R$ {vol[t] / 1e6:.1f} mi/dia)" for t in liq)
            + " (incluir em data/manuais/tickers_corrigidos.json)")
    return out


PADRAO_TK = re.compile(r"^[A-Z]{4}(3|4|5|6|7|8|11)$")
LIQUIDEZ_ALERTA = 1_000_000   # R$ por dia (mediana dos últimos 60 pregões)


def classe_b3(tk: str, ativos: dict) -> str:
    esp = (ativos.get(tk, {}).get("especie") or "").upper()
    if esp.startswith("UNT") or tk.endswith("11"):
        return "UNIT"
    return "ON" if esp.startswith("ON") or tk.endswith("3") else "PN"


def negociadas() -> tuple[dict, dict]:
    """Ações à vista (ON, PN e units; sem BDRs, ETFs e índices) negociadas nos últimos 60 pregões
    e a mediana do volume financeiro diário de cada uma (dias sem negócio contam como zero)."""
    import statistics
    ativos = le_json(DADOS / "precos" / "ativos.json", {}) or {}
    series = {}
    for ano in (HOJE.year - 1, HOJE.year):
        for tk, linhas in (le_json(DADOS / "precos" / f"{ano}.json.gz", {}) or {}).items():
            series.setdefault(tk, []).extend(linhas)
    datas = sorted({l[0] for v in series.values() for l in v[-80:]})[-60:]
    if not datas:
        return ativos, {}
    vol = {}
    for tk, linhas in series.items():
        a = ativos.get(tk, {})
        esp = (a.get("especie") or "").upper()
        if a.get("bdi") != "02" or not PADRAO_TK.match(tk) or not esp[:2] in ("ON", "PN", "UN"):
            continue
        v = {l[0]: l[5] for l in linhas if l[0] >= datas[0]}
        if v:
            vol[tk] = statistics.median([v.get(d, 0.0) for d in datas])
    return ativos, vol


# ---------------------------------------------------------------- balanços
def _conta_lucro(linhas):
    """(código do lucro do período, código do lucro atribuído à controladora) pela descrição."""
    lucro = atrib = None
    for cod, ds in linhas:
        d = ds.lower()
        if cod.count(".") == 1 and "lucro" in d and ("período" in d or "periodo" in d or "exercício" in d):
            lucro = lucro or cod
    if lucro:
        for cod, ds in linhas:
            if cod.startswith(lucro + ".") and "controladora" in ds.lower():
                atrib = atrib or cod
    return lucro, atrib


def extrai(doc: str, ano: int, anual: bool, alvo: set) -> dict | None:
    """Extrai de um zip ITR/DFP: acumulados de DRE e D&A, saldos de balanço, ações e tipo (financeira ou não)."""
    try:
        z = baixa(f"{CVM}/DOC/{doc}/DADOS/{doc.lower()}_cia_aberta_{ano}.zip", timeout=600)
    except FileNotFoundError:
        return None
    acum, saldos, acoes, fin = defaultdict(dict), defaultdict(dict), {}, {}
    pagos = {}
    pre = f"{doc.lower()}_cia_aberta_"
    nomes = nomes_zip(z)

    def ultimas_versoes(nome):
        cons, versao = {}, {}
        if nome not in nomes:
            return cons
        for r in csv_do_zip(z, nome):
            if r["CNPJ_CIA"] not in alvo or r["ORDEM_EXERC"] != "ÚLTIMO":
                continue
            k = (r["CNPJ_CIA"], r["DT_REFER"])
            v = int(r["VERSAO"] or 0)
            if v < versao.get(k, -1):
                continue
            if v > versao.get(k, -1):
                versao[k] = v
                cons[k] = []
            cons[k].append(r)
        return cons

    # Bancos que entregam o consolidado à CVM no modelo geral (IFRS, lucro na conta 3.11 "...Consolidado...")
    # divulgam ao mercado o lucro contábil em BR GAAP, que bate com a demonstração individual.
    # Por isso, para financeiras, guardamos também o lucro e o PL do individual (lucro_ind, pl_ind).
    ind_pref = set()
    for dem in ("DRE", "BPP"):
        for (cnpj, dref), rows in ultimas_versoes(f"{pre}{dem}_ind_{ano}.csv").items():
            mult = 1000.0 if rows[0]["ESCALA_MOEDA"].upper() == "MIL" else 1.0
            if dem == "DRE":
                d301 = next((r["DS_CONTA"] for r in rows if r["CD_CONTA"] == "3.01"), "")
                if d301.lower().startswith("receita de venda"):
                    continue
                grupos = defaultdict(list)
                for r in rows:
                    grupos[(r["DT_INI_EXERC"], r["DT_FIM_EXERC"])].append(r)
                for (ini, fim), rr in grupos.items():
                    lucro, _ = _conta_lucro([(r["CD_CONTA"], r["DS_CONTA"]) for r in rr])
                    if lucro:
                        val = {r["CD_CONTA"]: num(r["VL_CONTA"]) for r in rr}
                        acum[f"{cnpj}|{ini}|{fim}"]["lucro_ind"] = (val.get(lucro) or 0) * mult
            else:
                val = {r["CD_CONTA"]: (num(r["VL_CONTA"]) or 0) * mult for r in rows}
                ds = {r["CD_CONTA"]: r["DS_CONTA"].lower() for r in rows}
                pl = next((c for c in val if c.count(".") == 1 and ds[c].startswith("patrimônio líquido")), None)
                if pl:
                    saldos[f"{cnpj}|{dref}"]["pl_ind"] = val[pl]

    for dem in ("DRE", "BPA", "BPP", "DFC_MI"):
        por = {}
        for esc in ("con", "ind"):
            for k, rows in ultimas_versoes(f"{pre}{dem}_{esc}_{ano}.csv").items():
                por.setdefault(k, rows)   # consolidado primeiro; individual só se não houver consolidado
                if dem == "DRE" and esc == "con" and any(
                        r["CD_CONTA"] == "3.11" and "consolidado" in r["DS_CONTA"].lower() for r in rows):
                    d301 = next((r["DS_CONTA"] for r in rows if r["CD_CONTA"] == "3.01"), "")
                    if not d301.lower().startswith("receita de venda"):
                        ind_pref.add(k[0])
        for (cnpj, dref), rows in por.items():
            mult = 1000.0 if rows[0]["ESCALA_MOEDA"].upper() == "MIL" else 1.0
            if dem in ("DRE", "DFC_MI"):
                grupos = defaultdict(list)
                for r in rows:
                    grupos[(r["DT_INI_EXERC"], r["DT_FIM_EXERC"])].append(r)
                if dem == "DRE":
                    d301 = next((r["DS_CONTA"] for r in rows if r["CD_CONTA"] == "3.01"), "")
                    fin[cnpj] = not d301.lower().startswith("receita de venda")
                for (ini, fim), rr in grupos.items():
                    reg = acum[f"{cnpj}|{ini}|{fim}"]
                    if dem == "DRE":
                        lucro, atrib = _conta_lucro([(r["CD_CONTA"], r["DS_CONTA"]) for r in rr])
                        val = {r["CD_CONTA"]: num(r["VL_CONTA"]) for r in rr}
                        reg["receita"] = (val.get("3.01") or 0) * mult
                        if not fin[cnpj]:
                            reg["ebit"] = (val.get("3.05") or 0) * mult
                            reg["bruto"] = (val.get("3.03") or 0) * mult
                        if lucro:
                            reg["lucro"] = (val.get(lucro) or 0) * mult
                            reg["lucro_ctrl"] = ((val.get(atrib) if atrib else None) or val.get(lucro) or 0) * mult
                    else:
                        # dividendos e JCP pagos aos acionistas da empresa no período (caixa; sem os pagos a não controladores)
                        pago = 0.0
                        for r in rr:
                            if (r["CD_CONTA"].startswith("6.03.") and r["CD_CONTA"].count(".") == 2
                                    and re.search(r"dividend|juros s(obre|/) ?(o )?(capital|cap)|\bjcp\b", r["DS_CONTA"], re.I)
                                    and not re.search(r"n[ãa]o cont|recebid", r["DS_CONTA"], re.I)):
                                v = num(r["VL_CONTA"]) or 0
                                pago += -v if v < 0 else 0
                        reg["pago"] = pago * mult
                        if anual and 360 <= (dt.date.fromisoformat(fim) - dt.date.fromisoformat(ini)).days <= 370:
                            pagos[f"{cnpj}|{fim[:4]}"] = round(pago * mult)
                        reg["da"] = mult * sum(abs(num(r["VL_CONTA"]) or 0) for r in rr if r["CD_CONTA"].startswith("6.01.01.")
                                               and re.search(r"deprecia|amortiza|exaust", r["DS_CONTA"], re.I)
                                               and not re.search(r"custo.{0,20}(capta|transa)|ágio|agio|juros|arrendamento financeiro", r["DS_CONTA"], re.I))
            else:
                reg = saldos[f"{cnpj}|{dref}"]
                val = {r["CD_CONTA"]: (num(r["VL_CONTA"]) or 0) * mult for r in rows}
                ds = {r["CD_CONTA"]: r["DS_CONTA"].lower() for r in rows}
                if dem == "BPA":
                    reg["ativo"] = val.get("1", 0)
                    reg["caixa"] = val.get("1.01.01", 0) + val.get("1.01.02", 0)
                else:
                    pl = next((c for c in val if c.count(".") == 1 and ds[c].startswith("patrimônio líquido")), None)
                    if pl:
                        reg["pl"] = val[pl]
                        nc = next((c for c in val if c.startswith(pl + ".") and "não controladores" in ds[c]), None)
                        reg["pl_ctrl"] = val[pl] - (val.get(nc, 0) if nc else 0)
                    reg["divida"] = val.get("2.01.04", 0) + val.get("2.02.01", 0)
    # DVA (só DFP): dividendos e JCP que a empresa destinou do lucro do exercício ("remuneração de capitais próprios").
    # É o critério do payout que as empresas divulgam: proventos referentes ao lucro do ano, não pela data-com.
    dva = {}
    if anual:
        por = {}
        for esc in ("con", "ind"):
            for k, rows in ultimas_versoes(f"{pre}DVA_{esc}_{ano}.csv").items():
                por.setdefault(k, rows)
        for (cnpj, dref), rows in por.items():
            mult = 1000.0 if rows[0]["ESCALA_MOEDA"].upper() == "MIL" else 1.0
            grupos = defaultdict(list)
            for r in rows:
                grupos[(r["DT_INI_EXERC"], r["DT_FIM_EXERC"])].append(r)
            for (ini, fim), rr in grupos.items():
                d0, d1 = dt.date.fromisoformat(ini), dt.date.fromisoformat(fim)
                if not 360 <= (d1 - d0).days <= 370:
                    continue
                pais = [r["CD_CONTA"] for r in rr if re.search(r"remunera[çc][ãa]o (de|do|dos) capita(l|is) pr[óo]pri", r["DS_CONTA"], re.I)]
                if not pais:
                    continue
                jcp = div = 0.0
                for r in rr:
                    cd, ds = r["CD_CONTA"], r["DS_CONTA"]
                    if not any(cd.startswith(pa + ".") and cd.count(".") == pa.count(".") + 1 for pa in pais):
                        continue
                    if re.search(r"n[ãa]o controlador|retid|reten", ds, re.I):
                        continue
                    v = abs(num(r["VL_CONTA"]) or 0) * mult
                    if re.search(r"juros sobre (o )?capital", ds, re.I) and not re.search(r"dividend", ds, re.I):
                        jcp += v
                    elif re.search(r"dividend|juros sobre", ds, re.I):
                        div += v
                dva[f"{cnpj}|{fim[:4]}"] = {"jcp": round(jcp), "div": round(div)}
    nome_cc = f"{pre}composicao_capital_{ano}.csv"
    if nome_cc in nomes:
        for r in csv_do_zip(z, nome_cc):
            if r["CNPJ_CIA"] in alvo:
                acoes[f"{r['CNPJ_CIA']}|{r['DT_REFER']}"] = {
                    "on": num(r["QT_ACAO_ORDIN_CAP_INTEGR"]) or 0, "pn": num(r["QT_ACAO_PREF_CAP_INTEGR"]) or 0,
                    "on_tes": num(r["QT_ACAO_ORDIN_TESOURO"]) or 0, "pn_tes": num(r["QT_ACAO_PREF_TESOURO"]) or 0}
    return {"acum": dict(acum), "saldos": dict(saldos), "acoes": acoes, "fin": fin, "ind": sorted(ind_pref), "dva": dva, "pagos": pagos}


def balancos(emp: dict) -> dict:
    """Valores trimestrais (DRE e D&A, por diferença do acumulado no exercício) e saldos de balanço, de ITR e DFP.
    Anos fechados há mais de um ano ficam guardados em data/cache/ e não são baixados de novo."""
    alvo = set(emp)
    acum, saldos, acoes, fin, ultimo_itr, dva = {}, {}, {}, {}, {}, {}
    for ano in range(ANO_INI_BALANCO, HOJE.year + 1):
        for doc, anual in (("DFP", True), ("ITR", False)):
            cache = DADOS / "cache" / f"{doc.lower()}_{ano}.json.gz"
            parte = le_json(cache) if ano < HOJE.year - 1 else None
            if parte is not None and anual and "pagos" not in parte:   # cache de antes da DVA/dividendos pagos: extrai de novo
                parte = None
            if parte is None:
                parte = extrai(doc, ano, anual, alvo)
                if parte is None:
                    log(f"  {doc} {ano}: não publicado")
                    continue
                if ano < HOJE.year - 1:
                    grava_json(cache, parte, gz=True)
                log(f"  {doc} {ano}: baixado")
            for k, v in parte["acum"].items():
                acum.setdefault(k, {}).update(v)
            for k, v in parte["saldos"].items():
                saldos.setdefault(k, {}).update(v)
            acoes.update(parte["acoes"])
            fin.update(parte["fin"])
            dva.update(parte.get("dva") or {})
            for k, v in (parte.get("pagos") or {}).items():
                dva.setdefault(k, {"jcp": 0, "div": 0})["pago"] = v
            if doc == "ITR":   # vale o modelo do ITR mais recente de cada financeira
                marcadas = set(parte.get("ind", []))
                for c, eh_fin in parte["fin"].items():
                    if eh_fin:
                        ultimo_itr[c] = c in marcadas

    # financeiras com consolidado no modelo geral: lucro e PL do individual (o "lucro contábil" que o banco divulga)
    usa_ind = {c for c, m in ultimo_itr.items() if m and fin.get(c)}
    for chave, reg in acum.items():
        c = chave.split("|")[0]
        li = reg.pop("lucro_ind", None)
        if c in usa_ind and li is not None:
            reg["lucro"] = reg["lucro_ctrl"] = li
    for chave, reg in saldos.items():
        c = chave.split("|")[0]
        pi = reg.pop("pl_ind", None)
        if c in usa_ind and pi is not None:
            reg["pl"] = reg["pl_ctrl"] = pi
    log(f"financeiras com lucro/PL do individual: {len(usa_ind)} ({', '.join(sorted(emp[c]['nome'][:20] for c in usa_ind if c in emp))})")

    # trimestres: valor do trimestre = acumulado até o fim menos acumulado até 3 meses antes (mesmo início de exercício)
    out = {c: {"fin": fin.get(c, False), "q": {}, "bal": {}, "acoes": {}, "prov_ex": {}} for c in alvo}
    for chave, v in dva.items():   # proventos do exercício (DVA), por ano do lucro
        c, a = chave.split("|")
        if c in out and (v.get("jcp") or v.get("div") or v.get("pago")):
            out[c]["prov_ex"][a] = v
    por_ini = defaultdict(list)
    for chave, reg in acum.items():
        cnpj, ini, fim = chave.split("|")
        if cnpj in out:
            por_ini[(cnpj, ini)].append((fim, reg))
    for (cnpj, ini), lst in por_ini.items():
        lst.sort()
        ant = None
        d0 = dt.date.fromisoformat(ini)
        for fim, reg in lst:
            d1 = dt.date.fromisoformat(fim)
            meses = (d1.year - d0.year) * 12 + d1.month - d0.month + 1
            if meses % 3 or meses > 12:
                continue
            if meses > 3:
                if ant is None or ant[2] != meses - 3:
                    ant = (fim, reg, meses)
                    continue
                q = {k: v - ant[1][k] for k, v in reg.items() if k in ant[1]}
            else:
                q = dict(reg)
            out[cnpj]["q"].setdefault(fim, {}).update({k: round(v) for k, v in q.items()})
            ant = (fim, reg, meses)
    for chave, reg in saldos.items():
        cnpj, d = chave.split("|")
        if cnpj in out:
            out[cnpj]["bal"][d] = {k: round(v) for k, v in reg.items()}
    for chave, reg in acoes.items():
        cnpj, d = chave.split("|")
        if cnpj in out:
            out[cnpj]["acoes"][d] = reg
    for c in out:
        for k in ("q", "bal", "acoes", "prov_ex"):
            out[c][k] = dict(sorted(out[c][k].items()))
    log(f"balanços: {sum(1 for c in out.values() if c['q'])} empresas com trimestres")
    return out


# ---------------------------------------------------------------- documentos
def documentos(emp: dict) -> dict:
    alvo = set(emp)
    out = defaultdict(list)
    for ano in range(HOJE.year - 2, HOJE.year + 1):
        try:
            z = baixa(f"{CVM}/DOC/IPE/DADOS/ipe_cia_aberta_{ano}.zip")
        except FileNotFoundError:
            continue
        for r in csv_do_zip(z, f"ipe_cia_aberta_{ano}.csv"):
            if r["CNPJ_Companhia"] in alvo and r["Categoria"] in CATEGORIAS_DOC:
                out[r["CNPJ_Companhia"]].append([r["Data_Entrega"], r["Categoria"], r["Tipo"], r["Especie"], r["Assunto"].strip(), r["Link_Download"]])
    for c in out:
        vistos, lst = set(), []
        for x in sorted(out[c], key=lambda x: x[0], reverse=True):
            if x[5] not in vistos:
                vistos.add(x[5])
                lst.append(x)
        out[c] = lst
    log(f"documentos: {sum(len(v) for v in out.values())} de {len(out)} empresas")
    return dict(out)


# ---------------------------------------------------------------- acionistas
def acionistas(emp: dict) -> dict:
    alvo = set(emp)
    melhor, linhas = {}, defaultdict(list)
    for ano in (HOJE.year, HOJE.year - 1):
        try:
            z = baixa(f"{CVM}/DOC/FRE/DADOS/fre_cia_aberta_{ano}.zip", timeout=600)
        except FileNotFoundError:
            continue
        for r in csv_do_zip(z, f"fre_cia_aberta_posicao_acionaria_{ano}.csv"):
            c = r["CNPJ_Companhia"]
            if c not in alvo:
                continue
            k = (r["Data_Referencia"], int(r["Versao"] or 0), ano)
            if k > melhor.get(c, ("", -1, 0)):
                melhor[c] = k
                linhas[c] = []
            if k == melhor[c]:
                linhas[c].append(r)
    out = {}
    for c, rows in linhas.items():
        lst = []
        for r in rows:
            if (r["ID_Acionista_Relacionado"] or "").strip():
                continue
            tot = num(r["Percentual_Total_Acoes_Circulacao"])
            if tot is None:
                continue
            lst.append({"nome": r["Acionista"].strip(), "tipo": r["Tipo_Pessoa_Acionista"].strip(), "doc": r["CPF_CNPJ_Acionista"].strip(),
                        "on": num(r["Percentual_Acao_Ordinaria_Circulacao"]), "pn": num(r["Percentual_Acao_Preferencial_Circulacao"]),
                        "total": tot, "controlador": r["Acionista_Controlador"].strip().upper().startswith("S"),
                        "alterado": r["Data_Ultima_Alteracao"]})
        lst.sort(key=lambda x: -x["total"])
        out[c] = {"data": melhor[c][0], "lista": lst}
    log(f"acionistas: {len(out)} empresas")
    return out


def main() -> int:
    emp = empresas()
    grava_json(DADOS / "empresas.json", emp)
    for nome, fn, gz in (("balancos.json.gz", balancos, True), ("documentos.json.gz", documentos, True), ("acionistas.json", acionistas, False)):
        try:
            grava_json(DADOS / nome, fn(emp), gz=gz)
        except Exception as e:  # noqa: BLE001
            log(f"{nome}: falhou ({e}); mantém o anterior")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
