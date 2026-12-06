"""Páginas de opções: /opcoes/ (ativos com opções, volatilidade e calendário de vencimentos) e /opcoes/<ativo>/ (grade de
calls e puts por vencimento com volatilidade implícita e delta, volatilidade implícita contra a histórica, as séries mais
negociadas). Também os exemplos ao vivo usados nas aulas do curso de opções (/aprenda/opcoes/).

Dados: COTAHIST da B3 (fechamento). Volatilidade implícita e gregas calculadas por nós com Black-Scholes, prazo em dias
úteis/252 e o CDI do dia como taxa de juro, a mesma convenção do manual de apreçamento da B3.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import math

import gerar_site as gs
import gerar_tesouro as gt
import opcoes_calc as oc
from comum import DADOS, le_json
from gerar_site import data_br, esc, pct

PASTA = DADOS / "opcoes"
MIN_VOL_20D = 3e6          # R$ negociados em opções nos últimos 20 pregões para o ativo ganhar página
COR_VI, COR_VH = "#257de0", "#f47230"


def nf(v, casas=2):
    return "–" if v is None else gs.nf(v, casas)


def brl(v, casas=2):
    return "–" if v is None else gs.brl(v, casas)


def ab(v):
    return "–" if v is None else gs.brl_abrev(v)


# ---------------------------------------------------------------- dados
def carregar(B):
    if hasattr(B, "opc"):
        return B.opc
    dias = {}
    if (PASTA / "dias").exists():
        for f in sorted((PASTA / "dias").glob("*.json.gz")):
            dias[f.name[:10]] = json.loads(gzip.decompress(f.read_bytes()))
    hist = {}
    if (PASTA / "hist").exists() and any((PASTA / "hist").glob("*.json.gz")):
        for f in sorted((PASTA / "hist").glob("*.json.gz")):
            for und, dd in json.loads(gzip.decompress(f.read_bytes())).items():
                hist.setdefault(und, {}).update(dd)
    else:
        hist = le_json(PASTA / "historico.json.gz", {}) or {}
    data = max(dias) if dias else None
    B.opc = {"dias": dias, "hist": hist, "data": data, "cache": {}}
    return B.opc


def r_hoje(B):
    return oc.r_continuo(gt.ind(B, "cdi") or 14.0)


def spot(B, und):
    O = carregar(B)
    u = O["dias"].get(O["data"], {}).get(und)
    if u:
        return u["S"]
    s = B.serie(und) if und in B.tk_emp or und in getattr(B, "etf", {}) else []
    return s[-1][4] if s else None


def vol_hist(B, und, n=21, ate=None):
    """Volatilidade histórica anualizada (%) dos últimos n pregões até a data `ate`."""
    try:
        s = B.serie(und)
    except Exception:  # noqa: BLE001
        return None
    if ate:
        s = [x for x in s if x[0] <= ate]
    cl = [x[4] for x in s[-(n + 1):] if x[4]]
    if len(cl) < n:
        return None
    rs = [math.log(b / a) for a, b in zip(cl, cl[1:]) if a and b]
    if len(rs) < 2:
        return None
    m = sum(rs) / len(rs)
    return math.sqrt(sum((x - m) ** 2 for x in rs) / (len(rs) - 1)) * math.sqrt(252) * 100


def hist_und(B, und):
    return sorted((carregar(B)["hist"].get(und) or {}).items())


def resumo(B, und) -> dict:
    O = carregar(B)
    if und in O["cache"]:
        return O["cache"][und]
    h = hist_und(B, und)
    hoje = O["data"]
    ult = h[-1][1] if h and h[-1][0] == hoje else None
    vi = ult[0] if ult else None
    ivs = [v[0] for d, v in h[-252:] if v[0] is not None]
    rank, p05, p95 = None, None, None
    if len(ivs) >= 60:   # percentil e faixa usual (5% a 95% dos pregões) só com histórico suficiente
        o = sorted(ivs)
        p05, p95 = o[int(0.05 * (len(o) - 1))], o[int(0.95 * (len(o) - 1))]
        if vi is not None:
            rank = sum(1 for v in ivs if v < vi) / len(ivs) * 100
    vol20 = sum((v[1] or 0) + (v[2] or 0) for d, v in h[-20:])
    x = {"und": und, "S": spot(B, und), "vi": vi, "vh": vol_hist(B, und), "rank": rank, "vi_min": p05, "vi_max": p95, "vc": ult[1] if ult else 0, "vp": ult[2] if ult else 0, "neg": ult[3] if ult else 0, "vol20": vol20}
    x["pc"] = x["vp"] / x["vc"] if x["vc"] else None
    O["cache"][und] = x
    return x


def ativos(B) -> list:
    O = carregar(B)
    if not O["data"]:
        return []
    hoje = O["dias"][O["data"]]
    xs = [u for u in O["hist"] if u in hoje and resumo(B, u)["vol20"] >= MIN_VOL_20D]
    return sorted(xs, key=lambda u: -resumo(B, u)["vol20"])


def url(und):
    return f"/opcoes/{und.lower()}/"


def nome_und(B, und):
    if und in B.tk_emp and B.tk_emp[und] in B.emp:
        return B.emp[B.tk_emp[und]]["nome"]
    if und in getattr(B, "etf", {}):
        return B.etf[und].get("nome") or und
    return und


def url_ativo(B, und):
    if und in getattr(B, "etf", {}):
        return f"/etfs/{und.lower()}/"
    if und.endswith(("34", "35", "32", "33", "39")):
        return f"/bdrs/{und.lower()}/"
    return f"/acoes/{und.lower()}/"


def cadeia(B, und) -> dict:
    """{vencimento: {"C": [...], "P": [...]}} com a última negociação de cada série nos últimos pregões guardados."""
    O = carregar(B)
    if ("cad", und) in O["cache"]:
        return O["cache"][("cad", und)]
    hoje = O["data"]
    S = spot(B, und)
    r = r_hoje(B)
    ult = {}
    for d in sorted(O["dias"]):
        for s in (O["dias"][d].get(und) or {}).get("s", []):
            ult[s[0]] = (d, s)
    out = {}
    d0 = dt.date.fromisoformat(hoje)
    for cod, (d, s) in ult.items():
        _, t, e, k, v, u, bid, ask, neg, vol, fm = s
        if v <= hoje or not k:
            continue
        du = oc.dias_uteis(d0, dt.date.fromisoformat(v))
        p = oc.preco_ref(u, bid, ask, neg) if d == hoje else None
        iv = oc.vol_implicita(t, p, S, k, du / 252, r) if p and S and du > 0 else None
        g = oc.gregas(t, S, k, du / 252, r, iv) if iv else {}
        itm = (S > k) if t == "C" else (S < k)
        out.setdefault(v, {"C": [], "P": [], "du": du, "semanal": "W" in cod[5:]})
        out[v][t].append({"cod": cod, "k": k, "e": e, "ult": u, "bid": bid, "ask": ask, "neg": neg, "vol": vol, "fm": fm, "dia": d,
                          "hoje": d == hoje, "p": p, "iv": iv * 100 if iv else None, "delta": g.get("delta"), "g": g, "itm": itm, "du": du, "t": t, "v": v, "und": und})
    for v in out.values():
        for t in ("C", "P"):
            v[t].sort(key=lambda x: x["k"])
    O["cache"][("cad", und)] = dict(sorted(out.items()))
    return O["cache"][("cad", und)]


def mensal(venc: str) -> bool:
    d = dt.date.fromisoformat(venc)
    return d == oc.terceira_sexta(d.year, d.month)


# ---------------------------------------------------------------- pedaços
def svg_vi_vh(pts_vi, pts_vh, und, w=600, h=300):
    """Duas linhas no mesmo eixo (as duas em % ao ano): volatilidade implícita e histórica."""
    todos = [v for _, v in pts_vi + pts_vh if v is not None]
    datas = sorted({d for d, _ in pts_vi + pts_vh})
    if len(datas) < 10 or not todos:
        return ""
    lo, hi, marcas, casas = gs.escala_y(min(todos), max(todos))
    PL, PR, PT, PB = 56, 14, 16, 44
    ix = {d: i for i, d in enumerate(datas)}
    x = lambda d: PL + (w - PL - PR) * ix[d] / (len(datas) - 1)   # noqa: E731
    y = lambda v: PT + (h - PT - PB) * (1 - (v - lo) / (hi - lo))   # noqa: E731
    g = "".join(f'<line x1="{PL}" y1="{y(v):.1f}" x2="{w - PR}" y2="{y(v):.1f}" stroke="#e3e9ef"/>'
                f'<text x="{PL - 8}" y="{y(v) + 5:.1f}" text-anchor="end">{gs.nf(v, casas)}%</text>' for v in marcas)
    anos = []
    for d in datas:
        if d[5:7] in ("01", "04", "07", "10") and (not anos or anos[-1][:7] != d[:7]):
            anos.append(d)
    g += "".join(f'<text x="{x(d):.1f}" y="{h - PB + 20}" text-anchor="middle">{d[5:7]}/{d[2:4]}</text>' for d in anos)

    def linha(pts, cor):
        ps = [(d, v) for d, v in pts if v is not None]
        if len(ps) < 2:
            return ""
        return f'<polyline fill="none" stroke="{cor}" stroke-width="2" stroke-linejoin="round" points="{" ".join(f"{x(d):.1f},{y(v):.1f}" for d, v in ps)}"/>'
    corpo = linha(pts_vh, COR_VH) + linha(pts_vi, COR_VI)
    leg = (f'<p class="leg-graf"><span><i style="background:{COR_VI}"></i>Volatilidade implícita (1 mês, no dinheiro)</span> '
           f'<span><i style="background:{COR_VH}"></i>Volatilidade histórica (21 pregões)</span></p>')
    return (f'{leg}<svg viewBox="0 0 {w} {h}" class="graf" role="img" aria-label="Volatilidade implícita e histórica de {esc(und)}, % ao ano">'
            f'<g class="eixo">{g}</g>{corpo}</svg>')


def _cel_iv(x):
    return f'{nf(x["iv"], 1)}%' if x["iv"] is not None else "–"


def tabela_lado(lista, S, titulo):
    if not lista:
        return ""
    atm = min(lista, key=lambda x: abs(x["k"] - S))["cod"] if S else None
    lin = []
    for x in lista:
        cls = " ".join(c for c in ("itm" if x["itm"] else "", "atm" if x["cod"] == atm else "") if c)
        quando = "" if x["hoje"] else f'<br><span class="sm">em {data_br(x["dia"])[:5]}</span>'
        lin.append(f'<tr{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}><td class="nm"><strong>{nf(x["k"])}</strong></td><td>{nf(x["ult"])}{quando}</td>'
                   f'<td>{_cel_iv(x)}</td><td>{nf(x["delta"], 2) if x["delta"] is not None else "–"}</td><td>{x["neg"]}</td>'
                   f'<td>{esc(x["cod"])}{"<span class=sm> · eur.</span>" if x["e"] == "E" else ""}</td></tr>')
    return (f'<h4>{titulo}</h4><div class="tw"><table class="tb tb-opc"><thead><tr><th class="nm">Strike</th><th>Último</th><th>VI</th><th>Delta</th>'
            f'<th>Negócios</th><th>Código</th></tr></thead><tbody>{"".join(lin)}</tbody></table></div>')


def bloco_vencimentos(B, und, n_venc=6, faixa=0.15):
    S = spot(B, und)
    cad = cadeia(B, und)
    out = []
    for i, (v, c) in enumerate(list(cad.items())[:n_venc]):
        fil = lambda xs: [x for x in xs if S and abs(x["k"] / S - 1) <= faixa]   # noqa: E731
        calls, puts = fil(c["C"]), fil(c["P"])
        if not calls and not puts:
            continue
        tipo = "mensal" if mensal(v) else "semanal"
        neg = sum(x["neg"] for x in c["C"] + c["P"] if x["hoje"])
        out.append(f'<details class="venc"{" open" if not out else ""}><summary><strong>{data_br(v)}</strong> · {tipo} · {c["du"]} dias úteis'
                   f'<span class="sm"> · {neg} negócios hoje</span></summary>'
                   f'{tabela_lado(calls, S, "Opções de compra (calls)")}{tabela_lado(puts, S, "Opções de venda (puts)")}</details>')
    return "".join(out)


def mais_negociadas(B, und, n=10):
    xs = [x for v in cadeia(B, und).values() for t in ("C", "P") for x in v[t] if x["hoje"]]
    return sorted(xs, key=lambda x: -x["vol"])[:n]


# ---------------------------------------------------------------- venda coberta, venda de put e rankings
def abas(ativo):
    itens = [("/opcoes/", "Ativos"), ("/opcoes/venda-coberta/", "Venda coberta"), ("/opcoes/venda-de-put/", "Venda de put"),
             ("/opcoes/rankings/", "Rankings"), ("/opcoes/simulador/", "Simulador"), ("/aprenda/opcoes/", "Curso")]
    return '<nav class="abas-tipo" aria-label="Opções">' + "".join(
        f'<a href="{u}"{" aria-current=page" if u == ativo else ""}>{n}</a>' for u, n in itens) + '</nav>'


def cdi_periodo(B, du):
    return ((1 + (gt.ind(B, "cdi") or 0) / 100) ** (du / 252) - 1) * 100


def premio_venda(x):
    """O que um vendedor receberia: a melhor oferta de compra do fechamento, ou o último negócio."""
    return x["bid"] if x["bid"] and x["bid"] > 0 and (not x["ult"] or x["bid"] >= 0.6 * x["ult"]) else x["ult"]


def vencimentos_mensais(B, und, n=2, du_min=8):
    return [(v, c) for v, c in cadeia(B, und).items() if mensal(v) and c["du"] >= du_min][:n]


def candidatas(B, und, tipo="C", n_venc=2, neg_min=5):
    """Séries para venda coberta (calls de 2% a 15% acima do preço) ou venda de put (puts de 2% a 15% abaixo), negociadas hoje."""
    S = spot(B, und)
    out = []
    if not S:
        return out
    for v, c in vencimentos_mensais(B, und, n_venc):
        cdi_p = cdi_periodo(B, c["du"])
        for x in c[tipo]:
            if not x["hoje"] or x["neg"] < neg_min:
                continue
            p = premio_venda(x)
            if not p or p <= 0.01:
                continue
            if tipo == "C":
                if not (S * 1.02 <= x["k"] <= S * 1.15):
                    continue
                taxa = p / S * 100
                extra = {"ate": (x["k"] / S - 1) * 100, "exerc": ((x["k"] + p) / S - 1) * 100, "prot": p / S * 100}
            else:
                if not (S * 0.85 <= x["k"] <= S * 0.98):
                    continue
                taxa = p / x["k"] * 100
                ef = x["k"] - p
                extra = {"ate": (x["k"] / S - 1) * 100, "efetivo": ef, "desc": (ef / S - 1) * 100}
            out.append({"und": und, "x": x, "v": v, "du": c["du"], "p": p, "taxa": taxa, "aa": ((1 + taxa / 100) ** (252 / c["du"]) - 1) * 100,
                        "xcdi": taxa / cdi_p if cdi_p else None, "prob": abs(x["delta"]) * 100 if x["delta"] is not None else None, **extra})
    return out


def _tab_vc(linhas, tipo, com_ativo=True):
    if not linhas:
        return '<p class="sm">Nenhuma série com negócios suficientes hoje.</p>'
    if tipo == "C":
        cab = ("<th>Strike</th><th>Prêmio</th><th>Taxa no período</th><th>Ao ano</th><th>x CDI</th><th>Se exercida</th>"
               "<th>Chance de exercício*</th><th>VI</th>")
    else:
        cab = ("<th>Strike</th><th>Prêmio</th><th>Taxa sobre o caixa</th><th>Ao ano</th><th>x CDI</th><th>Preço efetivo se exercida</th>"
               "<th>Chance de exercício*</th><th>VI</th>")
    lin = []
    for r in linhas:
        x = r["x"]
        nm = (f'<a href="{url(r["und"])}"><strong>{esc(x["cod"])}</strong></a><br><span class="sm">{r["und"]} · vence {data_br(r["v"])[:5]}</span>' if com_ativo
              else f'<strong>{esc(x["cod"])}</strong><br><span class="sm">vence {data_br(r["v"])[:5]} · {r["du"]} d.u.</span>')
        col = (f'<td>{brl(r["x"]["k"])}<br><span class="sm">{pct(r["ate"], 1, True)}</span></td><td>{brl(r["p"])}</td><td><strong>{pct(r["taxa"], 2)}</strong></td>'
               f'<td>{pct(r["aa"], 0) if r["aa"] <= 300 else "> 300%"}</td><td>{nf(r["xcdi"], 1)}x</td>')
        col += (f'<td>{pct(r["exerc"], 1, True)}</td>' if tipo == "C" else f'<td>{brl(r["efetivo"])}<br><span class="sm">{pct(r["desc"], 1, True)}</span></td>')
        col += f'<td>{nf(r["prob"], 0) + "%" if r["prob"] is not None else "–"}</td><td>{nf(x["iv"], 0) + "%" if x["iv"] is not None else "–"}</td>'
        lin.append(f'<tr><td class="nm">{nm}</td>{col}</tr>')
    return f'<div class="tw"><table class="tb"><thead><tr><th class="nm">Série</th>{cab}</tr></thead><tbody>{"".join(lin)}</tbody></table></div>'


def _ranking_estrategia(B, unds, tipo):
    """Até 2 séries por ativo, nas mais negociadas de cada um, ordenadas pela taxa ao ano; separadas por vencimento."""
    por_venc = {}
    for u in unds:
        cs = candidatas(B, u, tipo)
        for v in sorted({c["v"] for c in cs}):
            xs = sorted([c for c in cs if c["v"] == v], key=lambda c: -c["x"]["vol"])[:6]
            xs = sorted(xs, key=lambda c: -c["taxa"])[:2]
            por_venc.setdefault(v, []).extend(xs)
    return {v: sorted(xs, key=lambda c: -c["taxa"]) for v, xs in sorted(por_venc.items())[:2]}


NOTA_CHANCE = ('* Chance de exercício: o delta da opção, uma aproximação da probabilidade de ela terminar dentro do dinheiro. Prêmio = melhor oferta de '
               'compra no fechamento (o que quem vende receberia) ou o último negócio. "x CDI": a taxa do período dividida pelo CDI do mesmo período. '
               'Taxas altas vêm de volatilidade alta: o prêmio paga o risco. Sem custos, sem IR. Não é recomendação.')


def pg_venda_coberta(B, unds) -> str:
    O = carregar(B)
    rk = _ranking_estrategia(B, unds, "C")
    secoes = "".join(f'<section class="cd"><h2>Vencimento {data_br(v)}</h2><p class="sm">{len(xs)} séries, até 2 por ativo, entre as mais negociadas de cada um. '
                     f'Ordenadas pela taxa no período.</p>{_tab_vc(xs, "C")}</section>' for v, xs in rk.items())
    corpo = (f'<p class="sm migalha"><a href="/opcoes/">Opções</a> › Venda coberta</p><section class="cd hero"><div><p class="eyebrow">Opções</p>'
             f'<h1>Venda coberta: as taxas de hoje em cada ação</h1><p class="lede">Quanto rende vender calls de 2% a 15% acima do preço de quem tem a ação, '
             f'com os prêmios do fechamento de {data_br(O["data"])}: a taxa do período, o equivalente ao ano, quantas vezes o CDI e o resultado se a opção '
             f'for exercida.</p>{abas("/opcoes/venda-coberta/")}</div></section>{secoes}'
             f'<p class="sm aprenda-aviso">{NOTA_CHANCE} <a href="/aprenda/opcoes/venda-coberta/">Como funciona a venda coberta</a>.</p>')
    return gs.pagina(B, "/opcoes/venda-coberta/", "Venda coberta hoje: taxas das calls de cada ação, ao ano e em relação ao CDI",
                     "Ranking de venda coberta com os prêmios de hoje: taxa no período, taxa ao ano, comparação com o CDI, resultado se exercida e chance de exercício.",
                     corpo, "/opcoes/")


def pg_venda_put(B, unds) -> str:
    O = carregar(B)
    rk = _ranking_estrategia(B, unds, "P")
    secoes = "".join(f'<section class="cd"><h2>Vencimento {data_br(v)}</h2><p class="sm">{len(xs)} séries, até 2 por ativo. Ordenadas pela taxa sobre o '
                     f'dinheiro reservado para o exercício.</p>{_tab_vc(xs, "P")}</section>' for v, xs in rk.items())
    corpo = (f'<p class="sm migalha"><a href="/opcoes/">Opções</a> › Venda de put</p><section class="cd hero"><div><p class="eyebrow">Opções</p>'
             f'<h1>Venda de put: comprar a ação com desconto, com as taxas de hoje</h1><p class="lede">Vender puts de 2% a 15% abaixo do preço, com o dinheiro '
             f'do exercício reservado: quanto o prêmio rende sobre esse dinheiro e o preço efetivo se a put for exercida. Prêmios do fechamento de '
             f'{data_br(O["data"])}.</p>{abas("/opcoes/venda-de-put/")}</div></section>{secoes}'
             f'<p class="sm aprenda-aviso">{NOTA_CHANCE} Vender put sem o dinheiro reservado é alavancagem. '
             f'<a href="/aprenda/opcoes/put-protecao-e-venda-de-put/">Como funciona a venda de put</a>.</p>')
    return gs.pagina(B, "/opcoes/venda-de-put/", "Venda de put hoje: taxas sobre o caixa e preço efetivo de compra de cada ação",
                     "Ranking de venda de put com os prêmios de hoje: taxa sobre o dinheiro reservado, ao ano, x CDI, preço efetivo se exercida e chance de exercício.",
                     corpo, "/opcoes/")


def pg_rankings(B, unds) -> str:
    O = carregar(B)
    hoje = O["data"]
    dias = sorted(O["dias"])
    ontem = dias[-2] if len(dias) >= 2 else None
    todas = [x for u in unds for v in cadeia(B, u).values() for t in ("C", "P") for x in v[t] if x["hoje"]]
    secs = []

    def tab_series(xs, extra_cab="", extra=lambda x: ""):
        lin = "".join(f'<tr><td class="nm"><a href="{url(x["und"])}"><strong>{esc(x["cod"])}</strong></a><br><span class="sm">{x["und"]} · '
                      f'{"call" if x["t"] == "C" else "put"} · {data_br(x["v"])[:5]}</span></td><td>{brl(x["k"])}</td><td>{brl(x["ult"])}</td>{extra(x)}'
                      f'<td>{ab(x["vol"])}</td><td>{x["neg"]}</td></tr>' for x in xs)
        return (f'<div class="tw"><table class="tb"><thead><tr><th class="nm">Série</th><th>Strike</th><th>Último</th>{extra_cab}<th>Volume</th><th>Negócios</th>'
                f'</tr></thead><tbody>{lin}</tbody></table></div>')
    secs.append(("Séries mais negociadas do dia", "Pelo volume financeiro do último pregão, em todos os ativos.", tab_series(sorted(todas, key=lambda x: -x["vol"])[:30])))
    if ontem:
        ant = {}
        for u in unds:
            for s_ in (O["dias"][ontem].get(u) or {}).get("s", []):
                ant[s_[0]] = s_[5]
        var = [(x, (x["ult"] / ant[x["cod"]] - 1) * 100) for x in todas
               if x["neg"] >= 20 and x["ult"] >= 0.10 and ant.get(x["cod"], 0) >= 0.10]
        cab = "<th>Variação</th>"
        for nome, xs in (("Maiores altas de prêmio", sorted(var, key=lambda z: -z[1])[:20]), ("Maiores quedas de prêmio", sorted(var, key=lambda z: z[1])[:20])):
            vmap = {id(x): v for x, v in xs}
            secs.append((nome, f"Último negócio do dia contra o do pregão anterior ({data_br(ontem)}), séries com pelo menos 20 negócios e prêmio a partir de R$ 0,10.",
                         tab_series([x for x, _ in xs], cab, lambda x: f'<td class="{"up" if vmap[id(x)] > 0 else "dn"}"><strong>{pct(vmap[id(x)], 0, True)}</strong></td>')))
    anom = []
    for u in unds:
        h = hist_und(B, u)
        if len(h) < 21 or h[-1][0] != hoje:
            continue
        med = sum((v[1] or 0) + (v[2] or 0) for _, v in h[-21:-1]) / 20
        hj = (h[-1][1][1] or 0) + (h[-1][1][2] or 0)
        if med >= 5e5:
            anom.append((u, hj / med if med else 0, hj, med))
    if anom:
        lin = "".join(f'<tr><td class="nm"><a href="{url(u)}"><strong>{u}</strong></a></td><td><strong>{nf(r, 1)}x</strong></td><td>{ab(hj)}</td><td>{ab(med)}</td>'
                      f'<td>{nf(resumo(B, u)["pc"], 2) if resumo(B, u)["pc"] is not None else "–"}</td></tr>' for u, r, hj, med in sorted(anom, key=lambda z: -z[1])[:20])
        secs.append(("Volume de opções acima do normal", "Volume do dia dividido pela média dos 20 pregões anteriores. Volume fora do padrão costuma vir antes de notícia, "
                     "balanço ou vencimento.", f'<div class="tw"><table class="tb"><thead><tr><th class="nm">Ativo</th><th>Hoje / média</th><th>Hoje</th>'
                     f'<th>Média 20 pregões</th><th>Puts/calls</th></tr></thead><tbody>{lin}</tbody></table></div>'))
    vis = [u for u in unds if resumo(B, u)["vi"] is not None]
    for nome, xs, txt in (("Maior volatilidade implícita", sorted(vis, key=lambda u: -resumo(B, u)["vi"])[:20], "Os ativos que o mercado espera que mais oscilem no próximo mês."),
                          ("Menor volatilidade implícita", sorted(vis, key=lambda u: resumo(B, u)["vi"])[:20], "Os que o mercado espera que menos oscilem.")):
        lin = "".join(f'<tr><td class="nm"><a href="{url(u)}"><strong>{u}</strong></a></td><td><strong>{pct(resumo(B, u)["vi"], 1)}</strong></td>'
                      f'<td>{pct(resumo(B, u)["vh"], 1)}</td><td>{nf(resumo(B, u)["rank"], 0) + "%" if resumo(B, u)["rank"] is not None else "–"}</td></tr>' for u in xs)
        secs.append((nome, txt, f'<div class="tw"><table class="tb"><thead><tr><th class="nm">Ativo</th><th>VI 1 mês</th><th>VH 21d</th><th>Percentil da VI</th>'
                     f'</tr></thead><tbody>{lin}</tbody></table></div>'))
    pcs = [u for u in unds if resumo(B, u)["pc"] is not None and resumo(B, u)["vc"] + resumo(B, u)["vp"] >= 1e6]
    lin = "".join(f'<tr><td class="nm"><a href="{url(u)}"><strong>{u}</strong></a></td><td><strong>{nf(resumo(B, u)["pc"], 2)}</strong></td>'
                  f'<td>{ab(resumo(B, u)["vp"])}</td><td>{ab(resumo(B, u)["vc"])}</td></tr>' for u in sorted(pcs, key=lambda u: -resumo(B, u)["pc"])[:20])
    secs.append(("Mais puts que calls", "Volume de puts dividido pelo de calls no dia (ativos com pelo menos R$ 1 milhão em opções). Muito acima de 1: procura por "
                 "proteção ou aposta na queda.", f'<div class="tw"><table class="tb"><thead><tr><th class="nm">Ativo</th><th>Puts/calls</th><th>Puts</th><th>Calls</th>'
                 f'</tr></thead><tbody>{lin}</tbody></table></div>'))
    corpo = (f'<p class="sm migalha"><a href="/opcoes/">Opções</a> › Rankings</p><section class="cd hero"><div><p class="eyebrow">Opções</p>'
             f'<h1>Rankings de opções: mais negociadas, maiores altas e volume fora do normal</h1><p class="lede">Fechamento de {data_br(hoje)}.</p>'
             f'{abas("/opcoes/rankings/")}</div></section>'
             + "".join(f'<section class="cd"><h2>{t}</h2><p class="sm">{d}</p>{h}</section>' for t, d, h in secs)
             + '<p class="sm aprenda-aviso">Dados do fechamento (arquivo de cotações da B3). Não é recomendação de investimento.</p>')
    return gs.pagina(B, "/opcoes/rankings/", "Rankings de opções: séries mais negociadas, maiores altas de prêmio e volume fora do normal",
                     "Séries de opções mais negociadas do dia, maiores altas e quedas de prêmio, volume acima da média, maior e menor volatilidade implícita e puts/calls.",
                     corpo, "/opcoes/")


# ---------------------------------------------------------------- simulador
def dados_simulador(B, und) -> str:
    S = spot(B, und)
    cad = cadeia(B, und)
    vs, ss = {}, []
    for v, c in list(cad.items())[:8]:
        vs[v] = [c["du"], 1 if mensal(v) else 0]
        for t in ("C", "P"):
            for x in c[t]:
                if S and abs(x["k"] / S - 1) <= 0.25:
                    ss.append([x["cod"], t, round(x["k"], 2), v, round(x["p"] or x["ult"] or 0, 2), round(x["bid"] or 0, 2), round(x["ask"] or 0, 2),
                               round(x["iv"], 1) if x["iv"] is not None else None, x["neg"], 1 if x["hoje"] else 0])
    y = resumo(B, und)
    return json.dumps({"u": und, "S": S, "d": carregar(B)["data"], "r": r_hoje(B), "vi": y["vi"], "v": vs, "s": ss}, ensure_ascii=False, separators=(",", ":"))


def pg_simulador(B, unds) -> str:
    O = carregar(B)
    lista = json.dumps(unds)
    corpo = (f'<p class="sm migalha"><a href="/opcoes/">Opções</a> › Simulador</p><section class="cd hero"><div><p class="eyebrow">Opções</p>'
             f'<h1>Simulador de estratégias com opções</h1><p class="lede">Monte a estratégia com as séries e os prêmios do fechamento de {data_br(O["data"])} '
             f'e veja o resultado no vencimento, o ponto de empate, o ganho e a perda máximos e o delta da posição.</p>{abas("/opcoes/simulador/")}</div></section>'
             f'<section class="cd sim-opc" id="sim" data-dados="/dados/opcoes/" data-ativos="{esc(lista)}">'
             '<div class="sim-lin"><label>Ativo<select id="so-und"></select></label><label>Vencimento<select id="so-venc"></select></label>'
             '<label>Estratégia<select id="so-est">'
             '<option value="compra_call">Compra de call</option><option value="compra_put">Compra de put</option>'
             '<option value="venda_coberta">Venda coberta</option><option value="put_protetora">Ação + put de proteção</option>'
             '<option value="venda_put">Venda de put</option><option value="trava_alta">Trava de alta (calls)</option>'
             '<option value="trava_baixa">Trava de baixa (puts)</option><option value="straddle">Straddle comprado</option>'
             '<option value="strangle">Strangle comprado</option><option value="borboleta">Borboleta (calls)</option>'
             '<option value="collar">Ação + put comprada + call vendida (collar)</option><option value="vazia">Montar do zero</option></select></label></div>'
             '<p class="sm" id="so-info" aria-live="polite"></p><div id="so-pernas"></div>'
             '<p><button type="button" class="btn on" id="so-add">+ Adicionar perna</button></p>'
             '<div id="so-res" class="inds" aria-live="polite"></div><div id="so-graf"></div><p class="sm" id="so-dica"></p>'
             '<noscript><p>O simulador precisa de JavaScript.</p></noscript></section>'
             '<section class="cd texto"><h2>Como ler</h2><p>A linha cheia é o resultado no vencimento; a tracejada, quanto a posição valeria hoje se o ativo '
             'estivesse em cada preço (pelo modelo de Black-Scholes, com a volatilidade implícita de cada série). Prêmios: na compra, a melhor oferta de venda '
             'do fechamento; na venda, a melhor oferta de compra; sem oferta, o último negócio. Você pode editar o prêmio e a quantidade de cada perna. '
             'Sem custos e impostos. As aulas do <a href="/aprenda/opcoes/">curso de opções</a> explicam cada estratégia.</p></section>'
             f'<script src="/simulador-opcoes.js?v={gs.CSS_V}" defer></script>')
    return gs.pagina(B, "/opcoes/simulador/", "Simulador de opções: monte estratégias com os prêmios de hoje e veja o resultado",
                     "Simulador grátis de estratégias com opções da B3: compra de call e put, venda coberta, travas, straddle, borboleta e collar, com os prêmios do fechamento.",
                     corpo, "/opcoes/")


def bloco_estrategias_ativo(B, und) -> str:
    vc = sorted(sorted(candidatas(B, und, "C", 1), key=lambda c: -c["x"]["vol"])[:8], key=lambda c: c["x"]["k"])
    vp = sorted(sorted(candidatas(B, und, "P", 1), key=lambda c: -c["x"]["vol"])[:8], key=lambda c: -c["x"]["k"])
    if not vc and not vp:
        return ""
    return (f'<section class="cd"><h2>Venda coberta e venda de put com os prêmios de hoje</h2><p class="sm">As séries mais negociadas do próximo vencimento '
            f'mensal. {NOTA_CHANCE}</p>' + (f'<h3>Venda coberta (calls)</h3>{_tab_vc(vc, "C", False)}' if vc else "")
            + (f'<h3>Venda de put</h3>{_tab_vc(vp, "P", False)}' if vp else "")
            + f'<p><a class="btn" href="/opcoes/simulador/#{und}">Simular estratégias com {und}</a></p></section>')


# ---------------------------------------------------------------- páginas
def pg_ativo(B, und) -> str:
    O = carregar(B)
    y = resumo(B, und)
    S = y["S"]
    nome = esc(nome_und(B, und))
    h = hist_und(B, und)[-260:]
    pts_vi = [(d, v[0]) for d, v in h]
    pts_vh = [(d, vol_hist(B, und, 21, d)) for d, _ in h]
    graf = svg_vi_vh(pts_vi, pts_vh, und)
    chips = []
    if y["rank"] is not None:
        nivel = "alta" if y["rank"] >= 70 else "baixa" if y["rank"] <= 30 else "média"
        chips.append(f'<span class="chip">VI {nivel} para o ativo: maior que em {nf(y["rank"], 0)}% dos pregões dos últimos 12 meses</span>')
    if y["pc"] is not None:
        chips.append(f'<span class="chip">Puts/calls (volume): {nf(y["pc"], 2)}</span>')
    hero = (f'<section class="cd hero"><div><p class="eyebrow">Opções · <a href="{url_ativo(B, und)}">{und}</a></p>'
            f'<h1>Opções de {und}: grade, volatilidade implícita e vencimentos</h1>'
            f'<div class="preco"><strong>{brl(S)}</strong><span class="sm">{nome} · fechamento de {data_br(O["data"])}</span></div>'
            f'<div class="chips">{"".join(chips)}</div>'
            f'<div class="inds"><div class="ind"><p>Volatilidade implícita (1 mês)</p><strong>{pct(y["vi"], 1)}</strong></div>'
            f'<div class="ind"><p>Volatilidade histórica (21 pregões)</p><strong>{pct(y["vh"], 1)}</strong></div>'
            f'<div class="ind"><p>Faixa usual da VI em 12 meses</p><strong>{pct(y["vi_min"], 0)} a {pct(y["vi_max"], 0)}</strong></div>'
            f'<div class="ind"><p>Negociado em opções hoje</p><strong>{ab(y["vc"] + y["vp"])}</strong><span class="sm"> calls {ab(y["vc"])} · puts {ab(y["vp"])}</span></div></div>'
            f'</div></section>')
    bgraf = (f'<section class="cd"><h2>Volatilidade implícita x histórica</h2><p class="sm">A implícita é a que o preço das opções embute para o próximo mês; '
             f'a histórica é a que a ação teve de fato nos últimos 21 pregões. Implícita bem acima da histórica: opções "caras" (o mercado espera mais '
             f'movimento ou paga por proteção); abaixo: "baratas". <a href="/aprenda/opcoes/volatilidade/">Entenda a volatilidade</a></p>{graf}</section>') if graf else ""
    top = mais_negociadas(B, und)
    btop = ""
    if top:
        lin = "".join(f'<tr><td class="nm"><strong>{esc(x["cod"])}</strong><br><span class="sm">{"call" if x["t"] == "C" else "put"} · '
                      f'{data_br(x["v"])[:5]}</span></td><td>{nf(x["k"])}</td><td>{nf(x["ult"])}</td>'
                      f'<td>{ab(x["vol"])}</td><td>{_cel_iv(x)}</td><td>{nf(x["delta"], 2) if x["delta"] is not None else "–"}</td></tr>' for x in top)
        btop = (f'<section class="cd"><h2>Mais negociadas hoje</h2><div class="tw"><table class="tb"><thead><tr><th class="nm">Série</th><th>Strike</th>'
                f'<th>Último</th><th>Volume</th><th>VI</th><th>Delta</th></tr></thead><tbody>{lin}</tbody></table></div></section>')
    venc = bloco_vencimentos(B, und)
    bvenc = (f'<section class="cd"><h2>Grade por vencimento</h2><p class="sm">Séries com strike até 15% acima ou abaixo do preço de {und}, negociadas nos '
             f'últimos pregões. Linhas sombreadas estão dentro do dinheiro; a destacada é a mais perto do dinheiro. "eur." = estilo europeu (só exerce '
             f'no vencimento). VI e delta só para séries negociadas no último pregão, calculadas por nós (Black-Scholes, CDI do dia). '
             f'Preço do último negócio: confira a oferta na sua corretora antes de operar.</p>{venc}</section>') if venc else ""
    aviso = ('<p class="sm aprenda-aviso">Dados do fechamento (arquivo de cotações da B3), não em tempo real. Opções são instrumentos de risco elevado: '
             'quem compra pode perder todo o prêmio e quem vende sem cobertura pode perder mais do que recebeu. Não é recomendação de investimento.</p>')
    corpo = (f'<p class="sm migalha"><a href="/opcoes/">Opções</a> › {und}</p>{hero}{bgraf}{bloco_estrategias_ativo(B, und)}{btop}{bvenc}{aviso}')
    return gs.pagina(B, url(und), f"Opções de {und}: grade de calls e puts, volatilidade implícita e vencimentos",
                     f"Grade de opções de {und} ({nome}) com preço, negócios, volatilidade implícita e delta de cada série, volatilidade implícita x histórica "
                     f"e os próximos vencimentos. Fechamento de {data_br(O['data'])}.", corpo, "/opcoes/")


def proximos_vencimentos(hoje: str, n=6):
    d = dt.date.fromisoformat(hoje)
    out = []
    a, m = d.year, d.month
    while len(out) < n:
        t = oc.terceira_sexta(a, m)
        if t.isoformat() >= hoje:
            out.append(t)
        m += 1
        if m > 12:
            a, m = a + 1, 1
    return out


def pg_lista(B, unds) -> str:
    O = carregar(B)
    lin = []
    for u in unds:
        y = resumo(B, u)
        lin.append(f'<tr><td class="nm"><a href="{url(u)}"><strong>{u}</strong></a><br><span class="sm">{esc(nome_und(B, u)[:26])}</span></td>'
                   f'<td><strong>{pct(y["vi"], 1)}</strong></td><td>{pct(y["vh"], 1)}</td><td>{nf(y["rank"], 0) + "%" if y["rank"] is not None else "–"}</td>'
                   f'<td>{ab(y["vc"] + y["vp"])}</td><td>{nf(y["pc"], 2) if y["pc"] is not None else "–"}</td><td>{brl(y["S"])}</td></tr>')
    tab = (f'<div class="tw"><table class="tb"><thead><tr><th class="nm">Ativo</th><th>VI 1 mês</th><th>VH 21d</th><th>Percentil da VI (12m)</th>'
           f'<th>Opções hoje</th><th>Puts/calls</th><th>Preço</th></tr></thead><tbody>{"".join(lin)}</tbody></table></div>')
    com_rank = [u for u in unds if resumo(B, u)["rank"] is not None]
    cards = ""
    for titulo, xs, txt in (("Volatilidade implícita alta para o ativo", sorted(com_rank, key=lambda u: -resumo(B, u)["rank"])[:6],
                             "VI maior que na maior parte do último ano: opções caras em relação ao próprio histórico."),
                            ("Volatilidade implícita baixa para o ativo", sorted(com_rank, key=lambda u: resumo(B, u)["rank"])[:6],
                             "VI menor que na maior parte do último ano: opções baratas em relação ao próprio histórico.")):
        if xs:
            li = "".join(f'<li><a href="{url(u)}"><strong>{u}</strong></a><span class="sm">VI {pct(resumo(B, u)["vi"], 1)} · faixa usual {pct(resumo(B, u)["vi_min"], 0)}'
                         f' a {pct(resumo(B, u)["vi_max"], 0)}</span><span>{nf(resumo(B, u)["rank"], 0)}%</span></li>' for u in xs)
            cards += f'<section class="cd"><h2>{titulo}</h2><p class="sm">{txt}</p><ul class="mini">{li}</ul></section>'
    vs = proximos_vencimentos(O["data"])
    cal = ("<ul class='mini'>" + "".join(f'<li><strong>{data_br(v.isoformat())}</strong><span class="sm">{oc.dias_uteis(dt.date.fromisoformat(O["data"]), v)} dias úteis</span>'
                                          f'<span>mensal</span></li>' for v in vs) + "</ul>")
    total = sum(resumo(B, u)["vc"] + resumo(B, u)["vp"] for u in unds)
    corpo = (f'<section class="cd hero"><div><p class="eyebrow">Opções</p><h1>Opções de ações e ETFs: grade, volatilidade implícita e vencimentos</h1>'
             f'<p class="lede">{len(unds)} ativos com opções negociadas com frequência, {ab(total)} negociados em {data_br(O["data"])}. Para cada um: a grade de '
             f'calls e puts com a volatilidade implícita e o delta de cada série, e a volatilidade implícita comparada com a histórica.</p>'
             f'{abas("/opcoes/")}</div></section>'
             f'<section class="cd"><h2>Ativos com opções</h2><p class="sm">Pelo volume em opções nos últimos 20 pregões. VI = volatilidade implícita de '
             f'~1 mês no dinheiro; VH = volatilidade histórica de 21 pregões; percentil da VI = em quantos % dos pregões do último ano a VI foi menor que hoje. '
             f'Puts/calls = volume de puts ÷ volume de calls no dia.</p>{tab}</section>'
             f'<div class="g2">{cards}</div>'
             f'<section class="cd"><h2>Próximos vencimentos mensais</h2><p class="sm">Opções mensais de ações e ETFs vencem na terceira sexta-feira do '
             f'mês. Há também vencimentos semanais (todas as outras sextas) nos ativos mais negociados; eles aparecem na grade de cada ativo.</p>{cal}</section>'
             '<p class="sm aprenda-aviso">Dados do fechamento (arquivo de cotações da B3), não em tempo real. Volatilidade implícita e gregas calculadas por nós. '
             'Opções são instrumentos de risco elevado. Não é recomendação de investimento.</p>')
    return gs.pagina(B, "/opcoes/", "Opções de ações e ETFs: volatilidade implícita, grade e vencimentos",
                     f"Opções de {len(unds)} ações e ETFs da B3: grade de calls e puts, volatilidade implícita e histórica, puts/calls e calendário de vencimentos.",
                     corpo, "/opcoes/")


def linha_acao(B, tk) -> str:
    """Linha na página da ação/ETF com o resumo das opções."""
    try:
        if tk not in ativos(B):
            return ""
    except Exception:  # noqa: BLE001
        return ""
    y = resumo(B, tk)
    return (f'<p class="ibov-linha">Opções: volatilidade implícita de 1 mês <strong>{pct(y["vi"], 1)}</strong> (histórica {pct(y["vh"], 1)}) · '
            f'{ab(y["vc"] + y["vp"])} negociados no último pregão · <a href="{url(tk)}">ver a grade de opções</a></p>')


# ---------------------------------------------------------------- gráfico de resultado no vencimento
def resultado(pernas, preco_final):
    """Resultado por unidade no vencimento. pernas: [(tipo 'C'/'P'/'A', strike ou preço de compra, prêmio, quantidade +compra/-venda)]."""
    tot = 0.0
    for tipo, k, p, q in pernas:
        if tipo == "A":
            tot += q * (preco_final - k)
        else:
            intr = max(0.0, preco_final - k) if tipo == "C" else max(0.0, k - preco_final)
            tot += q * (intr - p)
    return tot


def svg_payoff(pernas, S, aria, lote=100, w=600, h=280):
    """Lucro ou prejuízo no vencimento (R$, para `lote` unidades) conforme o preço do ativo, de -25% a +25% do preço de hoje."""
    xs = [S * (0.75 + 0.5 * i / 200) for i in range(201)]
    ys = [resultado(pernas, x) * lote for x in xs]
    lo, hi, marcas, casas = gs.escala_y(min(ys + [0]), max(ys + [0]))
    PL, PR, PT, PB = 70, 14, 16, 44
    X = lambda v: PL + (w - PL - PR) * (v - xs[0]) / (xs[-1] - xs[0])   # noqa: E731
    Y = lambda v: PT + (h - PT - PB) * (1 - (v - lo) / (hi - lo))   # noqa: E731
    g = "".join(f'<line x1="{PL}" y1="{Y(v):.1f}" x2="{w - PR}" y2="{Y(v):.1f}" stroke="#e3e9ef"/>'
                f'<text x="{PL - 8}" y="{Y(v) + 5:.1f}" text-anchor="end">{gs.nf(v, 0)}</text>' for v in marcas)
    for f in (0.8, 0.9, 1.0, 1.1, 1.2):
        g += f'<text x="{X(S * f):.1f}" y="{h - PB + 20}" text-anchor="middle">{gs.nf(S * f, 2)}</text>'
    g += f'<line x1="{PL}" y1="{Y(0):.1f}" x2="{w - PR}" y2="{Y(0):.1f}" stroke="#7a8794" stroke-width="1"/>'
    g += f'<line x1="{X(S):.1f}" y1="{PT}" x2="{X(S):.1f}" y2="{h - PB}" stroke="#7a8794" stroke-dasharray="4 4"/>'
    g += f'<text x="{X(S) + 4:.1f}" y="{PT + 12}">hoje</text>'
    pts = " ".join(f"{X(x):.1f},{Y(y):.1f}" for x, y in zip(xs, ys))
    return (f'<svg viewBox="0 0 {w} {h}" class="graf" role="img" aria-label="{esc(aria)}"><g class="eixo">{g}</g>'
            f'<polyline fill="none" stroke="{COR_VI}" stroke-width="2" stroke-linejoin="round" points="{pts}"/></svg>'
            f'<p class="sm">Resultado no vencimento, em R$, para {lote} unidades, conforme o preço do ativo no dia (eixo de baixo). Sem custos e impostos.</p>')


def empates(pernas, S):
    """Preços em que o resultado no vencimento cruza zero (entre -50% e +50% do preço de hoje)."""
    xs = [S * (0.5 + i / 1000) for i in range(1001)]
    out = []
    for a, b in zip(xs, xs[1:]):
        ra, rb = resultado(pernas, a), resultado(pernas, b)
        if ra == 0 or (ra < 0) != (rb < 0):
            out.append(round(a + (b - a) * (abs(ra) / (abs(ra) + abs(rb) or 1)), 2))
    return out


# ---------------------------------------------------------------- exemplos para o curso
def exemplo(B):
    """Um ativo líquido (PETR4 se houver), o vencimento mensal mais próximo com pelo menos 8 dias úteis e as séries perto do
    dinheiro e 5% fora dele, com preços de hoje. None se faltar dado."""
    unds = ativos(B)
    if not unds:
        return None
    und = "PETR4" if "PETR4" in unds else unds[0]
    S = spot(B, und)
    cad = cadeia(B, und)
    for v, c in cad.items():
        if not mensal(v) or c["du"] < 8:
            continue
        hoje_c = [x for x in c["C"] if x["hoje"] and x["iv"]]
        hoje_p = [x for x in c["P"] if x["hoje"] and x["iv"]]
        if len(hoje_c) < 3 or len(hoje_p) < 3:
            continue
        perto = lambda xs, alvo: min(xs, key=lambda x: abs(x["k"] - alvo))   # noqa: E731
        call_atm, put_atm = perto(hoje_c, S), perto(hoje_p, S)
        call_otm = perto([x for x in hoje_c if x["k"] > S] or hoje_c, S * 1.05)
        put_otm = perto([x for x in hoje_p if x["k"] < S] or hoje_p, S * 0.95)
        return {"und": und, "nome": nome_und(B, und), "S": S, "venc": v, "du": c["du"], "call_atm": call_atm, "put_atm": put_atm,
                "call_otm": call_otm, "put_otm": put_otm, "data": carregar(B)["data"], "r": r_hoje(B), "y": resumo(B, und)}
    return None


def gerar_opcoes(B, saida, paginas: list, escrever) -> list:
    O = carregar(B)
    if not O["data"]:
        return []
    unds = ativos(B)
    for caminho, html in (("/opcoes/", pg_lista(B, unds)), ("/opcoes/venda-coberta/", pg_venda_coberta(B, unds)),
                          ("/opcoes/venda-de-put/", pg_venda_put(B, unds)), ("/opcoes/rankings/", pg_rankings(B, unds)),
                          ("/opcoes/simulador/", pg_simulador(B, unds))):
        escrever(saida, caminho, html)
        paginas.append(caminho)
    for u in unds:
        escrever(saida, f"/dados/opcoes/{u.lower()}.json", dados_simulador(B, u))
    for u in unds:
        escrever(saida, url(u), pg_ativo(B, u))
        paginas.append(url(u))
    return unds
