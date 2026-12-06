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
                          "hoje": d == hoje, "p": p, "iv": iv * 100 if iv else None, "delta": g.get("delta"), "g": g, "itm": itm, "du": du, "t": t, "v": v})
    for v in out.values():
        for t in ("C", "P"):
            v[t].sort(key=lambda x: x["k"])
    return dict(sorted(out.items()))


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
    corpo = (f'<p class="sm migalha"><a href="/opcoes/">Opções</a> › {und}</p>{hero}{bgraf}{btop}{bvenc}{aviso}')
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
             f'<p><a class="btn on" href="/aprenda/opcoes/">Curso de opções, do zero</a></p></div></section>'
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
    escrever(saida, "/opcoes/", pg_lista(B, unds))
    paginas.append("/opcoes/")
    for u in unds:
        escrever(saida, url(u), pg_ativo(B, u))
        paginas.append(url(u))
    return unds
