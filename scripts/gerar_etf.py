"""Páginas de ETFs: lista por grupo, página de cada ETF, filtro e rankings; e a linha "está em N ETFs" na página das ações.

Tudo com dados da B3 (os ETFs não aparecem nos dados abertos da CVM): cotação, proventos dos que distribuem e, nos ETFs
de ações do Brasil, a carteira do dia do índice que o ETF replica.
"""
from __future__ import annotations

import datetime as dt
import json

import gerar_site as gs
from gerar_site import brl, brl_abrev, chip, data_br, esc, nf, pct, var_pct

GRUPOS = {"acoes": ("Ações do Brasil", "ações brasileiras"), "exterior": ("Exterior", "ações e índices de fora do Brasil"),
          "rf": ("Renda fixa e dólar", "títulos de renda fixa e dólar"), "cripto": ("Criptomoedas", "criptomoedas"),
          "ouro": ("Ouro e commodities", "ouro, prata e commodities")}
ORDEM = ("acoes", "exterior", "rf", "cripto", "ouro")
IR = {"acoes": "Venda com lucro: 15% sobre o ganho (20% no day trade), pago por DARF até o último dia útil do mês seguinte. "
               "Não vale a isenção de vendas até R$ 20 mil por mês das ações. Proventos distribuídos pelo ETF: 15% retidos na fonte.",
      "exterior": "É ETF brasileiro, negociado em reais: segue a regra dos ETFs de ações (15% sobre o lucro na venda, por DARF, sem a isenção "
                  "de R$ 20 mil). Proventos distribuídos: 15% retidos na fonte.",
      "rf": "ETF de renda fixa: o imposto é retido na fonte, com alíquota pelo prazo médio da carteira (25% até 180 dias, 20% até 720 dias, "
            "15% acima disso), não pelo tempo que você fica com as cotas. ETF de debêntures incentivadas segue regras próprias, em geral mais favoráveis.",
      "cripto": "Segue a regra dos ETFs de ações: 15% sobre o lucro na venda, por DARF, sem a isenção de R$ 20 mil.",
      "ouro": "Segue a regra dos ETFs de ações: 15% sobre o lucro na venda, por DARF, sem a isenção de R$ 20 mil."}
LIQ_ALTAS = 500_000


def etfs_com_pagina(B) -> list:
    lim = (dt.date.fromisoformat(B.ult_pregao) - dt.timedelta(days=30)).isoformat()
    return sorted(tk for tk in B.etf if B.serie(tk) and B.serie(tk)[-1][0] >= lim)


def url(tk) -> str:
    return f"/etfs/{tk.lower()}/"


MARCAS = [(r"^ISHARES?\b", "iShares"), (r"^IT ?NOW", "It Now"), (r"^TRE?ND\b|^TREND", "Trend"), (r"^BB ETF", "BB"), (r"^BTGP?\b|^PACTUAL", "BTG Pactual"),
          (r"^INVESTO", "Investo"), (r"HASH", "Hashdex"), (r"^NU", "Nu"), (r"^XPETF|^XP\b", "XP"), (r"^ETF BV", "Buena Vista"), (r"^QR\b", "QR"),
          (r"^ETF BTG", "BTG Pactual")]


def nome(B, tk) -> str:
    """Nome para exibir: correção à mão, ou gestora + índice (ex.: "iShares Ibovespa"), ou o nome curto da B3."""
    import re
    e = B.etf[tk]
    n = e["nome"]
    if n != n.upper():
        return n   # veio corrigido à mão
    marca = next((m for rx, m in MARCAS if re.search(rx, n)), None)
    if marca and e.get("indice"):
        return f"{marca} {e['indice']}"
    return n.title().replace("Etf", "ETF").replace("Bb ", "BB ").replace("Btg", "BTG").replace("Xp", "XP")


_CACHE = {}


def resumo(B, tk) -> dict:
    if tk in _CACHE:
        return _CACHE[tk]
    e = B.etf[tk]
    s = B.serie_ajustada(tk)
    bruta = B.serie(tk)
    preco = bruta[-1][4] if bruta else None
    dia = (s[-1][1] / s[-2][1] - 1) * 100 if len(s) >= 2 and s[-2][1] else None
    ini = s[0][0] if s else None
    ano = B.ult_pregao[:4]
    base_ano = next((p for d, p in reversed(s) if d < f"{ano}-01-01"), None)
    pv = [x for x in B.proventos(tk) if not str(x.get("tipo", "")).upper().startswith(("AMORT", "REST"))]
    lim12 = (dt.date.fromisoformat(B.ult_pregao) - dt.timedelta(days=365)).isoformat()
    tot12 = sum(x["valor"] for x in pv if x["com"] >= lim12)
    liq = sum(l[5] for l in bruta[-21:]) / min(len(bruta), 21) if bruta else None
    anos = lambda n: var_pct(s, 365 * n) if ini and ini <= (dt.date.fromisoformat(B.ult_pregao) - dt.timedelta(days=365 * n - 10)).isoformat() else None   # noqa: E731
    x = {"tk": tk, "nome": nome(B, tk), "cat": e["cat"], "indice": e.get("indice"), "ix": e.get("ix"), "preco": preco, "dia": dia,
         "v1m": var_pct(s, 30), "v6m": var_pct(s, 182), "v12": anos(1), "v36": anos(3), "v60": anos(5),
         "ano": (s[-1][1] / base_ano - 1) * 100 if base_ano and s else None,
         "desde": (s[-1][1] / s[0][1] - 1) * 100 if len(s) > 1 and s[0][1] else None, "ini": ini,
         "tot12": tot12 or None, "dy": tot12 / preco * 100 if tot12 and preco else None, "pv": pv, "liq": liq}
    _CACHE[tk] = x
    return x


def composicao(B, tk):
    """[(ticker, peso %)] da carteira do índice que o ETF replica, e a data da carteira."""
    ix = B.etf[tk].get("ix")
    c = B.etf_ix.get(ix) or {}
    at = c.get("ativos") or {}
    return sorted(at.items(), key=lambda kv: -kv[1]), c.get("data")


def etfs_da_acao(B, tk) -> list:
    """[(etf, peso %)] dos ETFs com página que têm a ação na carteira do índice que replicam."""
    out = []
    for e in etfs_com_pagina(B):
        ix = B.etf[e].get("ix")
        p = ((B.etf_ix.get(ix) or {}).get("ativos") or {}).get(tk) if ix else None
        if p:
            out.append((e, p))
    return sorted(out, key=lambda kv: (-kv[1], -(resumo(B, kv[0])["liq"] or 0)))


def linha_acao(B, tk) -> str:
    """Linha na página da ação: em quantos ETFs ela está e com que peso (pelos índices que os ETFs replicam)."""
    if not getattr(B, "etf", None):
        return ""
    xs = etfs_da_acao(B, tk)
    if not xs:
        return ""
    por_ix = {}   # índice -> (peso, [ETFs do mais negociado ao menos])
    for e, p in xs:
        k = B.etf[e].get("indice") or B.etf[e].get("ix")
        por_ix.setdefault(k, [p, []])[1].append(e)
    itens = []
    for k, (p, es) in sorted(por_ix.items(), key=lambda kv: -len(kv[1][1]))[:3]:
        es = sorted(es, key=lambda t: -(resumo(B, t)["liq"] or 0))
        lk = ", ".join(f'<a href="{url(t)}">{t}</a>' for t in es[:2]) + (f" e mais {len(es) - 2}" if len(es) > 2 else "")
        itens.append(f"{esc(k)} ({pct(p, 1)}: {lk})")
    resto = len(por_ix) - len(itens)
    return (f'<p class="ibov-linha">Está em <strong>{len(xs)} ETF{"s" if len(xs) > 1 else ""}</strong>: {"; ".join(itens)}'
            f'{f"; e em mais {resto} índice{chr(115) if resto > 1 else chr(32).strip()}" if resto else ""} · peso da ação no índice que o ETF replica</p>')


# ---------------------------------------------------------------- página do ETF
def pg_etf(B, tk) -> str:
    x = resumo(B, tk)
    s = B.serie_ajustada(tk)
    g, _ = GRUPOS[x["cat"]]
    hero = f"""<section class="cd hero"><div>
<p class="eyebrow">ETF · {esc(g)}{' · ' + esc(x['indice']) if x['indice'] else ''}</p>
<h1>{esc(tk)} <span>{esc(x['nome'])}</span></h1>
<div class="preco"><strong>{brl(x['preco']) if x['preco'] else '–'}</strong>{f'<span class="{"up" if x["dia"] > 0 else "dn"}">{"▲" if x["dia"] > 0 else "▼"} {pct(abs(x["dia"]), 1)} no dia</span>' if x['dia'] else ''}</div>
<div class="chips">{chip(x['v1m'], 'mês')}{chip(x['v12'], '12 meses')}<span class="chip">fechamento de {data_br(B.ult_pregao)}</span></div>
</div><div class="acoes-btn"><button type="button" class="btn" data-carteira="{esc(tk)}">+ Minha carteira</button></div></section>"""
    graf = (f'<section class="cd"><div class="cab"><h2>Cotação</h2>{gs.seletor_periodo()}</div>'
            f'<p class="sm">Fechamento na B3, ajustado por desdobramentos e grupamentos.</p>'
            f'{gs.graficos_periodo(s, f"Cotação de {tk}", "Preço (R$ por cota)")}</section>') if s else ""
    rent = [("No mês", x["v1m"]), ("6 meses", x["v6m"]), (f"No ano ({B.ult_pregao[:4]})", x["ano"]), ("12 meses", x["v12"]),
            ("3 anos", x["v36"]), ("5 anos", x["v60"]), (f"Desde {data_br(x['ini'])}" if x["ini"] else "Desde o início", x["desde"])]
    tiles = "".join(f'<div class="ind"><p>{n}</p><strong class="{"up" if (v or 0) > 0 else "dn" if (v or 0) < 0 else ""}">{pct(v, 1, True) if v is not None else "–"}</strong></div>'
                    for n, v in rent)
    tiles += f'<div class="ind"><p>Liquidez diária</p><strong>{brl_abrev(x["liq"]) if x["liq"] else "–"}</strong></div>'
    if x["tot12"]:
        tiles += f'<div class="ind"><p>Proventos em 12 meses</p><strong>R$ {nf(x["tot12"], 2)}</strong></div><div class="ind"><p>DY 12 meses</p><strong>{pct(x["dy"])}</strong></div>'
    indic = (f'<section class="cd"><h2>Rentabilidade</h2><p class="sm">Variação do preço na B3 até {data_br(B.ult_pregao)}. '
             f'{"Nos ETFs que reinvestem os proventos (a maioria), é o retorno total. " if not x["tot12"] else "Este ETF distribui proventos: eles não entram na variação do preço. "}'
             f'Liquidez: média negociada por dia no último mês.</p><div class="inds">{tiles}</div></section>')
    corpo = (f'<p class="sm migalha"><a href="/etfs/">ETFs</a> › {esc(tk)}</p>{hero}<div class="g2">{graf}{indic}</div>'
             f'{bloco_dentro(B, x)}{bloco_proventos(B, x)}{bloco_pares(B, x)}'
             f'<section class="cd texto"><h2>Imposto de renda</h2><p>{IR[x["cat"]]}</p><p class="sm">Regra geral para pessoa física; não é recomendação nem consultoria tributária.</p></section>')
    o_que = f" que replica {x['indice']}" if x["indice"] else ""
    desc = (f"{tk} ({x['nome']}), ETF{o_que}: cotação, rentabilidade em 12 meses, 3 e 5 anos, "
            f"{'composição, ' if x['ix'] else ''}liquidez e comparação com ETFs parecidos. Dados da B3.")
    tit = f"{tk}: cotação, rentabilidade{' e composição' if x['ix'] else ''} do ETF {x['nome']}"
    return gs.pagina(B, url(tk), tit, desc, corpo, "/etfs/")


def bloco_dentro(B, x) -> str:
    tk = x["tk"]
    comp, data = composicao(B, tk)
    if comp:
        linhas = ""
        for i, (t, p) in enumerate(comp, 1):
            u = f"/acoes/{t.lower()}/" if t in B.tk_emp and not B.eh_bdr(t) else (f"/fiis/{t.lower()}/" if t in getattr(B, "fii_tk", {}) else "")
            nome_t = (B.emp[B.tk_emp[t]]["nome"] if t in B.tk_emp else (B.fii[B.fii_tk[t]]["nome"] if t in getattr(B, "fii_tk", {}) else ""))
            cel = f'<a href="{u}"><strong>{t}</strong></a>' if u else f"<strong>{t}</strong>"
            linhas += (f'<tr{" hidden" if i > 10 else ""} data-mais-item><td>{i}</td><td class="nm">{cel}<br><span class="sm">{esc(nome_t[:34])}</span></td>'
                       f'<td>{pct(p, 2)}</td><td><i class="barra-peso" style="width:{max(p / comp[0][1] * 100, 2):.0f}%"></i></td></tr>')
        top10 = sum(p for _, p in comp[:10])
        return (f'<section class="cd" id="dentro"><h2>O que tem dentro</h2><p class="sm">{x["indice"]}: carteira do índice na B3 em {esc(data or "–")}, '
                f'com {len(comp)} papéis; os 10 maiores somam {pct(top10, 0)}. O ETF replica o índice, com pequenas diferenças de caixa e de ajuste.</p>'
                f'<div class="tw"><table class="tb comp"><thead><tr><th>#</th><th class="nm">Papel</th><th>Peso</th><th></th></tr></thead><tbody>{linhas}</tbody></table></div>'
                + (f'<button type="button" class="btn on mais" data-mais-tab>Ver todos os {len(comp)}</button>' if len(comp) > 10 else "") + '</section>')
    txt = {"exterior": (f"Replica {x['indice']}. " if x["indice"] else "") + "ETFs de índices de fora em geral compram cotas de um ETF no exterior "
                       "(ou contratos futuros) e não divulgam aqui a lista de ações. A variação em reais junta o índice e o dólar, salvo nos com proteção cambial.",
           "cripto": (f"Investe em {x['indice']}. " if x["indice"] else "Investe em criptomoedas. ") + "A cota sobe e desce com o preço da cripto em dólar "
                     "e com o dólar. Custódia das criptos com instituições especializadas no exterior.",
           "ouro": (f"Acompanha {x['indice'].lower()}. " if x["indice"] else "") + "Em geral, via contratos futuros ou ETFs no exterior; a cota varia com o preço "
                   "internacional e com o dólar.",
           "rf": (f"Investe em {x['indice'].lower()}. " if x["indice"] else "") + "Carteira de títulos de renda fixa; o preço varia com os juros.",
           "acoes": (f"Replica {x['indice']}. " if x["indice"] else "") + "A carteira do índice deste ETF não está disponível nos dados abertos da B3."}[x["cat"]]
    return f'<section class="cd"><h2>O que tem dentro</h2><p>{esc(txt)}</p></section>'


def bloco_proventos(B, x) -> str:
    pv = x["pv"][:12]
    if not pv:
        return ""
    tab = "".join(f'<tr><td>{data_br(p["com"])}</td><td>{data_br(p["pag"]) or "–"}</td><td>{nf(p["valor"], 4)}</td>'
                  f'<td>{pct(p["valor"] / x["preco"] * 100, 2) if x["preco"] else "–"}</td></tr>' for p in pv)
    return (f'<section class="cd"><h2>Proventos</h2><p class="sm">ETF de distribuição: repassa proventos aos cotistas. Valores da B3, em R$ por cota; '
            f'15% de IR retidos na fonte.</p><div class="tw"><table class="tb"><thead><tr><th>Data-com</th><th>Pagamento</th><th>R$/cota</th><th>% do preço de hoje</th></tr></thead>'
            f'<tbody>{tab}</tbody></table></div></section>')


def bloco_pares(B, x) -> str:
    todos = etfs_com_pagina(B)
    if x["indice"]:
        pares = [t for t in todos if B.etf[t].get("indice") == x["indice"]]
        tit, sub = f"ETFs que replicam {x['indice']}", "Mesmo índice: a diferença está na taxa, na liquidez e em como cada gestor replica."
    else:
        pares = []
    if len(pares) < 2:
        pares = sorted([t for t in todos if B.etf[t]["cat"] == x["cat"]], key=lambda t: -(resumo(B, t)["liq"] or 0))[:8]
        if x["tk"] not in pares:
            pares = [x["tk"]] + pares[:7]
        tit, sub = f"Outros ETFs de {GRUPOS[x['cat']][0].lower()}", "Os mais negociados do mesmo grupo."
    if len(pares) < 2:
        return ""
    pares = sorted(pares, key=lambda t: -(resumo(B, t)["liq"] or 0))
    linhas = ""
    for t in pares:
        y = resumo(B, t)
        n = f'<strong>{t}</strong>' if t == x["tk"] else f'<a href="{url(t)}">{t}</a>'
        linhas += (f'<tr{" class=hl" if t == x["tk"] else ""}><td>{n}<br><span class="sm">{esc(y["nome"][:40])}</span></td><td>{brl(y["preco"])}</td>'
                   f'<td>{pct(y["v12"], 1, True) if y["v12"] is not None else "–"}</td><td>{pct(y["v36"], 1, True) if y["v36"] is not None else "–"}</td>'
                   f'<td>{brl_abrev(y["liq"]) if y["liq"] else "–"}</td></tr>')
    return (f'<section class="cd"><h2>{esc(tit)}</h2><p class="sm">{sub}</p><div class="tw"><table class="tb"><thead><tr><th class="nm">ETF</th><th>Preço</th>'
            f'<th>12 meses</th><th>3 anos</th><th>Liquidez</th></tr></thead><tbody>{linhas}</tbody></table></div></section>')


# ---------------------------------------------------------------- listas
CAB = "<th class=nm>ETF</th><th>Preço</th><th>Dia</th><th>12 meses</th><th>3 anos</th><th>Liquidez</th>"


def linha(B, tk) -> str:
    y = resumo(B, tk)
    extra = f' · {y["indice"]}' if y["indice"] and y["indice"] not in y["nome"] else ""
    return (f'<tr><td class="nm"><a href="{url(tk)}"><strong>{tk}</strong></a><br><span class="sm">{esc(y["nome"][:42])}{esc(extra)}'
            f'</span></td><td>{brl(y["preco"])}</td>'
            f'<td class="{"up" if (y["dia"] or 0) > 0 else "dn" if (y["dia"] or 0) < 0 else ""}">{pct(y["dia"], 1, True) if y["dia"] is not None else "–"}</td>'
            f'<td>{pct(y["v12"], 1, True) if y["v12"] is not None else "–"}</td><td>{pct(y["v36"], 1, True) if y["v36"] is not None else "–"}</td>'
            f'<td>{brl_abrev(y["liq"]) if y["liq"] else "–"}</td></tr>')


def pg_lista(B, tks) -> str:
    com_dia = [(resumo(B, t)["dia"], t) for t in tks if resumo(B, t)["dia"] is not None and (B.serie(t)[-1][5] or 0) > LIQ_ALTAS]
    lista = lambda xs: "".join(f'<li><a href="{url(t)}"><strong>{t}</strong></a><span class="sm">{esc(resumo(B, t)["nome"][:24])}</span>'   # noqa: E731
                               f'<span class="{"up" if v > 0 else "dn"}">{pct(v, 1, True)}</span></li>' for v, t in xs)
    altas, baixas = sorted(com_dia, reverse=True)[:6], sorted(com_dia)[:6]
    abas = "".join(f'<a href="#g-{c}">{GRUPOS[c][0]} <span class="sm">({sum(1 for t in tks if B.etf[t]["cat"] == c)})</span></a>' for c in ORDEM
                   if any(B.etf[t]["cat"] == c for t in tks))
    secoes = ""
    for c in ORDEM:
        ts = sorted([t for t in tks if B.etf[t]["cat"] == c], key=lambda t: -(resumo(B, t)["liq"] or 0))
        if not ts:
            continue
        secoes += (f'<section class="cd" id="g-{c}"><h2>{GRUPOS[c][0]}</h2><p class="sm">{len(ts)} ETFs de {GRUPOS[c][1]}, do mais negociado para o menos.</p>'
                   f'<div class="tw"><table class="tb"><thead><tr>{CAB}</tr></thead><tbody>{"".join(linha(B, t) for t in ts)}</tbody></table></div></section>')
    busca = ('<section class="cd busca-grande"><h2>Buscar um ETF</h2><label class="sm" for="busca2">Digite o código (ex.: BOVA11) ou o nome</label>'
             '<div class="bg-in"><input id="busca2" type="search" placeholder="Ex.: BOVA11, IVVB11, HASH11" autocomplete="off" data-indice="/busca.json" data-res="busca2-res" data-so-acoes></div>'
             '<ul id="busca2-res" class="busca-res fixo"></ul>'
             '<p class="sm"><a href="/etfs/filtro/">Filtro de ETFs</a> · <a href="/etfs/rankings/">Rankings de ETFs</a></p></section>')
    corpo = (f'<section class="cd hero"><div><p class="eyebrow">ETFs</p><h1>ETFs da B3: rentabilidade, composição e comparação</h1>'
             f'<p class="lede">{len(tks)} ETFs com pelo menos R$ 20 mil negociados por dia, em 5 grupos. Fechamento de {data_br(B.ult_pregao)}.</p>'
             f'<nav class="abas-tipo" aria-label="Grupos de ETFs">{abas}</nav></div></section>{busca}'
             + (f'<div class="g2"><section class="cd"><h2>Maiores altas do dia</h2><ul class="mini">{lista(altas)}</ul></section>'
                f'<section class="cd"><h2>Maiores baixas do dia</h2><ul class="mini">{lista(baixas)}</ul></section></div>' if com_dia else "")
             + secoes
             + '<section class="cd texto"><h2>O que é ETF</h2><p>ETF (fundo de índice) é um fundo negociado na bolsa como uma ação, que procura replicar um índice: '
               'o Ibovespa, o S&amp;P 500, o preço do ouro ou do bitcoin. Com uma cota você compra a cesta inteira do índice, com taxa em geral baixa.</p>'
               '<p>A maioria reinveste os proventos que recebe (a variação do preço já é o retorno total); alguns, os ETFs de distribuição, '
               'pagam proventos aos cotistas. Dados da B3. Nada aqui é recomendação de investimento.</p></section>')
    return gs.pagina(B, "/etfs/", "ETFs da B3: rentabilidade, composição e comparação",
                     "Todos os ETFs da B3 por grupo (ações, exterior, renda fixa, cripto, ouro), com rentabilidade em 12 meses e 3 anos, liquidez, composição e comparação.",
                     corpo, "/etfs/")


FILTRO = [("v1m", "Variação no mês", "%", 1, "Variação do preço em 30 dias."), ("v12", "Variação em 12 meses", "%", 1, "Variação do preço em 12 meses."),
          ("v36", "Variação em 3 anos", "%", 1, "Variação do preço em 3 anos."), ("v60", "Variação em 5 anos", "%", 1, "Variação do preço em 5 anos."),
          ("ano", "Variação no ano", "%", 1, "Desde o último pregão do ano anterior."), ("liq", "Liquidez diária", "R$ mi", 2, "Média negociada por dia no último mês, em milhões."),
          ("dy", "DY 12m", "%", 1, "Proventos dos últimos 12 meses ÷ preço (só ETFs de distribuição).")]


def dados_filtro(B, tks) -> str:
    linhas = []
    for t in tks:
        y = resumo(B, t)
        vals = {"v1m": y["v1m"], "v12": y["v12"], "v36": y["v36"], "v60": y["v60"], "ano": y["ano"], "liq": y["liq"] / 1e6 if y["liq"] else None, "dy": y["dy"]}
        linhas.append([t, y["nome"][:40], GRUPOS[y["cat"]][0], 0, round(y["preco"], 2) if y["preco"] else None]
                      + [round(vals[k], 4) if vals[k] is not None else None for k, *_ in FILTRO] + [0])
    cols = ["tk", "nome", "setor", "ibov", "preco"] + [k for k, *_ in FILTRO] + ["prej"]
    return json.dumps({"data": B.ult_pregao, "cols": cols, "linhas": linhas}, ensure_ascii=False, separators=(",", ":"))


def pg_filtro(B, tks) -> str:
    opcoes = "".join(f'<option value="{k}">{r}</option>' for k, r, *_ in FILTRO)
    meta = json.dumps([{"k": k, "r": r, "u": u, "c": c, "a": a} for k, r, u, c, a in FILTRO], ensure_ascii=False)
    nomes = json.dumps({"ibov": " ETFs", "todas": " ETFs com página", "item": "ETF", "vazio": "Nenhum ETF", "csv": "filtro-etfs"}, ensure_ascii=False)
    atalhos = [("Alta acima de 20% em 12 meses", "v12=20~"), ("Liquidez acima de R$ 10 mi/dia", "liq=10~"), ("Pagam proventos", "dy=0.01~")]
    corpo = (f'<p class="sm migalha"><a href="/etfs/">ETFs</a> › Filtro</p><section class="cd hero"><div><p class="eyebrow">Filtro de ETFs</p>'
             f'<h1>Filtre os ETFs por rentabilidade e liquidez</h1><p class="lede">Variação no mês, no ano, em 12 meses, 3 e 5 anos, liquidez e DY. '
             f'Fechamento de {data_br(B.ult_pregao)}.</p></div></section>'
             f'<section class="cd filtro" id="filtro" data-meta=\'{esc(meta)}\' data-json="/dados/filtro-etf.json" data-base="/etfs/" data-nomes=\'{esc(nomes)}\' '
             f'data-cols="v1m,v12,v36,liq" data-padrao="v12" data-ordem="liq">'
             f'<div class="f-lin"><label>ETFs<select id="f-univ"><option value="todas">Todos com página</option></select></label>'
             f'<label>Grupo<select id="f-setor"><option value="">Todos</option>{"".join(f"<option>{GRUPOS[c][0]}</option>" for c in ORDEM)}</select></label></div>'
             f'<div id="f-regras"></div>'
             f'<div class="f-lin"><label>Adicionar filtro<select id="f-add"><option value="">Escolha um indicador…</option>{opcoes}</select></label></div>'
             f'<p class="sm">Atalhos: ' + " ".join(f'<button type="button" class="chip f-at" data-q="{q}">{esc(r)}</button>' for r, q in atalhos) +
             ' <button type="button" class="chip f-at" data-q="">Limpar</button></p>'
             f'<p class="f-tot" id="f-tot" aria-live="polite"></p>'
             f'<div class="tw"><table class="tb tb-t" id="f-tab"><thead></thead><tbody></tbody></table></div>'
             f'<p class="sm"><button type="button" class="btn" id="f-csv">Baixar resultado (CSV)</button> '
             f'<button type="button" class="btn" id="f-link">Copiar link deste filtro</button> <span id="f-msg" class="sm"></span></p>'
             f'<p class="sm">Toque no título de uma coluna para ordenar. Dados da B3. Sem recomendação de investimento.</p>'
             f'<noscript><p>O filtro precisa de JavaScript. A lista completa está em <a href="/etfs/">ETFs</a>.</p></noscript></section>'
             f'<script src="/filtro.js?v={gs.CSS_V}" defer></script>')
    return gs.pagina(B, "/etfs/filtro/", "Filtro de ETFs por rentabilidade e liquidez",
                     "Filtre os ETFs da B3 por variação no mês, no ano, em 12 meses, 3 e 5 anos, liquidez e dividend yield.", corpo, "/etfs/")


RANKINGS = [("Maior alta em 12 meses", "v12", False, lambda y: pct(y["v12"], 1, True)),
            ("Maior alta em 3 anos", "v36", False, lambda y: pct(y["v36"], 1, True)),
            ("Mais negociados", "liq", False, lambda y: brl_abrev(y["liq"])),
            ("Maior DY entre os que pagam proventos", "dy", False, lambda y: pct(y["dy"], 1))]


def pg_rankings(B, tks) -> str:
    cards = ""
    for tit, k, asc, f in RANKINGS:
        ok = [resumo(B, t) for t in tks if resumo(B, t)[k] is not None and (k == "liq" or (resumo(B, t)["liq"] or 0) >= 200_000)]
        xs = sorted(ok, key=lambda y: y[k] if asc else -y[k])[:10]
        corpo = "".join(f'<tr><td>{i}</td><td class="nm"><a href="{url(y["tk"])}"><strong>{y["tk"]}</strong></a><br><span class="sm">{esc(y["nome"][:26])} · '
                        f'{GRUPOS[y["cat"]][0]}</span></td><td>{f(y)}</td></tr>' for i, y in enumerate(xs, 1))
        cards += (f'<section class="cd"><h2>{tit}</h2><div class="tw"><table class="tb"><thead><tr><th>#</th><th class="nm">ETF</th><th>Valor</th></tr></thead>'
                  f'<tbody>{corpo}</tbody></table></div></section>')
    corpo = (f'<p class="sm migalha"><a href="/etfs/">ETFs</a> › Rankings</p><section class="cd hero"><div><p class="eyebrow">Rankings de ETFs</p>'
             f'<h1>Rankings de ETFs</h1><p class="lede">Os 10 primeiros de cada lista, atualizados a cada pregão ({data_br(B.ult_pregao)}). '
             f'Nos rankings de alta e DY, só ETFs com pelo menos R$ 200 mil negociados por dia.</p>'
             f'<p class="sm">Listas automáticas com dados da B3. <strong>Não são recomendação de investimento</strong>: alta passada não garante alta futura.</p>'
             f'</div></section><div class="g2 anual">{cards}</div>')
    return gs.pagina(B, "/etfs/rankings/", "Rankings de ETFs: maiores altas, mais negociados e maior DY",
                     "Rankings automáticos dos ETFs da B3: maior alta em 12 meses e 3 anos, mais negociados e maior dividend yield.", corpo, "/etfs/")


def gerar_etfs(B, saida, paginas: list, escrever) -> list:
    tks = etfs_com_pagina(B)
    if not tks:
        return []
    for caminho, html in (("/etfs/", pg_lista(B, tks)), ("/etfs/filtro/", pg_filtro(B, tks)), ("/etfs/rankings/", pg_rankings(B, tks))):
        escrever(saida, caminho, html)
        paginas.append(caminho)
    escrever(saida, "/dados/filtro-etf.json", dados_filtro(B, tks))
    for tk in tks:
        escrever(saida, url(tk), pg_etf(B, tk))
        paginas.append(url(tk))
    return tks
