"""Páginas de debêntures: lista por indexador, filtro, agenda de pagamentos e uma página por debênture com a taxa de hoje,
a comparação com o Tesouro Direto (e com o CDI), se é isenta de IR, os negócios do mercado secundário, a agenda de juros e
amortizações, as características e a saúde financeira do emissor quando ele é companhia aberta.

Fontes: ANBIMA (taxas indicativas e PU), SND/debentures.com.br (cadastro, negócios e agenda) e CVM (público-alvo).
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import re

import gerar_site as gs
import gerar_tesouro as gt
from comum import DADOS, le_json
from gerar_site import brl as _brl, brl_abrev as _brl_abrev, data_br, esc, nf as _nf, pct


def nf(v, casas=1):
    return "–" if v is None else _nf(v, casas)


def brl(v, casas=2):
    return "–" if v is None else _brl(v, casas)


def brl_abrev(v):
    return "–" if v is None else _brl_abrev(v)

PASTA = DADOS / "debentures"
IDX = {"IPCA": ("IPCA+", "Rende a inflação (IPCA) mais a taxa. A mais comum entre as incentivadas, isentas de IR para pessoa física."),
       "DI+": ("CDI+", "Rende o CDI mais uma taxa fixa (spread). Oscila pouco de preço: o risco principal é o de crédito do emissor."),
       "%DI": ("% do CDI", "Rende um percentual do CDI, como um CDB. Raras no mercado secundário."),
       "PRE": ("Prefixadas", "Taxa total fixa: você sabe hoje quanto recebe se levar até o vencimento. O preço cai quando os juros sobem."),
       "IGPM": ("IGP-M+", "Corrigida pelo IGP-M mais uma taxa.")}
ORDEM = ["IPCA", "DI+", "%DI", "PRE", "IGPM"]
MINUSC = {"de", "da", "do", "das", "dos", "e", "em", "para", "a", "o"}
SIGLAS = {"sa", "s/a", "s.a.", "s.a", "ltda", "spe", "aes", "isa", "cpfl", "cemig", "copel", "rge", "edp", "cteep", "ccr", "vli", "brf", "jbs", "bndes",
          "sabesp", "eletronorte", "mrv", "b3", "ii", "iii", "iv", "tim", "oi", "ab1", "rj", "ri", "xp", "btg", "ctg", "cs", "eda"}


# ---------------------------------------------------------------- dados
def carregar(B):
    if hasattr(B, "deb"):
        return B.deb
    dias = sorted((PASTA / "anbima").glob("*.json.gz")) if (PASTA / "anbima").exists() else []
    hist, hoje, data = {}, {}, None
    for f in dias:
        x = json.loads(gzip.decompress(f.read_bytes()))
        d = f.name[:10]
        for cod, v in x.items():
            if v.get("txi") is not None:
                hist.setdefault(cod, []).append((d, v["txi"], v.get("pu")))
        hoje, data = x, d
    neg = {}
    for f in sorted((PASTA / "negocios").glob("*.json.gz")) if (PASTA / "negocios").exists() else []:
        for cod, s in json.loads(gzip.decompress(f.read_bytes())).items():
            neg.setdefault(cod, []).extend(s)
    cad = (le_json(PASTA / "cadastro.json.gz", {}) or {}).get("cad", {})
    agenda = le_json(PASTA / "agenda.json", []) or []
    ag = {}
    for e in agenda:
        ag.setdefault(e[2], []).append(e)
    cnpj_emp = {d: k for k in B.emp if len(d := re.sub(r"\D", "", k)) == 14 and not str(k).startswith("BDR")}
    B.deb = {"hoje": hoje, "data": data, "hist": hist, "neg": neg, "cad": cad, "agenda": agenda, "ag": ag, "cnpj_emp": cnpj_emp}
    return B.deb


def codigos(B) -> list:
    D = carregar(B)
    return sorted(c for c, v in D["hoje"].items() if v.get("txi") is not None and v.get("idx") in IDX and v.get("venc") and v["venc"] > (D["data"] or ""))


def url(cod: str) -> str:
    return f"/debentures/{cod.lower()}/"


def nome_emp(nome: str) -> str:
    """'AEGEA SANEAMENTO E PARTICIPAÇÕES S/A' -> 'Aegea Saneamento e Participações'."""
    n = re.sub(r"\s*-?\s*EM RECUPERA[ÇC][ÃA]O JUDICIAL", " (em recuperação judicial)", nome or "", flags=re.I)
    for _ in range(2):
        n = re.sub(r"[\s\-–,.]+$", "", n.strip())
        n = re.sub(r"\s+(S[/.]?\s?A\.?|S\.A\.?|LTDA\.?|S\s?A)$", "", n, flags=re.I)
    out = []
    for i, w in enumerate(n.split()):
        lw = w.lower()
        if i and lw in MINUSC:
            out.append(lw)
        elif lw.strip("()") in SIGLAS or (len(w) <= 3 and w.isalpha() and w.isupper() and i == 0):
            out.append(w)
        else:
            out.append(w[:1].upper() + w[1:].lower())
    return " ".join(out)


def fmt_tx(idx: str, v) -> str:
    if v is None:
        return "–"
    return {"IPCA": f"IPCA + {nf(v, 2)}%", "DI+": f"CDI + {nf(v, 2)}%", "%DI": f"{nf(v, 2)}% do CDI", "PRE": f"{nf(v, 2)}%",
            "IGPM": f"IGP-M + {nf(v, 2)}%"}.get(idx, f"{nf(v, 2)}%")


def anos_ate(d0: str, d1: str) -> float:
    return (dt.date.fromisoformat(d1) - dt.date.fromisoformat(d0)).days / 365.25


def neg30(D, cod, dias=30):
    """Negócios nos últimos `dias` corridos: (R$ negociados, nº de negócios, dias com negócio, % PU da curva do último)."""
    s = D["neg"].get(cod) or []
    if not s or not D["data"]:
        return 0.0, 0, 0, None
    lim = (dt.date.fromisoformat(D["data"]) - dt.timedelta(days=dias)).isoformat()
    xs = [p for p in s if p[0] > lim]
    vol = sum((p[1] or 0) * (p[3] or 0) for p in xs)
    return vol, sum(p[2] or 0 for p in xs), len(xs), (xs[-1][4] if xs else None)


def isenta(D, cod):
    c = D["cad"].get(cod) or {}
    return c.get("incent")


def ir_taxa(dias):
    return gt.ir_aliquota(dias) / 100


def comparacao(B, cod):
    """Comparação com o Tesouro e o CDI. Devolve dict com textos prontos e números."""
    D = carregar(B)
    v = D["hoje"][cod]
    idx, tx = v["idx"], v["txi"]
    hoje = D["data"]
    dias = (dt.date.fromisoformat(v["venc"]) - dt.date.fromisoformat(hoje)).days
    ir = ir_taxa(dias)
    ipca, cdi = gt.ind(B, "ipca12"), gt.ind(B, "cdi")
    isen = isenta(D, cod)
    out = {"ir": ir, "isenta": isen, "linhas": []}
    tds = gt.titulos(B)
    if idx == "IPCA":
        # NTN-B de referência da ANBIMA (Tesouro IPCA+ com juros semestrais) ou o IPCA+ de vencimento mais próximo
        cands = [t for t in tds if t["tipo"] in ("Tesouro IPCA+ com Juros Semestrais", "Tesouro IPCA+")]
        ref = None
        if v.get("ntnb"):
            ref = next((t for t in cands if t["venc"] == v["ntnb"] and t["tipo"] == "Tesouro IPCA+ com Juros Semestrais"), None) or \
                  next((t for t in cands if t["venc"] == v["ntnb"]), None)
        if not ref and cands:
            alvo = v.get("ntnb") or v["venc"]   # sem a NTN-B exata à venda, o título de vencimento mais perto da referência da ANBIMA
            ref = min(cands, key=lambda t: abs(anos_ate(t["venc"], alvo)))
        if ref and ref["h"][-1][1] is not None:
            tt = ref["h"][-1][1]
            out["ref"] = ref
            out["linhas"].append((f'<a href="{gt.url(ref)}">{esc(gt.nome_tit(ref))}</a>', gt.fmt_taxa(ref, tt), "com IR"))
            out["premio"] = tx - tt
        if isen and ipca is not None:
            nom = (1 + ipca / 100) * (1 + tx / 100) - 1
            out["equiv"] = ((1 + nom / (1 - ir)) / (1 + ipca / 100) - 1) * 100
            out["equiv_txt"] = f"IPCA + {nf(out['equiv'], 2)}%"
    elif idx in ("DI+", "%DI"):
        if cdi:
            total = ((1 + cdi / 100) * (1 + tx / 100) - 1) * 100 if idx == "DI+" else cdi * tx / 100
            out["pct_cdi"] = total / cdi * 100
            out["total"] = total
            if isen:
                out["equiv"] = out["pct_cdi"] / (1 - ir)
                out["equiv_txt"] = f"{nf(out['equiv'], 0)}% do CDI"
        sel = [t for t in tds if t["tipo"] == "Tesouro Selic"]
        if sel:
            t = min(sel, key=lambda t: abs(anos_ate(t["venc"], v["venc"])))
            out["ref"] = t
            out["linhas"].append((f'<a href="{gt.url(t)}">{esc(gt.nome_tit(t))}</a>', gt.fmt_taxa(t, t["h"][-1][1]), "com IR"))
            if idx == "DI+":
                out["premio"] = tx - (t["h"][-1][1] or 0)
    elif idx == "PRE":
        pre = [t for t in tds if t["tipo"] in ("Tesouro Prefixado", "Tesouro Prefixado com Juros Semestrais")]
        if pre:
            t = min(pre, key=lambda t: abs(anos_ate(t["venc"], v["venc"])))
            out["ref"] = t
            out["linhas"].append((f'<a href="{gt.url(t)}">{esc(gt.nome_tit(t))}</a>', gt.fmt_taxa(t, t["h"][-1][1]), "com IR"))
            out["premio"] = tx - t["h"][-1][1]
        if isen:
            out["equiv"] = tx / (1 - ir)
            out["equiv_txt"] = f"{nf(out['equiv'], 2)}%"
    return out


def resumo(B, cod) -> dict:
    D = carregar(B)
    v = D["hoje"][cod]
    c = D["cad"].get(cod) or {}
    vol, nneg, ndias, curva = neg30(D, cod)
    return {"cod": cod, "emp": nome_emp(v["nome"] or c.get("emp")), "idx": v["idx"], "txi": v["txi"], "venc": v["venc"],
            "anos": anos_ate(D["data"], v["venc"]), "dur": (v["dur"] or 0) / 252 if v.get("dur") else None, "pu": v.get("pu"), "par": v.get("par"),
            "isenta": c.get("incent"), "vol": vol, "nneg": nneg, "ndias": ndias, "publico": c.get("publico"), "txe": v.get("txe"),
            "cnpj": c.get("cnpj"), "garantia": c.get("garantia")}


# ---------------------------------------------------------------- pedaços
def chip_isenta(i):
    if i is True:
        return '<span class="chip up">Isenta de IR (incentivada)</span>'
    if i is False:
        return '<span class="chip">Com IR</span>'
    return '<span class="chip">IR: não informado</span>'


CAB = ('<th class="nm">Debênture</th><th>Taxa (ANBIMA)</th><th>Vencimento</th><th>Duration</th><th>IR</th><th>Negociado em 30 dias</th>')


def linha(B, cod, extra_cls="") -> str:
    y = resumo(B, cod)
    ir = "isenta" if y["isenta"] else "com IR" if y["isenta"] is False else "–"
    return (f'<tr{extra_cls}><td class="nm"><a href="{url(cod)}"><strong>{cod}</strong></a><br><span class="sm">{esc(y["emp"][:34])}</span></td>'
            f'<td><strong>{fmt_tx(y["idx"], y["txi"])}</strong></td><td>{data_br(y["venc"])}</td>'
            f'<td>{nf(y["dur"], 1) + " anos" if y["dur"] else "–"}</td><td>{ir}</td><td>{brl_abrev(y["vol"]) if y["vol"] else "–"}</td></tr>')


def tabela(B, cods, n_vis=15, titulo="", txt="", id_="") -> str:
    lin = "".join(linha(B, c) for c in cods)   # o app.js mostra as 6 primeiras e o botão para ver o resto
    return (f'<section class="cd"{f" id={id_}" if id_ else ""}>{f"<h2>{titulo}</h2>" if titulo else ""}{f"<p class=sm>{txt}</p>" if txt else ""}'
            f'<div class="tw"><table class="tb"><thead><tr>{CAB}</tr></thead><tbody>{lin}</tbody></table></div></section>')


# ---------------------------------------------------------------- página da debênture
def pg_deb(B, cod) -> str:
    D = carregar(B)
    v = D["hoje"][cod]
    c = D["cad"].get(cod) or {}
    y = resumo(B, cod)
    emp = y["emp"]
    hoje = D["data"]
    idx = v["idx"]
    cmp_ = comparacao(B, cod)
    hist = D["hist"].get(cod) or []
    var = None
    if len(hist) >= 2:
        alvo = (dt.date.fromisoformat(hoje) - dt.timedelta(days=30)).isoformat()
        ant = next((x for x in reversed(hist) if x[0] <= alvo), hist[0])
        var = v["txi"] - ant[1] if ant[0] < hoje else None
    pub = c.get("publico")
    chips = chip_isenta(y["isenta"]) + (f'<span class="chip">Oferta inicial: {esc({"Profissional": "só profissionais", "Qualificado": "qualificados", "Público Geral": "público geral"}.get(pub, pub))}</span>' if pub else "") + f'<span class="chip">taxa de {data_br(hoje)}</span>'
    if var is not None:
        chips += f'<span class="chip {"up" if var > 0 else "dn" if var < 0 else ""}">taxa desde {data_br(ant[0])[:5]}: {"+" if var > 0 else "−" if var < 0 else ""}{nf(abs(var), 2)} p.p.</span>'
    hero = f"""<section class="cd hero"><div>
<p class="eyebrow">Debênture · {IDX[idx][0]}</p>
<h1>{cod}: debênture da {esc(emp)}</h1>
<div class="preco"><strong>{fmt_tx(idx, v['txi'])}</strong><span class="sm">ao ano · taxa indicativa da ANBIMA</span></div>
<div class="chips">{chips}</div>
<p class="ibov-linha">Vence em <strong>{data_br(v['venc'])}</strong> ({nf(y['anos'], 1)} anos) · preço (PU) {brl(v.get('pu'))} · taxa de emissão {esc(fmt_tx(idx, v.get('txe')))}</p>
</div><div class="acoes-btn"><button type="button" class="btn" data-carteira="{esc(cod)}">+ Minha carteira</button></div></section>"""
    # comparação
    linhas = [(f"<strong>{cod}</strong>", f"<strong>{fmt_tx(idx, v['txi'])}</strong>", "isenta de IR" if y["isenta"] else "com IR" if y["isenta"] is False else "IR não informado")]
    linhas += cmp_["linhas"]
    tab = "".join(f'<tr><td class=nm>{a}<br><span class="sm">{c_}</span></td><td>{b}</td></tr>' for a, b, c_ in linhas)
    frases = []
    if "premio" in cmp_ and cmp_.get("ref"):
        p = cmp_["premio"]
        frases.append(f'Paga <strong>{nf(abs(p), 2)} p.p. {"a mais" if p >= 0 else "a menos"}</strong> que o {esc(gt.nome_tit(cmp_["ref"]))}, o título público de prazo parecido'
                      f'{" (a NTN-B de referência da ANBIMA)" if idx == "IPCA" and v.get("ntnb") else ""}. Essa diferença é o prêmio pelo risco de crédito da empresa e pela menor liquidez.')
    if "pct_cdi" in cmp_:
        frases.append(f'Com o CDI de hoje ({pct(gt.ind(B, "cdi"), 2)}), equivale a <strong>{nf(cmp_["pct_cdi"], 0)}% do CDI</strong> bruto.')
    if cmp_.get("equiv_txt"):
        frases.append(f'Como é <strong>isenta de IR</strong> para pessoa física, um investimento com IR de {nf(cmp_["ir"] * 100, 1)}% (a alíquota para este prazo) '
                      f'precisaria pagar cerca de <strong>{cmp_["equiv_txt"]}</strong> para render o mesmo'
                      + (f' (com IPCA de {pct(gt.ind(B, "ipca12"), 2)}, o dos últimos 12 meses)' if idx == "IPCA" else "") + '.')
    elif y["isenta"] is False:
        frases.append(f'Tem IR pela tabela regressiva, como o Tesouro e os CDBs ({nf(cmp_["ir"] * 100, 1)}% para quem leva até o vencimento).')
    bcmp = (f'<section class="cd"><h2>Comparada ao Tesouro{" e ao CDI" if idx in ("DI+", "%DI") else ""}</h2>'
            f'<div class="tw"><table class="tb"><thead><tr><th class="nm">Investimento</th><th>Taxa hoje</th></tr></thead><tbody>{tab}</tbody></table></div>'
            + "".join(f"<p>{f}</p>" for f in frases)
            + '<p class="sm">Taxas ao ano. A da debênture é a indicativa da ANBIMA para o mercado secundário; na sua corretora a taxa costuma ser um pouco menor '
              '(a corretora fica com a diferença). <a href="/tesouro/simulador/">Simulador de renda fixa</a></p></section>')
    # indicadores
    vol, nneg, ndias, curva = neg30(D, cod)
    q = c.get("q_merc") or 0
    tiles = [("Taxa indicativa", fmt_tx(idx, v["txi"])), ("Intervalo indicativo", f'{fmt_tx(idx, v.get("imin"))} a {nf(v.get("imax"), 2)}%' if v.get("imin") is not None else "–"),
             ("Taxa de compra / venda", f'{nf(v["txc"], 2) if v.get("txc") is not None else "–"}% / {nf(v["txv"], 2) if v.get("txv") is not None else "–"}%'),
             ("Preço (PU)", brl(v.get("pu"))), ("% do PU par", f'{nf(v["par"], 2)}%' if v.get("par") else "–"),
             ("Duration", f'{nf(y["dur"], 1)} anos' if y["dur"] else "–"), ("Vencimento", data_br(v["venc"])),
             ("Negociado em 30 dias", f'{brl_abrev(vol)} <span class="sm">({nneg} negócios em {ndias} dias)</span>' if vol else "nenhum negócio")]
    if q and v.get("pu"):
        tiles.append(("Tamanho em mercado", brl_abrev(q * v["pu"])))
    ttiles = "".join(f'<div class="ind"><p>{a}</p><strong>{b}</strong></div>' for a, b in tiles)
    bind = (f'<section class="cd"><h2>Taxas e preço</h2><p class="sm">Da ANBIMA, de {data_br(hoje)}. Taxa indicativa: a referência do mercado para o dia '
            f'(média das cotações das instituições). PU: o preço de uma debênture. % do PU par: preço comparado ao valor "na curva" da taxa de emissão; '
            f'abaixo de 100% a debênture está mais barata que na emissão (taxa maior). Duration: prazo médio dos pagamentos.</p><div class="inds">{ttiles}</div></section>')
    # gráficos
    graf = ""
    pts_tx = [(d, t) for d, t, _ in hist]
    if len(pts_tx) >= 5:
        graf += (f'<section class="cd"><h2>Taxa indicativa ao longo do tempo</h2><p class="sm">% ao ano{" acima do IPCA" if idx == "IPCA" else " acima do CDI" if idx == "DI+" else ""}, '
                 f'desde {data_br(pts_tx[0][0])} (quando começamos a guardar).</p>{gs.svg_linha(pts_tx, f"Taxa da {cod}", titulo_y="Taxa (% ao ano)")}</section>')
    s = D["neg"].get(cod) or []
    lim = (dt.date.fromisoformat(hoje) - dt.timedelta(days=365)).isoformat()
    pts_c = [(p[0], p[4]) for p in s if p[0] >= lim and p[4]]
    if len(pts_c) >= 3:
        graf += (f'<section class="cd"><h2>Preço nos negócios (12 meses)</h2><p class="sm">Preço médio dos negócios de cada dia, em % do valor da debênture na curva '
                 f'da taxa de emissão (100% = negociada pela taxa de emissão; abaixo, com desconto). {len(pts_c)} dias com negócios.</p>'
                 f'{gs.svg_linha(pts_c, f"Preço da {cod} em % da curva", titulo_y="% do PU da curva")}</section>')
    # agenda
    ev = [e for e in D["ag"].get(cod, []) if e[1] >= hoje][:8]
    bag = ""
    if ev or c.get("juros_cada"):
        nomes = {"Juros": "Juros", "Amortização": "Amortização", "Vencimento": "Vencimento", "Prêmio": "Prêmio"}
        li = "".join(f'<li><strong>{data_br(e[1])}</strong><span class="sm">{esc(nomes.get(e[3], e[3].capitalize()))}</span>'
                     f'<span>{nf(e[4], 4) + ("% do valor nominal" if e[3].startswith("Amort") else "") if e[4] and e[3].startswith("Amort") else ""}</span></li>' for e in ev)
        per = []
        if c.get("juros_cada"):
            per.append(f"juros a cada {c['juros_cada'].replace('mes', 'meses' if not c['juros_cada'].startswith('1 ') else 'mês').replace('dia', 'dias')}")
        if c.get("amort_cada"):
            per.append(f"amortização a cada {c['amort_cada'].replace('mes', 'meses' if not c['amort_cada'].startswith('1 ') else 'mês')}"
                       + (f" a partir de {data_br(c['amort_car'])}" if c.get("amort_car") and c["amort_car"] > hoje else ""))
        elif c:
            per.append("principal pago no vencimento")
        bag = (f'<section class="cd"><h2>Próximos pagamentos</h2><p class="sm">{esc("; ".join(per)).capitalize() + ". " if per else ""}'
               f'Datas de pagamento da agenda do SND (ANBIMA) para os próximos meses.</p>'
               + (f'<ul class="mini">{li}</ul>' if li else '<p class="sm">Nenhum evento nos próximos meses na agenda.</p>') + '</section>')
    # características
    reg = c.get("reg") or ""
    oferta = ("Oferta restrita (ICVM 476): só investidores profissionais na emissão; no secundário, qualificados após 90 dias" if "476" in reg else
              "Oferta pública (ICVM 400): para o público em geral" if "400" in reg else
              "Resolução CVM 160 (registro automático)" if reg.startswith("AUT") else reg)
    car = [("Código", cod), ("ISIN", c.get("isin")), ("Emissão / série", f'{c.get("emissao")}ª emissão, série {c.get("serie", "").lower()}' if c.get("emissao") else None),
           ("Data de emissão", data_br(c["dt_emis"]) if c.get("dt_emis") else None), ("Indexador e taxa de emissão", v.get("idx_txt")),
           ("Garantia", c.get("garantia")), ("Conversível em ações", "Sim" if c.get("conv") else "Não" if c else None),
           ("Resgate antecipado", "Previsto na escritura" if c.get("resgate") else "Não previsto" if c.get("resgate") is False else None),
           ("Valor nominal na emissão", brl(c["vne"]) if c.get("vne") else None), ("Valor nominal atualizado", brl(c["vna"]) if c.get("vna") else None),
           ("Quantidade em mercado", nf(q, 0) if q else None), ("Público-alvo da oferta inicial (CVM)", pub), ("Registro", oferta or None),
           ("Agência de rating (CVM)", c.get("rating")), ("Coordenador líder", c.get("coord")), ("Agente fiduciário", c.get("agente"))]
    linhas_c = "".join(f'<dt>{a}</dt><dd>{esc(str(b))}</dd>' for a, b in car if b)
    bcar = f'<section class="cd"><h2>Características</h2><dl class="carac">{linhas_c}</dl></section>'
    # emissor
    bemp = ""
    cnpj = c.get("cnpj")
    chave = D["cnpj_emp"].get(cnpj or "")
    irmas = [x for x in codigos(B) if x != cod and ((cnpj and (D["cad"].get(x) or {}).get("cnpj") == cnpj) or D["hoje"][x]["nome"] == v["nome"])]
    partes = []
    if cnpj:
        partes.append(f'CNPJ {cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}.')
    if chave:
        tk = gs.principal(B, chave)
        ind = gs.indicadores_cache(B, chave)
        partes.append(f'É companhia aberta com ações na bolsa: <a href="/acoes/{tk.lower()}/"><strong>{tk}</strong></a>.')
        if ind:
            tl = []
            if ind.get("dl_ebitda") is not None:
                tl.append(("Dívida líquida / EBITDA", f'{nf(ind["dl_ebitda"], 1)}x'))
            if ind.get("ebitda") is not None:
                tl.append(("EBITDA 12 meses", brl_abrev(ind["ebitda"])))
            if ind.get("lucro") is not None:
                tl.append(("Lucro 12 meses", brl_abrev(ind["lucro"])))
            if ind.get("dl") is not None:
                tl.append(("Dívida líquida", brl_abrev(ind["dl"])))
            if ind.get("mebitda") is not None:
                tl.append(("Margem EBITDA", pct(ind["mebitda"], 1)))
            if tl:
                partes.append('<div class="inds">' + "".join(f'<div class="ind"><p>{a}</p><strong>{b}</strong></div>' for a, b in tl) + '</div>'
                              + f'<p class="sm">Balanço consolidado até {data_br(ind["fim"])}. Dívida líquida / EBITDA mostra em quantos anos de geração de caixa '
                                f'a empresa pagaria a dívida: até 2x é confortável para a maioria dos setores; acima de 3,5x pede atenção. '
                                f'<a href="/acoes/{tk.lower()}/">Ver balanço completo</a></p>')
    elif cnpj:
        partes.append("O emissor não tem ações na bolsa (ou é uma subsidiária, uma concessionária ou uma SPE de projeto). Os balanços ficam no site de RI da empresa e na CVM.")
    if irmas:
        partes.append(f'<h3>Outras debêntures do mesmo emissor</h3><div class="tw"><table class="tb"><thead><tr>{CAB}</tr></thead><tbody>'
                      + "".join(linha(B, x) for x in sorted(irmas, key=lambda x: D["hoje"][x]["venc"])[:20]) + '</tbody></table></div>')
    if partes:
        bemp = f'<section class="cd"><h2>O emissor: {esc(emp)}</h2>' + "".join(p if p.startswith("<") else f"<p>{p}</p>" for p in partes) + '</section>'
    texto = ('<section class="cd texto"><h2>Antes de comprar</h2>'
             '<p><strong>Debênture não tem FGC.</strong> Se a empresa não pagar, quem tem a debênture entra na fila de credores. A garantia (real, '
             'quirografária, subordinada) diz em que lugar da fila: quirografária e subordinada não têm bem específico em garantia.</p>'
             '<p><strong>Preço oscila.</strong> Vender antes do vencimento é pelo preço do dia, que cai quando as taxas sobem. Quem leva até o fim '
             'recebe a taxa da compra, se a empresa pagar. <strong>Liquidez:</strong> muitas debêntures passam dias sem negócio; veja o volume acima.</p>'
             '<p><strong>Imposto:</strong> as incentivadas (Lei 12.431, de infraestrutura) são isentas de IR para pessoa física. As demais pagam IR pela tabela '
             'regressiva (22,5% a 15%). <strong>Quem pode comprar:</strong> ofertas restritas e para profissionais só chegam ao varejo depois de um prazo '
             'ou ficam só para qualificados (mais de R$ 1 milhão investido). O público-alvo mostrado é o da oferta inicial; no mercado secundário as regras da '
             'Resolução CVM 160 liberam a venda a mais investidores com o tempo. Confira na sua corretora.</p>'
             '<p class="sm">Dados da ANBIMA (taxas e preços), do SND/debentures.com.br (características, negócios e agenda) e da CVM (ofertas). '
             'Não é recomendação de investimento.</p></section>')
    corpo = (f'<p class="sm migalha"><a href="/debentures/">Debêntures</a> › <a href="/debentures/{ "ipca" if idx == "IPCA" else "cdi" if idx in ("DI+", "%DI") else "prefixadas" if idx == "PRE" else ""}/">'
             f'{IDX[idx][0]}</a> › {cod}</p>{hero}<div class="g2">{bcmp}{bind}</div>'
             + (f'<div class="g2">{graf}</div>' if graf else "") + f'{bag}{bemp}{bcar}{texto}')
    if idx == "IGPM":
        corpo = corpo.replace('<a href="/debentures//">', '<a href="/debentures/">')
    isen_t = "isenta de IR" if y["isenta"] else ""
    tit = f"{cod}: debênture {emp[:40]} – taxa hoje {fmt_tx(idx, v['txi'])}"
    desc = (f"Debênture {cod} da {emp}{' (' + isen_t + ')' if isen_t else ''}: taxa indicativa {fmt_tx(idx, v['txi'])} ao ano em {data_br(hoje)}, "
            f"vencimento em {data_br(v['venc'])}, comparação com o Tesouro, negócios, agenda de juros e dados do emissor.")
    return gs.pagina(B, url(cod), tit, desc, corpo, "/debentures/")


# ---------------------------------------------------------------- listas
GRUPOS_PG = [("ipca", "Debêntures IPCA+", ["IPCA"], "Debêntures IPCA+ hoje: taxas, isentas de IR e comparação com o Tesouro IPCA+"),
             ("cdi", "Debêntures CDI+ e % do CDI", ["DI+", "%DI"], "Debêntures CDI+ hoje: taxas, spreads e comparação com o CDI"),
             ("prefixadas", "Debêntures prefixadas", ["PRE"], "Debêntures prefixadas hoje: taxas e comparação com o Tesouro Prefixado")]


def ordenados(B, cods):
    """Mais negociadas primeiro (volume em 30 dias), depois as de maior taxa."""
    return sorted(cods, key=lambda c: (-resumo(B, c)["vol"], -(resumo(B, c)["txi"] or 0)))


def cartoes_topo(B, cods):
    """Maiores taxas entre as que negociam (volume > R$ 1 mi em 30 dias e pelo menos 5 dias com negócio)."""
    liq = [c for c in cods if resumo(B, c)["vol"] > 1e6 and resumo(B, c)["ndias"] >= 5]
    out = ""
    for nome, filtro in (("Isentas com as maiores taxas", lambda c: resumo(B, c)["isenta"]), ("Com IR, maiores taxas", lambda c: resumo(B, c)["isenta"] is False)):
        xs = sorted([c for c in liq if filtro(c)], key=lambda c: -resumo(B, c)["txi"])[:6]
        if xs:
            li = "".join(f'<li><a href="{url(c)}"><strong>{c}</strong></a><span class="sm">{esc(resumo(B, c)["emp"][:22])} · {data_br(resumo(B, c)["venc"])[-4:]}</span>'
                         f'<span><strong>{fmt_tx(resumo(B, c)["idx"], resumo(B, c)["txi"])}</strong></span></li>' for c in xs)
            out += f'<section class="cd"><h2>{nome}</h2><p class="sm">Entre as que negociam com frequência (mais de R$ 1 milhão e 5 dias com negócios em 30 dias). Taxa muito acima do Tesouro é sinal de que o mercado vê mais risco na empresa.</p><ul class="mini">{li}</ul></section>'
    return f'<div class="g2">{out}</div>' if out else ""


def abas(ativo):
    itens = [("/debentures/", "Todas"), ("/debentures/ipca/", "IPCA+"), ("/debentures/cdi/", "CDI+"), ("/debentures/prefixadas/", "Prefixadas"),
             ("/debentures/isentas/", "Isentas de IR"), ("/debentures/filtro/", "Filtro"), ("/debentures/agenda/", "Agenda")]
    return '<nav class="abas-tipo" aria-label="Debêntures">' + "".join(
        f'<a href="{u}"{" aria-current=page class=on" if u == ativo else ""}>{n}</a>' for u, n in itens) + '</nav>'


def pg_lista(B, cods) -> str:
    D = carregar(B)
    cdi, ipca = gt.ind(B, "cdi"), gt.ind(B, "ipca12")
    n_isen = sum(1 for c in cods if resumo(B, c)["isenta"])
    secoes = ""
    for slug, titulo, idxs, _ in GRUPOS_PG:
        xs = ordenados(B, [c for c in cods if D["hoje"][c]["idx"] in idxs])
        if xs:
            secoes += tabela(B, xs, 10, f'<a href="/debentures/{slug}/">{titulo}</a> <span class="sm">({len(xs)})</span>',
                             "As mais negociadas nos últimos 30 dias primeiro.")
    ref = ""
    tds = gt.titulos(B)
    ip = [t for t in tds if t["tipo"] == "Tesouro IPCA+"]
    if ip:
        t = min(ip, key=lambda t: abs(anos_ate(D["data"], t["venc"]) - 8))
        ref = f' · {esc(gt.nome_tit(t))}: <strong>{gt.fmt_taxa(t, t["h"][-1][1])}</strong>'
    busca = ('<section class="cd busca-grande"><h2>Buscar uma debênture</h2><label class="sm" for="busca2">Digite o código (ex.: PETR26) ou o nome da empresa</label>'
             '<div class="bg-in"><input id="busca2" type="search" placeholder="Ex.: RECV21, Sabesp, Aegea" autocomplete="off" data-indice="/busca.json" data-res="busca2-res" data-so-acoes></div>'
             '<ul id="busca2-res" class="busca-res fixo"></ul></section>')
    corpo = (f'<section class="cd hero"><div><p class="eyebrow">Debêntures</p><h1>Debêntures hoje: taxas, isentas de IR e comparação com o Tesouro</h1>'
             f'<p class="lede">{len(cods)} debêntures com taxa indicativa da ANBIMA de {data_br(D["data"])}, {n_isen} delas incentivadas (isentas de IR para pessoa física). '
             f'Cada uma com a comparação com o Tesouro, os negócios, a agenda de pagamentos e os números da empresa.</p>'
             f'<p class="sm">CDI {pct(cdi, 2) if cdi else "–"} · IPCA 12 meses {pct(ipca, 2) if ipca else "–"}{ref}</p>{abas("/debentures/")}</div></section>'
             f'{busca}{cartoes_topo(B, cods)}{secoes}'
             '<section class="cd texto"><h2>O que é debênture</h2><p>Debênture é um título de dívida de empresa: você empresta para a companhia e recebe juros. '
             'As incentivadas (Lei 12.431) financiam infraestrutura (energia, saneamento, rodovias) e são isentas de IR para pessoa física. '
             'A taxa paga acima do Tesouro é o prêmio pelo risco de crédito e pela menor liquidez; debênture não tem FGC.</p>'
             '<p>A taxa indicativa é a referência diária da ANBIMA para o mercado secundário. Na corretora, a taxa oferecida costuma ser um pouco menor. '
             'Dados da ANBIMA, do SND (debentures.com.br) e da CVM. Não é recomendação de investimento.</p></section>')
    return gs.pagina(B, "/debentures/", "Debêntures hoje: taxas, isentas de IR e comparação com o Tesouro",
                     f"Taxas de hoje de {len(cods)} debêntures (IPCA+, CDI+ e prefixadas), quais são isentas de IR, comparação com o Tesouro Direto, "
                     "negócios, agenda de pagamentos e dados do emissor.", corpo, "/debentures/")


def pg_grupo(B, cods, slug, titulo, idxs, tit_pg) -> str:
    D = carregar(B)
    xs = ordenados(B, [c for c in cods if D["hoje"][c]["idx"] in idxs])
    corpo = (f'<p class="sm migalha"><a href="/debentures/">Debêntures</a> › {titulo}</p><section class="cd hero"><div><p class="eyebrow">Debêntures</p>'
             f'<h1>{esc(titulo)} hoje</h1><p class="lede">{len(xs)} debêntures, taxas da ANBIMA de {data_br(D["data"])}. '
             f'{IDX[idxs[0]][1]}</p>{abas(f"/debentures/{slug}/")}</div></section>{cartoes_topo(B, xs)}'
             + tabela(B, xs, 60, "Todas", "As mais negociadas nos últimos 30 dias primeiro. Use o filtro para ordenar por taxa ou prazo.")
             + '<p><a class="btn on" href="/debentures/filtro/">Filtrar por taxa, prazo e isenção</a></p>')
    return gs.pagina(B, f"/debentures/{slug}/", tit_pg, f"{len(xs)} {titulo.lower()} com a taxa de hoje, vencimento, duration, isenção de IR e volume negociado.",
                     corpo, "/debentures/")


def pg_isentas(B, cods) -> str:
    D = carregar(B)
    xs = ordenados(B, [c for c in cods if resumo(B, c)["isenta"]])
    corpo = (f'<p class="sm migalha"><a href="/debentures/">Debêntures</a> › Isentas de IR</p><section class="cd hero"><div><p class="eyebrow">Debêntures</p>'
             f'<h1>Debêntures incentivadas (isentas de IR) hoje</h1><p class="lede">{len(xs)} debêntures da Lei 12.431, de projetos de infraestrutura, '
             f'isentas de imposto de renda para pessoa física. Taxas da ANBIMA de {data_br(D["data"])}.</p>{abas("/debentures/isentas/")}</div></section>'
             f'{cartoes_topo(B, xs)}' + tabela(B, xs, 60, "Todas as incentivadas", "As mais negociadas nos últimos 30 dias primeiro.")
             + '<section class="cd texto"><h2>Como comparar uma isenta</h2><p>Para comparar com o Tesouro ou um CDB, que pagam IR, divida o ganho da isenta '
               'por 0,85 (IR de 15%, para prazos acima de 2 anos). Cada página de debênture já faz essa conta com o IPCA ou o CDI de hoje.</p></section>')
    return gs.pagina(B, "/debentures/isentas/", "Debêntures incentivadas isentas de IR: taxas de hoje",
                     f"{len(xs)} debêntures incentivadas (Lei 12.431) isentas de IR para pessoa física, com a taxa de hoje, vencimento e comparação com o Tesouro.",
                     corpo, "/debentures/")


def pg_agenda(B, cods) -> str:
    D = carregar(B)
    hoje = D["data"]
    fim = (dt.date.fromisoformat(hoje) + dt.timedelta(days=31)).isoformat()
    tem = set(cods)
    ev = [e for e in D["agenda"] if hoje <= e[1] <= fim]
    por = {}
    for e in ev:
        por.setdefault(e[1], []).append(e)
    sec = ""
    for d in sorted(por):
        li = "".join(f'<li>' + (f'<a href="{url(e[2])}"><strong>{e[2]}</strong></a>' if e[2] in tem else f'<strong>{e[2]}</strong>')
                     + f'<span class="sm">{esc(nome_emp((D["cad"].get(e[2]) or {}).get("emp") or "")[:28])}</span><span>{esc(e[3].capitalize())}'
                     + (f' {nf(e[4], 2)}%' if e[4] and e[3].lower().startswith("amort") else "") + '</span></li>'
                     for e in sorted(por[d], key=lambda e: (e[2] not in tem, e[2])))
        sec += (f'<section class="cd"><h2>{data_br(d)} <span class="sm">({len(por[d])} eventos)</span></h2><ul class="mini">{li}</ul>'
                + ('<button type="button" class="btn on mais" data-mais>Ver mais</button>' if len(por[d]) > 5 else "") + '</section>')
    corpo = (f'<p class="sm migalha"><a href="/debentures/">Debêntures</a> › Agenda</p><section class="cd hero"><div><p class="eyebrow">Debêntures</p>'
             f'<h1>Agenda de pagamentos das debêntures</h1><p class="lede">Juros, amortizações e vencimentos dos próximos 30 dias ({len(ev)} eventos), '
             f'pela data de pagamento. Fonte: agenda de eventos do SND (ANBIMA).</p>{abas("/debentures/agenda/")}</div></section>{sec}')
    return gs.pagina(B, "/debentures/agenda/", "Agenda de debêntures: juros, amortizações e vencimentos dos próximos 30 dias",
                     "Calendário de pagamentos de juros, amortizações e vencimentos das debêntures nos próximos 30 dias.", corpo, "/debentures/")


FILTRO = [("txi", "Taxa indicativa", "%", 2, "Taxa da ANBIMA de hoje (escolha o indexador para comparar taxas da mesma natureza)."),
          ("anos", "Prazo até o vencimento", "anos", 1, "Anos até o vencimento."),
          ("dur", "Duration", "anos", 1, "Prazo médio dos pagamentos, em anos."),
          ("par", "% do PU par", "%", 1, "Preço em % do valor na curva da taxa de emissão."),
          ("vol", "Negociado em 30 dias", "R$ mi", 1, "Volume no mercado secundário nos últimos 30 dias, em milhões."),
          ("ndias", "Dias com negócio (30 dias)", "dias", 0, "Em quantos dias dos últimos 30 houve negócio.")]


def dados_filtro(B, cods) -> str:
    linhas = []
    for c in cods:
        y = resumo(B, c)
        vals = {"txi": y["txi"], "anos": y["anos"], "dur": y["dur"], "par": y["par"], "vol": y["vol"] / 1e6 if y["vol"] else 0, "ndias": y["ndias"]}
        linhas.append([c, y["emp"][:40], IDX[y["idx"]][0], 1 if y["isenta"] else 0, round(y["pu"], 2) if y["pu"] else None]
                      + [round(vals[k], 4) if vals[k] is not None else None for k, *_ in FILTRO] + [0])
    cols = ["tk", "nome", "setor", "ibov", "preco"] + [k for k, *_ in FILTRO] + ["prej"]
    return json.dumps({"data": carregar(B)["data"], "cols": cols, "linhas": linhas}, ensure_ascii=False, separators=(",", ":"))


def pg_filtro(B, cods) -> str:
    opcoes = "".join(f'<option value="{k}">{r}</option>' for k, r, *_ in FILTRO)
    meta = json.dumps([{"k": k, "r": r, "u": u, "c": c, "a": a} for k, r, u, c, a in FILTRO], ensure_ascii=False)
    nomes = json.dumps({"ibov": " debêntures isentas de IR", "todas": " debêntures", "item": "Debênture", "vazio": "Nenhuma debênture", "csv": "filtro-debentures"},
                       ensure_ascii=False)
    atalhos = [("IPCA+ acima de 8%", "s=IPCA%2B&txi=8~"), ("Isentas, IPCA+ acima de 7,5%", "u=ibov&s=IPCA%2B&txi=7.5~"),
               ("CDI+ acima de 2%", "s=CDI%2B&txi=2~"), ("Até 3 anos", "anos=~3"), ("Negociam todo dia", "ndias=15~")]
    corpo = (f'<p class="sm migalha"><a href="/debentures/">Debêntures</a> › Filtro</p><section class="cd hero"><div><p class="eyebrow">Filtro de debêntures</p>'
             f'<h1>Filtre as debêntures por taxa, prazo, isenção e liquidez</h1><p class="lede">Taxas da ANBIMA de {data_br(carregar(B)["data"])}. '
             f'Escolha o indexador para comparar taxas da mesma natureza.</p>{abas("/debentures/filtro/")}</div></section>'
             f'<section class="cd filtro" id="filtro" data-meta=\'{esc(meta)}\' data-json="/dados/filtro-deb.json" data-base="/debentures/" data-nomes=\'{esc(nomes)}\' '
             f'data-cols="txi,anos,dur,vol" data-padrao="txi" data-ordem="vol">'
             f'<div class="f-lin"><label>Debêntures<select id="f-univ"><option value="todas">Todas</option><option value="ibov">Só isentas de IR</option></select></label>'
             f'<label>Indexador<select id="f-setor"><option value="">Todos</option>{"".join(f"<option>{IDX[i][0]}</option>" for i in ORDEM)}</select></label></div>'
             f'<div id="f-regras"></div>'
             f'<div class="f-lin"><label>Adicionar filtro<select id="f-add"><option value="">Escolha um indicador…</option>{opcoes}</select></label></div>'
             f'<p class="sm">Atalhos: ' + " ".join(f'<button type="button" class="chip f-at" data-q="{q}">{esc(r)}</button>' for r, q in atalhos) +
             ' <button type="button" class="chip f-at" data-q="">Limpar</button></p>'
             f'<p class="f-tot" id="f-tot" aria-live="polite"></p>'
             f'<div class="tw"><table class="tb tb-t" id="f-tab"><thead></thead><tbody></tbody></table></div>'
             f'<p class="sm"><button type="button" class="btn" id="f-csv">Baixar resultado (CSV)</button> '
             f'<button type="button" class="btn" id="f-link">Copiar link deste filtro</button> <span id="f-msg" class="sm"></span></p>'
             f'<p class="sm">Toque no título de uma coluna para ordenar. Dados da ANBIMA e do SND. Sem recomendação de investimento.</p>'
             f'<noscript><p>O filtro precisa de JavaScript. A lista completa está em <a href="/debentures/">Debêntures</a>.</p></noscript></section>'
             f'<script src="/filtro.js?v={gs.CSS_V}" defer></script>')
    return gs.pagina(B, "/debentures/filtro/", "Filtro de debêntures por taxa, prazo, isenção de IR e liquidez",
                     "Filtre as debêntures por indexador (IPCA+, CDI+, prefixadas), taxa indicativa, prazo, duration, isenção de IR e volume negociado.",
                     corpo, "/debentures/")


def dados_carteira(B) -> dict:
    out = {}
    D = carregar(B)
    for c in codigos(B):
        y = resumo(B, c)
        if not y["pu"]:
            continue
        out[c] = {"n": y["emp"][:40], "t": "deb", "u": url(c), "s": IDX[y["idx"]][0], "p": round(y["pu"], 2), "dy": None, "r12": 0, "pv": [], "m": {}, "d": [],
                  "isen": 1 if y["isenta"] else 0}
        # variação do dia: PU anterior; juros e amortizações pagos no intervalo voltam como "px" (o PU cai o valor pago)
        h = D["hist"].get(c) or []
        if len(h) >= 2 and h[-1][0] == D["data"] == B.ult_pregao and h[-2][2] and h[-1][2]:
            px = sum(e[4] or 0 for e in D["agenda"] if e[2] == c and h[-2][0] < e[0] <= h[-1][0])
            if abs((h[-1][2] + px) / h[-2][2] - 1) < 0.1:
                out[c]["pa"] = round(h[-2][2], 2)
                if px:
                    out[c]["px"] = round(px, 6)
    return out


def gerar_debentures(B, saida, paginas: list, escrever) -> list:
    if not carregar(B)["hoje"]:
        return []
    cods = codigos(B)
    pags = [("/debentures/", pg_lista(B, cods)), ("/debentures/isentas/", pg_isentas(B, cods)), ("/debentures/agenda/", pg_agenda(B, cods)),
            ("/debentures/filtro/", pg_filtro(B, cods))]
    for slug, titulo, idxs, tit_pg in GRUPOS_PG:
        pags.append((f"/debentures/{slug}/", pg_grupo(B, cods, slug, titulo, idxs, tit_pg)))
    for caminho, html in pags:
        escrever(saida, caminho, html)
        paginas.append(caminho)
    escrever(saida, "/dados/filtro-deb.json", dados_filtro(B, cods))
    for c in cods:
        escrever(saida, url(c), pg_deb(B, c))
        paginas.append(url(c))
    return cods
