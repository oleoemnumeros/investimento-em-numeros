"""Páginas de BDRs: lista, página de cada BDR, filtro e rankings. Usa as mesmas funções das ações (gerar_site.py).

Cotação, proventos e liquidez: B3, em reais por BDR. Balanço: SEC, em dólares. Os múltiplos (P/L, P/VP, EV/EBITDA…) são
calculados em dólar: preço da BDR × proporção ÷ dólar PTAX do dia = preço de 1 ação lá fora, vezes as ações em circulação.
"""
from __future__ import annotations

import datetime as dt

import gerar_site as gs
from gerar_site import (MESES, brl, brl_abrev, chip, data_br, esc, mult, nf, pct, quartos, ltm, ultimo_ate, var_pct)

TIPOS = {"DRN": "não patrocinada", "DR1": "patrocinada nível I", "DR2": "patrocinada nível II", "DR3": "patrocinada nível III"}
LIQ_RANKING_BDR = 1e6   # R$ por dia
SEC_FORM = {"10-K": ("RELATÓRIO ANUAL", "an"), "10-K/A": ("RELATÓRIO ANUAL", "an"), "20-F": ("RELATÓRIO ANUAL", "an"), "20-F/A": ("RELATÓRIO ANUAL", "an"),
            "40-F": ("RELATÓRIO ANUAL", "an"), "10-Q": ("TRIMESTRAL", "tr"), "8-K": ("COMUNICADO", "cm"), "6-K": ("COMUNICADO", "cm"),
            "DEF 14A": ("ASSEMBLEIA", "as")}
ITENS_8K = {"1.01": "acordo relevante", "1.02": "fim de acordo relevante", "1.03": "falência ou recuperação", "2.01": "compra ou venda de ativos",
            "2.02": "resultados", "2.03": "nova dívida", "2.05": "reestruturação", "2.06": "baixa contábil (impairment)",
            "3.01": "aviso de deslistagem", "3.02": "venda de ações", "3.03": "mudança nos direitos dos acionistas",
            "4.01": "troca de auditor", "4.02": "balanço anterior não confiável", "5.02": "diretoria ou conselho", "5.03": "estatuto ou ano fiscal",
            "5.07": "votação em assembleia", "7.01": "divulgação ao mercado", "8.01": "outros eventos", "9.01": "anexos"}


def usd_abrev(v: float, moeda: str = "USD") -> str:
    return brl_abrev(v) if moeda == "BRL" else brl_abrev(v).replace("R$", "US$")


def sim(moeda: str) -> str:
    return "R$" if moeda == "BRL" else "US$"


def rot_tri(fim: str) -> str:
    """Trimestre fiscal pelo mês em que termina (empresas americanas fecham trimestres em meses variados)."""
    return f"{MESES[int(fim[5:7]) - 1]}/{fim[2:4]}"


def fmt_razao(r: float) -> str:
    return nf(r, 0) if abs(r - round(r)) < 1e-9 else nf(r, 2)


def frase_razao(info: dict, preco: float | None, fx: float | None, data: str) -> str:
    r, us = info.get("razao"), info.get("ticker_us")
    if not r or not us:
        return ""
    eq = (f"{fmt_razao(r)} BDRs = 1 ação {esc(us)}" if r >= 1 else f"1 BDR = {fmt_razao(1 / r)} ações {esc(us)}")
    imp = ""
    if preco and fx:
        imp = (f' · pelo fechamento da BDR e o dólar PTAX de {brl(fx, 4)}, a ação {esc(us)} sai por <strong>US$ {nf(preco * r / fx, 2)}</strong>'
               f' <span class="sm">(conta com a proporção; não é a cotação de lá)</span>')
    return f'<p class="ibov-linha">Proporção: <strong>{eq}</strong>{imp}</p>'


def chip_bdrx(B, tk):
    if not B.bdrx:
        return ""
    if tk not in B.bdrx:
        return ""
    ordem = sorted(B.bdrx, key=lambda t: -B.bdrx[t])
    return (f'<p class="ibov-linha">Peso no índice BDRX: <strong>{pct(B.bdrx[tk], 2)}</strong> ({ordem.index(tk) + 1}º de {len(B.bdrx)}) · '
            f'carteira da B3 de {esc(B.bdrx_data)}</p>')


def tickers_bdr(B) -> list:
    lim = (dt.date.fromisoformat(B.ult_pregao) - dt.timedelta(days=30)).isoformat()
    return sorted(tk for tk, c in B.tk_emp.items() if c.startswith("BDR:") and not tk.startswith("$") and B.serie(tk) and B.serie(tk)[-1][0] >= lim)


def principal_bdr(B, chave):
    """BDR mais negociada do emissor (ex.: GOGL34 e GOGL35 → a de maior volume)."""
    tks = [t for t, c in B.tk_emp.items() if c == chave and not t.startswith("$") and B.serie(t)]
    return max(tks, key=lambda t: sum(l[5] for l in B.serie(t)[-60:])) if tks else None


def ind_bdr(B, chave):
    return gs.indicadores_cache(B, chave) if chave in B.bal else None


# ---------------------------------------------------------------- página da BDR
def pg_bdr(B, tk: str) -> str:
    chave = B.tk_emp[tk]
    e = B.emp[chave]
    info = e.get("info") or {}
    cod = e["bdr"]
    s = B.serie_ajustada(tk)
    ult = B.ultimo(tk)
    preco = ult[4] if ult else None
    hoje_var = (s[-1][1] / s[-2][1] - 1) * 100 if len(s) >= 2 and s[-2][1] else None
    fx = B.dolar(B.ult_pregao)
    ind = ind_bdr(B, chave)
    hist = gs.historico_pl(B, chave, 10) if ind else []
    tot12, dy = B.dy12(tk)
    us = info.get("ticker_us")
    tipo = TIPOS.get(info.get("tipo") or "", "")
    moeda = info.get("moeda") or "USD"
    reais = moeda == "BRL"

    hero = f"""<section class="cd hero"><div>
<p class="eyebrow">BDR{' ' + tipo if tipo else ''} · {esc(e['setor'] or 'setor não informado')}{' · ' + esc(us) + ' nos EUA' if us else ''}</p>
<h1>{esc(tk)} <span>{esc(e['nome'])}</span></h1>
<div class="preco"><strong>{brl(preco) if preco else '–'}</strong>{f'<span class="{"up" if hoje_var > 0 else "dn"}">{"▲" if hoje_var > 0 else "▼"} {pct(abs(hoje_var), 1)} no dia</span>' if hoje_var else ''}</div>
<div class="chips">{chip(var_pct(s, 30), 'mês')}{chip(var_pct(s, 365), '12 meses')}<span class="chip">fechamento de {data_br(ult[0]) if ult else '–'}</span></div>
{frase_razao(info, preco, fx, B.ult_pregao)}{chip_bdrx(B, tk)}
</div><div class="acoes-btn"><button type="button" class="btn" data-carteira="{esc(tk)}">+ Minha carteira</button></div></section>"""

    graf = (f'<section class="cd"><div class="cab"><h2>Cotação</h2>{gs.seletor_periodo()}</div>'
            f'<p class="sm">Fechamento da BDR na B3, em R$, ajustado por desdobramentos e grupamentos. Reflete a ação lá fora e o dólar.</p>'
            f'{gs.graficos_periodo(s, f"Cotação de {tk}", "Preço (R$ por BDR)")}</section>') if s else ""

    if ind:
        fin = ind["fin"]
        it = [("P/L", mult(ind["pl_x"])), ("P/VP", mult(ind["pvp"])), ("ROE", pct(ind["roe"])), ("Margem líquida", pct(ind["ml"]))]
        if not fin:
            it[2:2] = [("EV/EBITDA", mult(ind.get("ev_ebitda"))), ("Dív. líq./EBITDA", mult(ind.get("dl_ebitda")))]
            it.append(("Margem EBITDA", pct(ind.get("mebitda"))))
        it.append(("DY 12 meses", pct(dy)))
        it.append(("Valor de mercado", usd_abrev(ind["vm"], moeda)))
        tiles = "".join(f'<div class="ind"><p>{n}</p><strong>{v}</strong></div>' for n, v in it)
        nota = ((f'Múltiplos em reais (a empresa publica o balanço em reais): preço da BDR em {data_br(B.ult_pregao)} × {fmt_razao(info["razao"])}, ' if reais else
                 f'Múltiplos em dólar: preço da BDR em {data_br(B.ult_pregao)} × {fmt_razao(info["razao"])} ÷ dólar PTAX ({brl(fx, 4)}), ')
                + f'com o balanço entregue à SEC até o trimestre encerrado em {rot_tri(ind["fim"])} (12 meses). '
                f'Dividend yield: dividendos por BDR informados pela B3 nos últimos 12 meses ÷ preço da BDR.'
                + (" Empresa financeira: EBITDA e dívida líquida não se aplicam." if fin else ""))
        pv0 = B.proventos(tk)
        ini_pv = min(x["com"] for x in pv0) if pv0 else "9999"   # a B3 só tem os proventos recentes das BDRs
        hist_dy = [(h[0], B.dy12(tk, h[0])[1]) for h in hist if h[0] >= ini_pv]
        termos = (gs.termometro(ind["pl_x"], hist, "P/L")
                  + gs.termometro(ind["pvp"], hist, "P/VP", fmt=lambda v: mult(v, 2), chave=2)
                  + ("" if fin else gs.termometro(ind.get("ev_ebitda"), hist, "EV/EBITDA", chave=3, hi=100)
                     + gs.termometro(ind.get("dl_ebitda"), hist, "Dív. líq./EBITDA", chave=4, lo=-20, hi=20))
                  + gs.termometro(dy, hist_dy, "Dividend yield (12m)", fmt=pct, lo=-0.01, hi=60, alto_bom=True))
        indic = (f'<section class="cd"><h2>Indicadores</h2><p class="sm">{nota}</p><div class="inds">{tiles}</div>'
                 + (f'<h3 class="termo-tit">Termômetros: hoje contra a história da própria empresa</h3>'
                    f'<p class="sm">Cada barra vai do menor ao maior valor mensal dos últimos 10 anos; o traço é hoje. '
                    f'Verde: múltiplo baixo, dívida baixa ou dividendo alto em relação ao passado da própria empresa. '
                    f'Não diz se a BDR está barata ou cara; empresas mudam com o tempo.</p>{termos}' if termos else "")
                 + '</section>')
    else:
        motivo = ("a empresa não publica balanço em dólar na SEC (ex.: publica em outra moeda)" if info.get("cik")
                  else "não foi possível ligar a BDR à empresa na SEC")
        indic = (f'<section class="cd"><h2>Indicadores</h2><p class="sm">Sem indicadores: {motivo}. '
                 f'A página mostra a cotação e os dividendos da BDR na B3.</p>'
                 f'<div class="inds"><div class="ind"><p>DY 12 meses</p><strong>{pct(dy)}</strong></div></div></section>')

    hgraf = ""
    if len(hist) >= 12:
        vals = sorted(h[1] for h in hist if h[1] and h[1] > 0)
        teto = vals[len(vals) // 2] * 4 if vals else None
        gpl = gs.svg_linha([(h[0], h[1]) for h in hist if h[1] and h[1] > 0], f"P/L mensal de {e['nome']}", cor="#1d4e89", rot_y=lambda v: nf(v, 1), teto=teto, media=True, titulo_y="P/L (vezes)")
        gpv = gs.svg_linha([(h[0], h[2]) for h in hist if h[2]], f"P/VP mensal de {e['nome']}", cor="#1d4e89", rot_y=lambda v: nf(v, 2), media=True, titulo_y="P/VP (vezes)")
        hgraf = (f'<div class="g2"><section class="cd"><h2>P/L ao longo do tempo</h2><p class="sm">Último pregão de cada mês, {"em reais" if reais else "em dólar"}, com o balanço conhecido na data. Meses com prejuízo ou P/L muito alto ficam de fora. Tracejado: média do período.</p>{gpl}</section>'
                 f'<section class="cd"><h2>P/VP ao longo do tempo</h2><p class="sm">Último pregão de cada mês. Tracejado: média do período.</p>{gpv}</section></div>')

    # calculadoras: LPA e VPA em reais por BDR (dólar de hoje ÷ proporção)
    calc = gs.calculadoras(B, tk, chave, gs.ind_por_papel(B, chave, ind), preco) if ind else ""
    calc = (calc.replace("por ação", "por BDR").replace("Dividendos + JCP", "Dividendos").replace("desta ação", "desta BDR")
            .replace("2025 pode incluir antecipações de dezembro por causa da nova tributação. ", "")
            .replace("divididos pelas ações em circulação", f"divididos pelas ações em circulação e convertidos para 1 BDR ({'÷' if reais else '× dólar PTAX ÷'} {fmt_razao(info['razao'])})" if info.get("razao") else "divididos pelas ações em circulação")
            .replace("(controladores)", "(SEC)"))

    anual = gs.historico_anual(B, chave, e["nome"], moeda=sim(moeda)) if ind else ""
    res = resultados(B, chave, moeda) if ind else ""

    pv = B.proventos(tk)
    prov = ""
    if pv:
        linhas = "".join(f'<tr><td>{esc(gs.tipo_prov(x["tipo"]))}</td><td>{data_br(x["com"])}</td><td>{data_br(x["pag"]) or "–"}</td><td>{nf(x["valor"], 4)}</td></tr>' for x in pv[:12])
        prov = (f'<section class="cd"><h2>Dividendos</h2><p class="sm">Total com data-com nos últimos 12 meses: <strong>{brl(tot12, 2)} por BDR</strong>. '
                f'Fonte: B3 (valor em reais por BDR).</p>'
                f'<div class="tw"><table class="tb"><thead><tr><th>Tipo</th><th>Data-com</th><th>Pagamento</th><th>R$/BDR</th></tr></thead><tbody>{linhas}</tbody></table></div>'
                f'<p class="sm">A B3 informa os proventos das BDRs dos últimos anos. Nas empresas americanas, o valor por BDR costuma vir já descontado dos 30% de imposto retidos nos EUA.</p></section>')
    cal_pag = gs.calendario_pagamentos(pv, B.ult_pregao, "BDR")
    cal = gs.calendario_proventos(pv, B.ult_pregao).replace("dividendos ou JCP", "dividendos").replace("a empresa declarou", "a BDR teve")
    barras = (gs.barras_proventos(B, tk, pv, B.ult_pregao).replace("por ação", "por BDR").replace("Dividendos + JCP", "Dividendos")
              .replace("R$ por ação", "R$ por BDR"))
    duas = (f'{anual}{res}<div class="g2">{prov}{cal_pag or cal}</div>{cal if cal_pag else ""}{barras}') if anual or res or prov else ""

    docs = documentos_sec(B, chave)
    sobre = sobre_bdr(B, tk, chave)
    pares = pares_bdr(B, chave)
    outros = [t for t, c in B.tk_emp.items() if c == chave and t != tk and not t.startswith("$") and B.serie(t)]
    ohtml = (f'<p class="sm">Outras BDRs da mesma empresa: ' + " · ".join(f'<a href="/bdrs/{t.lower()}/">{t}</a>' for t in sorted(outros)) + "</p>") if outros else ""
    corpo = (f'<p class="sm migalha"><a href="/bdrs/">BDRs</a> › {esc(tk)}</p>{hero}{sobre}<div class="g2">{graf}{indic}</div>{hgraf}{calc}{duas}{docs}{pares}{ohtml}')
    desc = (f"{tk} ({e['nome']}): cotação da BDR, proporção, P/L, P/VP, dividendos, resultados trimestrais e comunicados à SEC. Dados da B3 e da SEC.")
    return gs.pagina(B, f"/bdrs/{tk.lower()}/", f"{tk}: BDR da {e['nome']}, cotação, indicadores e dividendos", desc, corpo, "/bdrs/")


def resultados(B, chave, moeda="USD") -> str:
    b = B.bal.get(chave) or {}
    qs = quartos(b.get("q") or {})[-8:][::-1]
    if not qs:
        return ""
    fin = b.get("fin")
    ba = lambda x: "–" if x is None else usd_abrev(x, moeda).replace("US$ ", "").replace("R$ ", "")
    col = []
    for fim, v in qs:
        _, bal = ultimo_ate(b.get("bal") or {}, fim)
        bal = bal or {}
        _, l12 = ltm(b.get("q") or {}, fim)
        ebitda = v.get("ebit", 0) + v.get("da", 0) if "ebit" in v else None
        e12 = (l12.get("ebit", 0) + l12.get("da", 0)) if l12 and "ebit" in l12 else None
        luc = v.get("lucro_ctrl", v.get("lucro"))
        rec = v.get("receita")
        dl = (bal.get("divida", 0) - bal.get("caixa", 0)) if bal and not fin else None
        pl = bal.get("pl_ctrl", bal.get("pl"))
        l12luc = l12.get("lucro_ctrl", l12.get("lucro")) if l12 else None
        m = lambda a, c: a / c * 100 if a is not None and c else None
        col.append({
            "Receita": ba(rec),
            "Lucro bruto": ba(v.get("bruto")) if "bruto" in v else "–",
            "Margem bruta": pct(m(v.get("bruto"), rec)) if "bruto" in v else "–",
            "Lucro operacional (EBIT)": ba(v.get("ebit")) if "ebit" in v else "–",
            "EBITDA": ba(ebitda),
            "Margem EBITDA": pct(m(ebitda, rec)),
            "Lucro líquido": ba(luc),
            "Margem líquida": pct(m(luc, rec)),
            "Caixa e aplicações": ba(bal.get("caixa")) if bal else "–",
            "Dívida bruta": ba(bal.get("divida")) if bal else "–",
            "Dívida líquida": ba(dl),
            "Dív. líq./EBITDA (12m)": mult(dl / e12, 2) if dl is not None and e12 and e12 > 0 else "–",
            "Patrimônio líquido": ba(pl),
            "ROE (12m)": pct(l12luc / pl * 100) if l12luc is not None and pl and pl > 0 else "–",
        })
    linhas_ok = ["Receita", "Lucro líquido", "Margem líquida", "Patrimônio líquido", "ROE (12m)"] if fin else list(col[0])
    sep = {"Lucro líquido", "Caixa e aplicações", "Patrimônio líquido"}
    cab = f"<th>{sim(moeda)}</th>" + "".join(f"<th>tri até {rot_tri(f)}</th>" for f, _ in qs)
    corpo_t = "".join(f'<tr{" class=sep" if r in sep else ""}><td>{r}</td>' + "".join(f"<td>{c[r]}</td>" for c in col) + "</tr>" for r in linhas_ok)
    return (f'<section class="cd"><h2>Resultados trimestrais</h2><p class="sm">{"Em reais" if moeda == "BRL" else "Em dólares"}, como a empresa entregou à SEC. Lucro atribuído aos acionistas; '
            f'saldos no fim de cada trimestre; "12m" = últimos 12 meses. O 4º trimestre fiscal sai da diferença entre o ano e os 9 meses. '
            f'Dívida: empréstimos e títulos de dívida (sem arrendamentos).{" Empresa financeira: EBITDA e dívida não se aplicam." if fin else ""} '
            f'Arraste para o lado para ver os trimestres anteriores.</p>'
            f'<div class="tw"><table class="tb tb-t"><thead><tr>{cab}</tr></thead><tbody>{corpo_t}</tbody></table></div></section>')


def documentos_sec(B, chave) -> str:
    docs = (B.bal.get(chave) or {}).get("docs") or []
    if not docs:
        return ""
    itens, n = "", 0
    for data, form, items, desc, link in docs[:40]:
        tag, cls = SEC_FORM.get(form, (form, "cm"))
        if form == "8-K":
            nomes = [ITENS_8K[i] for i in items.split(",") if i in ITENS_8K and i != "9.01"]
            if "2.02" in items.split(","):
                tag, cls = "RESULTADOS", "tr"
            titulo = f"8-K: {', '.join(nomes)}" if nomes else "8-K"
        elif form in ("10-Q",):
            titulo = "Relatório trimestral (10-Q)"
        elif form.startswith(("10-K", "20-F", "40-F")):
            titulo = f"Relatório anual ({form})"
        elif form == "DEF 14A":
            titulo = "Convocação e propostas da assembleia (proxy, DEF 14A)"
        else:
            titulo = f"{form}{': ' + desc if desc and desc != form else ''}"
        oculto = " hidden" if n >= 5 else ""
        n += 1
        itens += (f'<li data-cat="{cls}"{oculto}><span class="dt">{data_br(data)}</span><span class="tag {cls}">{tag}</span>'
                  f'<a class="tit" href="{esc(link)}" rel="nofollow noopener">{esc(titulo)}</a></li>')
    return (f'<section class="cd"><div class="cab"><div><h2>Comunicados e relatórios à SEC</h2><p class="sm">Documentos entregues pela empresa à SEC, em inglês, do mais recente ao mais antigo</p></div>'
            f'<div class="seg" role="group" aria-label="Filtrar documentos"><button type="button" class="on" data-filtro="">Todos</button>'
            f'<button type="button" data-filtro="tr">Resultados</button><button type="button" data-filtro="an">Anuais</button>'
            f'<button type="button" data-filtro="cm">Comunicados</button></div></div><ul class="docs">{itens}</ul>'
            f'<p class="sm">Toque no título para abrir o documento na SEC. 8-K é o comunicado de fato relevante das empresas americanas.</p>'
            f'<button type="button" class="btn on mais" data-mais{"" if n > 5 else " hidden"}>Ver mais</button></section>')


def sobre_bdr(B, tk, chave) -> str:
    e = B.emp[chave]
    info = e.get("info") or {}
    itens = [("Empresa", esc(e["nome"])),
             ("Ação lá fora", esc(info["ticker_us"])) if info.get("ticker_us") else None,
             ("Proporção", (f"{fmt_razao(info['razao'])} BDRs = 1 ação" if info["razao"] >= 1 else f"1 BDR = {fmt_razao(1 / info['razao'])} ações")) if info.get("razao") else None,
             ("Tipo de BDR", esc(TIPOS.get(info.get("tipo") or "", info.get("tipo") or ""))) if info.get("tipo") else None,
             ("Setor", esc(e["setor"]) + (f' <span class="sm">({esc(info["sic_desc"].lower())}, pela SEC)</span>' if info.get("sic_desc") else "")) if e.get("setor") else None,
             ("Balanço", "em reais" if info.get("moeda") == "BRL" else "em dólares") if info.get("razao") else None,
             ("Listada na B3 desde", esc(info["listagem"])) if info.get("listagem") and not info["listagem"].startswith("31/12/9999") else None,
             ("Site", f'<a href="{esc(info["site"] if info["site"].startswith("http") else "https://" + info["site"])}" rel="noopener nofollow">{esc(info["site"].split("//")[-1].rstrip("/"))}</a>') if info.get("site") else None,
             ("Cadastro na SEC", f'<a href="https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&amp;CIK={int(info["cik"]):010d}" rel="noopener nofollow">CIK {info["cik"]}</a>') if info.get("cik") else None]
    ficha = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in (x for x in itens if x))
    expl = ("<p class=\"resumo\">BDR (Brazilian Depositary Receipt) é um recibo negociado na B3, em reais, que representa ações de uma empresa listada fora do Brasil. "
            "O preço acompanha a ação lá fora convertida pelo dólar, na proporção definida pela B3. Na BDR não patrocinada, quem emite é uma instituição "
            "depositária, sem participação da empresa.</p>")
    return (f'<details class="cd sobre"><summary><h2>Sobre a BDR</h2><span class="sm">empresa, proporção e tipo</span></summary>{expl}'
            f'<dl class="ficha">{ficha}</dl><p class="sm">Dados da B3 (cadastro de BDRs) e da SEC.</p></details>')


def pares_bdr(B, chave) -> str:
    e = B.emp[chave]
    if not e["setor"]:
        return ""
    pares = sorted((c for c, x in B.emp.items() if c.startswith("BDR:") and x["setor"] == e["setor"] and c != chave and ind_bdr(B, c)),
                   key=lambda c: -(ind_bdr(B, c) or {}).get("vm", 0))[:6]
    if not pares:
        return ""
    linhas = ""
    for c in [chave] + pares:
        i = ind_bdr(B, c)
        t = principal_bdr(B, c)
        if not i or not t:
            continue
        nome = f'<strong>{esc(t)}</strong>' if c == chave else f'<a href="/bdrs/{t.lower()}/">{esc(t)}</a>'
        linhas += (f'<tr{" class=hl" if c == chave else ""}><td>{nome}<br><span class="sm">{esc(B.emp[c]["nome"][:28])}</span></td><td>{mult(i["pl_x"])}</td><td>{mult(i["pvp"])}</td>'
                   f'<td>{mult(i.get("ev_ebitda"))}</td><td>{pct(i["roe"])}</td><td>{pct(B.dy12(t)[1])}</td><td>{usd_abrev(i["vm"], B.emp[c]["info"].get("moeda"))}</td></tr>')
    return (f'<section class="cd"><h2>Comparação com o setor</h2><p class="sm">{esc(e["setor"])} · outras BDRs do mesmo setor na B3, mesmo dia de preço</p>'
            f'<div class="tw"><table class="tb"><thead><tr><th class="nm">BDR</th><th>P/L</th><th>P/VP</th><th>EV/EBITDA</th><th>ROE</th><th>DY 12m</th><th>Valor de mercado</th></tr></thead>'
            f'<tbody>{linhas}</tbody></table></div></section>')


# ---------------------------------------------------------------- lista
def linha_bdr(B, tk, pos=None):
    chave = B.tk_emp[tk]
    i = ind_bdr(B, chave)
    s = B.serie(tk)
    dia = (s[-1][4] / s[-2][4] - 1) * 100 if len(s) >= 2 and s[-2][4] else None
    us = (B.emp[chave].get("info") or {}).get("ticker_us")
    return (f'<tr>{f"<td>{pos}</td>" if pos else ""}<td class="nm"><a href="/bdrs/{tk.lower()}/"><strong>{tk}</strong></a><br><span class="sm">{esc(B.emp[chave]["nome"][:34])}{" · " + esc(us) if us else ""}</span></td>'
            f'<td>{brl(s[-1][4])}</td><td class="{"up" if (dia or 0) > 0 else "dn" if (dia or 0) < 0 else ""}">{pct(dia, 1, True)}</td>'
            f'<td>{mult(i["pl_x"]) if i else "–"}</td><td>{mult(i["pvp"]) if i else "–"}</td><td>{pct(B.dy12(tk)[1])}</td>'
            f'<td>{usd_abrev(i["vm"], B.emp[chave]["info"].get("moeda")) if i else "–"}</td></tr>')


CAB_BDR = "<th class=nm>BDR</th><th>Preço</th><th>Dia</th><th>P/L</th><th>P/VP</th><th>DY 12m</th><th>Valor de mercado</th>"


def pg_lista(B, bdrs: list) -> str:
    fx0 = B.dolar(B.ult_pregao) or 1.0
    def vm(tk):
        c = B.tk_emp[tk]
        v = (ind_bdr(B, c) or {}).get("vm") or 0
        return v / fx0 if B.emp[c]["info"].get("moeda") == "BRL" else v
    def liq(tk):
        return sum(l[5] for l in B.serie(tk)[-21:])
    ordem = sorted(bdrs, key=lambda tk: (-vm(tk), -liq(tk)))
    # altas e baixas do dia entre as BDRs com giro de pelo menos R$ 1 milhão
    com_dia = []
    for tk in bdrs:
        sr = B.serie(tk)
        if len(sr) >= 2 and sr[-2][4] and sr[-1][5] > 1e6:
            com_dia.append(((sr[-1][4] / sr[-2][4] - 1) * 100, tk))
    lista = lambda xs: "".join(f'<li><a href="/bdrs/{t.lower()}/"><strong>{t}</strong></a><span class="sm">{esc(B.emp[B.tk_emp[t]]["nome"][:24])}</span>'
                               f'<span class="{"up" if v > 0 else "dn"}">{pct(v, 1, True)}</span></li>' for v, t in xs)
    altas, baixas = sorted(com_dia, reverse=True)[:6], sorted(com_dia)[:6]
    fx = B.dolar(B.ult_pregao)
    com_ind = sum(1 for tk in bdrs if ind_bdr(B, B.tk_emp[tk]))
    tab = "".join(linha_bdr(B, tk) for tk in ordem)
    liq_min = "R$ " + (nf(B.bdr_liq / 1e6, 1) + " milhão" if B.bdr_liq >= 1e6 else nf(B.bdr_liq / 1e3, 0) + " mil")
    corpo = (f'<section class="cd hero"><div><p class="eyebrow">BDRs</p><h1>BDRs na B3: empresas de fora negociadas em reais</h1>'
             f'<p class="lede">{len(bdrs)} BDRs de empresas com pelo menos {liq_min} negociados por dia, do maior valor de mercado para o menor. '
             f'Fechamento de {data_br(B.ult_pregao)}; dólar PTAX de {brl(fx, 4) if fx else "–"}.</p>'
             f'<p class="sm"><a href="/bdrs/filtro/">Filtro de BDRs</a> · <a href="/bdrs/rankings/">Rankings de BDRs</a></p></div></section>'
             f'<section class="cd busca-grande"><h2>Buscar uma BDR</h2><label class="sm" for="busca2">Digite o código (ex.: AAPL34) ou o nome da empresa</label>'
             '<div class="bg-in"><input id="busca2" type="search" placeholder="Ex.: AAPL34, Microsoft, Nvidia" autocomplete="off" data-indice="/busca.json" data-res="busca2-res" data-so-acoes></div>'
             '<ul id="busca2-res" class="busca-res fixo"></ul></section>'
             f'<div class="g2"><section class="cd"><h2>Maiores altas do dia</h2><ul class="mini">{lista(altas)}</ul></section>'
             f'<section class="cd"><h2>Maiores baixas do dia</h2><ul class="mini">{lista(baixas)}</ul></section></div>'
             f'<section class="cd"><h2>Todas as BDRs com página</h2><p class="sm">P/L, P/VP e valor de mercado em dólar, com o balanço da SEC ({com_ind} empresas); '
             f'dividend yield em reais, com os dividendos por BDR da B3. Só BDRs com giro acima de R$ 1 milhão entram nas altas e baixas.</p>'
             f'<div class="tw"><table class="tb"><thead><tr>{CAB_BDR}</tr></thead><tbody>{tab}</tbody></table></div></section>'
             f'<section class="cd texto"><h2>O que é BDR</h2>'
             f'<p>BDR (Brazilian Depositary Receipt) é um recibo negociado na B3, em reais, que representa ações de empresas listadas fora do Brasil, '
             f'como Apple, Microsoft e Nvidia. Cada BDR equivale a uma fração (ou a um múltiplo) da ação original, numa proporção definida na emissão; '
             f'por isso o preço da BDR acompanha a ação lá fora e o dólar.</p>'
             f'<p>Nesta seção, os indicadores de cada empresa são calculados em dólar com o balanço que ela entrega à SEC, a comissão de valores dos Estados Unidos, '
             f'e o preço da BDR convertido pela proporção e pelo dólar PTAX do Banco Central. Os dividendos são os informados pela B3, em reais por BDR. '
             f'Empresas que publicam balanço em outra moeda aparecem só com cotação e dividendos.</p>'
             f'<p class="sm">Sem recomendação de investimento.</p></section>')
    return gs.pagina(B, "/bdrs/", "BDRs: cotação, P/L, P/VP e dividendos das empresas de fora na B3",
                     "Lista das BDRs negociadas na B3 com preço, variação, P/L, P/VP, dividend yield e valor de mercado, com balanços da SEC.", corpo, "/bdrs/")


# ---------------------------------------------------------------- tudo
def gerar_bdrs(B, saida, paginas: list, escrever) -> list:
    bdrs = tickers_bdr(B)
    if not bdrs:
        return []
    escrever(saida, "/bdrs/", pg_lista(B, bdrs))
    paginas.append("/bdrs/")
    escrever(saida, "/bdrs/filtro/", gs.pg_filtro(B, bdrs, bdr=True))
    escrever(saida, "/dados/filtro-bdr.json", gs.dados_filtro(B, bdrs, indice=B.bdrx))
    paginas.append("/bdrs/filtro/")
    lr = gs.dados_rankings(B, bdrs, liq_min=LIQ_RANKING_BDR)
    cfg = {"liq_txt": "R$ 1 milhão", "liq_filtro": 1}
    escrever(saida, "/bdrs/rankings/", gs.pg_rankings(B, lr, bdr=cfg))
    paginas.append("/bdrs/rankings/")
    for R in gs.RANKINGS:
        escrever(saida, f"/bdrs/rankings/{R['slug']}/", gs.pg_ranking(B, lr, R, bdr=cfg))
        paginas.append(f"/bdrs/rankings/{R['slug']}/")
    for tk in bdrs:
        escrever(saida, f"/bdrs/{tk.lower()}/", pg_bdr(B, tk))
        paginas.append(f"/bdrs/{tk.lower()}/")
    return bdrs
