"""Páginas do Tesouro Direto: taxas de hoje, uma página por título (taxa, preço, histórico, termômetro, simulação líquida até o
vencimento, juros semestrais) e o simulador de renda fixa (Tesouro × CDB × LCI/LCA × poupança).

Fontes: Tesouro Transparente (taxas e preços diários) e Banco Central (Selic meta, CDI, IPCA 12 meses, TR).
"""
from __future__ import annotations

import datetime as dt
import math
import json

import gerar_site as gs
from comum import DADOS, le_json
from gerar_site import brl, data_br, esc, nf, pct

ORDEM = ["Tesouro Selic", "Tesouro Prefixado", "Tesouro IPCA+", "Tesouro IPCA+ com Juros Semestrais", "Tesouro Prefixado com Juros Semestrais",
         "Tesouro Renda+ Aposentadoria Extra", "Tesouro Educa+", "Tesouro IGPM+ com Juros Semestrais"]
CURTO = {"Tesouro Renda+ Aposentadoria Extra": "Tesouro Renda+"}
SOBRE = {
    "Tesouro Selic": "Rende a Selic do período mais uma pequena taxa (ou menos, quando a taxa é negativa). O preço quase não oscila: é o título para a "
                     "reserva de emergência. Até R$ 10 mil investidos no Tesouro Selic, não há taxa de custódia.",
    "Tesouro Prefixado": "A taxa é fixa: você sabe hoje quanto recebe no vencimento (R$ 1.000 por título, antes do IR). Se vender antes, recebe o preço "
                         "de mercado do dia, que sobe quando os juros caem e cai quando os juros sobem.",
    "Tesouro Prefixado com Juros Semestrais": "Taxa fixa, com juros pagos a cada seis meses (1º de janeiro e 1º de julho) e o valor de face no vencimento. "
                                              "Cada pagamento de juros tem IR descontado na hora.",
    "Tesouro IPCA+": "Rende a inflação (IPCA) mais uma taxa fixa: protege o poder de compra. O preço oscila bastante antes do vencimento; "
                     "quem leva até o fim recebe a taxa contratada mais o IPCA do período.",
    "Tesouro IPCA+ com Juros Semestrais": "IPCA mais uma taxa fixa, com juros pagos a cada seis meses (15 de maio e 15 de novembro, ou 15 de fevereiro "
                                          "e 15 de agosto, conforme o título). Cada pagamento tem IR descontado na hora.",
    "Tesouro Renda+ Aposentadoria Extra": "Feito para a aposentadoria: você acumula até a data de conversão e depois recebe 240 parcelas mensais, "
                                          "corrigidas pelo IPCA. O ano no nome é o do início das parcelas; a data de vencimento é a da última parcela.",
    "Tesouro Educa+": "Feito para a educação: acumula até a data de conversão e depois paga 60 parcelas mensais (5 anos), corrigidas pelo IPCA. "
                      "O ano no nome é o do início das parcelas; a data de vencimento é a da última.",
    "Tesouro IGPM+ com Juros Semestrais": "Corrigido pelo IGP-M mais uma taxa fixa, com juros semestrais. Título antigo, com poucas ofertas.",
}
IR_TAB = [(180, 22.5), (360, 20.0), (720, 17.5), (10 ** 9, 15.0)]


def minimo(pu):
    """Investimento mínimo: 1% do preço do título (0,01 título). O piso de R$ 30 acabou em 18/11/2024."""
    return math.ceil(pu) / 100 if pu else None   # arredondado para cima, ao centavo


def nome_tit(t) -> str:
    return f'{CURTO.get(t["tipo"], t["tipo"])} {t.get("ano") or t["venc"][:4]}'


def url(t) -> str:
    return f'/tesouro/{t["slug"]}/'


def ir_aliquota(dias: int) -> float:
    return next(a for lim, a in IR_TAB if dias <= lim)


def fmt_taxa(t, v) -> str:
    if v is None:
        return "–"
    tipo = t["tipo"]
    if "IPCA" in tipo or "Renda" in tipo or "Educa" in tipo:
        return f"IPCA + {nf(v, 2)}%"
    if "IGPM" in tipo:
        return f"IGP-M + {nf(v, 2)}%"
    if "Selic" in tipo:
        return f"Selic {'+' if v >= 0 else '−'} {nf(abs(v), 4 if 0 < abs(v) < 0.01 else 2)}%"
    return f"{nf(v, 2)}%"


def carregar(B):
    if hasattr(B, "td"):
        return B.td
    d = le_json(DADOS / "tesouro" / "titulos.json.gz", {}) or {}
    B.td = d
    return d


def titulos(B, so_venda=True) -> list:
    d = carregar(B)
    ts = [t for t in (d.get("titulos") or {}).values() if t.get("h") and (t.get("a_venda") or not so_venda)]
    return sorted(ts, key=lambda t: (ORDEM.index(t["tipo"]) if t["tipo"] in ORDEM else 99, t["venc"]))


def ind(B, k):
    x = (carregar(B).get("indicadores") or {}).get(k) or {}
    return x.get("valor")


def var_taxa(t, dias):
    h = t["h"]
    if len(h) < 2 or h[-1][1] is None:
        return None
    alvo = (dt.date.fromisoformat(h[-1][0]) - dt.timedelta(days=dias)).isoformat()
    ant = next((x for x in reversed(h) if x[0] <= alvo and x[1] is not None), None)
    return h[-1][1] - ant[1] if ant else None


def mensal(t):
    """[(data, taxa de compra)] no último dia de cada mês (para o termômetro)."""
    ult = {}
    for x in t["h"]:
        if x[1] is not None and x[1] > -5:
            ult[x[0][:7]] = (x[0], x[1])
    return [ult[k] for k in sorted(ult)]


def simulacao(B, t, valor=1000.0):
    """Valor líquido aproximado no vencimento de um investimento de hoje, com taxa de compra, IR e custódia de 0,20% a.a.
    Selic e IPCA ficam constantes no nível de hoje. Juros semestrais considerados reinvestidos na mesma taxa."""
    h = t["h"][-1]
    taxa = h[1]
    hoje = dt.date.fromisoformat(h[0])
    venc = dt.date.fromisoformat(t["venc"])
    dias = (venc - hoje).days
    anos = dias / 365.25
    if taxa is None or dias <= 0 or "Renda" in t["tipo"] or "Educa" in t["tipo"]:
        return None
    selic, ipca = ind(B, "selic"), ind(B, "ipca12")
    if "Selic" in t["tipo"]:
        if selic is None:
            return None
        anual = (1 + selic / 100) * (1 + taxa / 100) - 1
        premissa = f"Selic constante em {nf(selic, 2)}% ao ano"
    elif "IPCA" in t["tipo"]:
        if ipca is None:
            return None
        anual = (1 + ipca / 100) * (1 + taxa / 100) - 1
        premissa = f"IPCA constante em {nf(ipca, 2)}% ao ano (o dos últimos 12 meses)"
    elif "IGPM" in t["tipo"]:
        return None
    else:
        anual = taxa / 100
        premissa = "taxa prefixada: o valor bruto no vencimento já é conhecido"
    bruto = valor * (1 + anual) ** anos
    isento = "Selic" in t["tipo"] and valor <= 10_000
    custodia = 0.0 if isento else sum(valor * (1 + anual) ** (k + 0.5) * 0.002 for k in range(int(anos))) + valor * (1 + anual) ** anos * 0.002 * (anos - int(anos))
    ganho = bruto - valor - custodia
    ir = max(ganho, 0) * ir_aliquota(dias) / 100
    liq = bruto - custodia - ir
    liq_aa = (liq / valor) ** (1 / anos) - 1 if anos > 0 else None
    cdi = ind(B, "cdi")
    cdi_liq = ((1 + cdi / 100) ** anos - 1) * (1 - ir_aliquota(dias) / 100) if cdi else None
    return {"valor": valor, "bruto": bruto, "custodia": custodia, "ir": ir, "aliq": ir_aliquota(dias), "liq": liq, "liq_aa": liq_aa, "anos": anos,
            "premissa": premissa, "isento": isento, "pct_cdi": (liq / valor - 1) / cdi_liq * 100 if cdi_liq else None}


def proximos_juros(t, n=6) -> list:
    if "Juros Semestrais" not in t["tipo"]:
        return []
    venc = dt.date.fromisoformat(t["venc"])
    hoje = dt.date.fromisoformat(t["h"][-1][0])
    out, d = [], venc
    while d > hoje:
        out.append(d)
        m = d.month - 6
        d = dt.date(d.year - (m <= 0), m + 12 if m <= 0 else m, d.day)
    return sorted(out)[:n]


# ---------------------------------------------------------------- páginas
def nota_eleicao(pts) -> str:
    """Os saltos de outubro de 2026 nas taxas são do mercado, não erro de dado: explica abaixo do gráfico, sem nomes."""
    if not any("2026-10-02" <= d <= "2026-10-27" for d, _ in pts):
        return ""
    return ('<p class="sm">Os saltos de outubro de 2026 são movimentos reais do mercado: em 5/10, dia seguinte ao 1º turno das eleições, '
            'as taxas dos títulos caíram com força; em 26/10, depois do 2º turno, subiram com força, para acima do nível de antes do 1º turno, '
            'e o Tesouro recomprou títulos e cancelou leilões para acalmar o mercado.</p>')


def pg_titulo(B, t) -> str:
    h = t["h"]
    hoje = h[-1]
    nome = nome_tit(t)
    venc = dt.date.fromisoformat(t["venc"])
    anos = (venc - dt.date.fromisoformat(hoje[0])).days / 365.25
    v30, v12 = var_taxa(t, 30), var_taxa(t, 365)
    chip = lambda v, rot: (f'<span class="chip {"up" if v > 0 else "dn" if v < 0 else ""}">{rot} {"+" if v > 0 else "−" if v < 0 else ""}{nf(abs(v), 2)} p.p.</span>'  # noqa: E731
                           if v is not None else "")
    cod = t["cod"]
    hero = f"""<section class="cd hero"><div>
<p class="eyebrow">Tesouro Direto · {esc(t['tipo'])}</p>
<h1>{esc(nome)}</h1>
<div class="preco"><strong>{fmt_taxa(t, hoje[1])}</strong><span class="sm">ao ano · taxa de compra</span></div>
<div class="chips">{chip(v30, 'taxa no mês')}{chip(v12, 'taxa em 12 meses')}<span class="chip">taxas de {data_br(hoje[0])}</span></div>
<p class="ibov-linha">Investimento mínimo: <strong>{brl(minimo(hoje[3]))}</strong> (1% do título) · preço do título inteiro: {brl(hoje[3])} · vence em {data_br(t['venc'])} ({nf(anos, 1)} anos)</p>
</div><div class="acoes-btn"><button type="button" class="btn" data-carteira="{esc(cod)}">+ Minha carteira</button></div></section>"""
    tiles = [("Taxa de compra", fmt_taxa(t, hoje[1])), ("Taxa de venda (resgate hoje)", fmt_taxa(t, hoje[2])),
             ("Investimento mínimo", brl(minimo(hoje[3]))), ("Preço de compra (título inteiro)", brl(hoje[3])), ("Preço de venda", brl(hoje[4])), ("Vencimento", data_br(t["venc"])),
             ("Juros semestrais", "Sim" if "Juros Semestrais" in t["tipo"] else "Não")]
    validos = [x for x in h if x[1] is not None and x[1] > -5]
    if validos:
        mx = max(validos, key=lambda x: x[1])
        mn = min(validos, key=lambda x: x[1])
        tiles += [("Maior taxa da história", f'{fmt_taxa(t, mx[1])} <span class="sm">({data_br(mx[0])})</span>'),
                  ("Menor taxa da história", f'{fmt_taxa(t, mn[1])} <span class="sm">({data_br(mn[0])})</span>')]
    ttiles = "".join(f'<div class="ind"><p>{n}</p><strong>{v}</strong></div>' for n, v in tiles)
    termo = gs.termometro(hoje[1], mensal(t), "Taxa de compra", fmt=lambda v: fmt_taxa(t, v), lo=-5, hi=100, alto_bom=True)
    indic = (f'<section class="cd"><h2>Taxas e preços</h2><p class="sm">Do Tesouro Transparente, de {data_br(hoje[0])} (abertura do mercado). '
             f'Taxa de compra: a que você contrata comprando hoje. Taxa de venda: a usada se você vender hoje ao Tesouro. '
             f'Investimento mínimo: 1% do preço do título (0,01 título), sem valor mínimo em reais desde novembro de 2024.</p><div class="inds">{ttiles}</div>'
             + (f'<h3 class="termo-tit">Termômetro: a taxa de hoje contra a história deste título</h3><p class="sm">Para quem compra, taxa mais alta é melhor. '
                f'A barra vai da menor à maior taxa mensal desde o lançamento; o traço é hoje.</p>{termo}' if termo else "") + '</section>')
    if "Selic" in t["tipo"]:
        # No Selic a taxa fica perto de zero (Selic + 0,0x%) e varia de 0,01 em 0,01: num eixo automático, cada arredondamento
        # vira um "V". O que mostra o rendimento é o preço, que sobe todo dia útil com a Selic.
        pts = [(x[0], x[3] if x[3] else x[4]) for x in h if (x[3] or x[4])]
        graf = (f'<section class="cd"><div class="cab"><h2>Preço do título ao longo do tempo</h2>{gs.seletor_periodo()}</div>'
                f'<p class="sm">Preço de compra (ou de venda, quando o título não estava à venda), em reais. No Tesouro Selic a taxa fica perto de zero '
                f'(é somada à Selic), então o que mostra o rendimento é o preço, que sobe a cada dia útil.</p>'
                f'{gs.graficos_periodo(pts, f"Preço do {nome}", "Preço (R$)")}</section>') if len(pts) > 2 else ""
    else:
        pts = [(x[0], x[1]) for x in validos]
        graf = (f'<section class="cd"><div class="cab"><h2>Taxa ao longo do tempo</h2>{gs.seletor_periodo()}</div>'
                f'<p class="sm">Taxa de compra (ou de venda, quando o título não estava à venda), % ao ano{" acima do IPCA" if "IPCA" in t["tipo"] else ""}.</p>'
                f'{gs.graficos_periodo(pts, f"Taxa do {nome}", "Taxa (% ao ano)")}{nota_eleicao(pts)}</section>') if len(pts) > 2 else ""
    sim = simulacao(B, t)
    bsim = ""
    if sim:
        bsim = (f'<section class="cd"><h2>Quanto R$ 1.000 vira até o vencimento</h2>'
                f'<p class="sm">Comprando hoje pela taxa de compra e levando até {data_br(t["venc"])}. Premissa: {esc(sim["premissa"])}. '
                f'Custódia da B3 de 0,20% ao ano{" (isenta até R$ 10 mil no Tesouro Selic)" if "Selic" in t["tipo"] else ""}; IR de {nf(sim["aliq"], 1)}% sobre o ganho. '
                f'{"Juros semestrais considerados reinvestidos na mesma taxa (na prática, o IR é descontado a cada pagamento). " if "Juros Semestrais" in t["tipo"] else ""}'
                f'Conta aproximada, não é a do Tesouro.</p>'
                f'<div class="inds"><div class="ind"><p>Valor bruto</p><strong>{brl(sim["bruto"])}</strong></div>'
                f'<div class="ind"><p>Custódia B3</p><strong>−{brl(sim["custodia"])}</strong></div>'
                f'<div class="ind"><p>Imposto de renda</p><strong>−{brl(sim["ir"])}</strong></div>'
                f'<div class="ind"><p>Valor líquido</p><strong>{brl(sim["liq"])}</strong></div>'
                f'<div class="ind"><p>Rentabilidade líquida</p><strong>{pct(sim["liq_aa"] * 100, 2)} ao ano</strong></div>'
                + (f'<div class="ind"><p>Comparado ao CDI de hoje</p><strong>{nf(sim["pct_cdi"], 0)}% do CDI líquido</strong></div>' if sim["pct_cdi"] else "")
                + f'</div><p><a class="btn on" href="/tesouro/simulador/">Comparar com CDB, LCI e poupança</a></p></section>')
    juros = proximos_juros(t)
    bjuros = ""
    if juros:
        bjuros = (f'<section class="cd"><h2>Próximos pagamentos de juros</h2><p class="sm">Datas previstas (se cair em fim de semana ou feriado, '
                  f'o pagamento vai para o dia útil seguinte). O último coincide com o vencimento, junto com o valor de face.</p>'
                  f'<ul class="mini">{"".join(f"<li><strong>{data_br(d.isoformat())}</strong></li>" for d in juros)}</ul></section>')
    pares = [x for x in titulos(B) if x["tipo"] == t["tipo"]]
    bpares = ""
    if len(pares) > 1:
        lin = "".join(f'<tr{" class=hl" if x is t or x["slug"] == t["slug"] else ""}><td class="nm">'
                      + (f'<strong>{esc(nome_tit(x))}</strong>' if x["slug"] == t["slug"] else f'<a href="{url(x)}">{esc(nome_tit(x))}</a>')
                      + f'</td><td>{fmt_taxa(x, x["h"][-1][1])}</td><td>{brl(x["h"][-1][3])}</td><td>{data_br(x["venc"])}</td></tr>' for x in pares)
        bpares = (f'<section class="cd"><h2>Outros vencimentos do {esc(CURTO.get(t["tipo"], t["tipo"]))}</h2><div class="tw"><table class="tb"><thead><tr>'
                  f'<th class="nm">Título</th><th>Taxa de compra</th><th>Preço</th><th>Vencimento</th></tr></thead><tbody>{lin}</tbody></table></div></section>')
    texto = (f'<section class="cd texto"><h2>Como funciona</h2><p>{SOBRE.get(t["tipo"], "")}</p>'
             f'<p><strong>Imposto de renda</strong> sobre o ganho, pela tabela regressiva: 22,5% até 180 dias, 20% até 360, 17,5% até 720 e 15% acima disso. '
             f'IOF só em resgates com menos de 30 dias. <strong>Custódia da B3:</strong> 0,20% ao ano'
             f'{", com isenção até R$ 10 mil no Tesouro Selic" if "Selic" in t["tipo"] else ""}'
             f'{"; no Renda+ e no Educa+ a custódia é diferente e depende do prazo do resgate" if "Renda" in t["tipo"] or "Educa" in t["tipo"] else ""}.</p>'
             f'<p class="sm">Informação geral, não é recomendação de investimento.</p></section>')
    corpo = (f'<p class="sm migalha"><a href="/tesouro/">Tesouro Direto</a> › {esc(nome)}</p>{hero}<div class="g2">{graf}{indic}</div>'
             f'{bsim}{bjuros}{bpares}{texto}')
    tit = f"{nome}: taxa hoje, preço e rentabilidade"
    desc = (f"{nome} hoje: taxa de compra {fmt_taxa(t, hoje[1])} ao ano, preço {brl(hoje[3])}, histórico da taxa, quanto rende até {data_br(t['venc'])} "
            f"já com IR e custódia.")
    return gs.pagina(B, url(t), tit, desc, corpo, "/tesouro/")


def pg_lista(B) -> str:
    ts = titulos(B)
    d = carregar(B)
    base = d.get("data_base") or ""
    secoes = ""
    for tipo in ORDEM:
        xs = [t for t in ts if t["tipo"] == tipo]
        if not xs:
            continue
        lin = "".join(f'<tr><td class="nm"><a href="{url(t)}"><strong>{esc(nome_tit(t))}</strong></a></td><td><strong>{fmt_taxa(t, t["h"][-1][1])}</strong></td>'
                      f'<td>{brl(minimo(t["h"][-1][3]))}</td><td>{brl(t["h"][-1][3])}</td><td>{data_br(t["venc"])}</td>'
                      f'<td>{(("+" if v > 0 else "−" if v < 0 else "") + nf(abs(v), 2) + " p.p.") if (v := var_taxa(t, 30)) is not None else "–"}</td></tr>' for t in xs)
        secoes += (f'<section class="cd"><h2>{esc(CURTO.get(tipo, tipo))}</h2><p class="sm">{esc(SOBRE.get(tipo, ""))}</p>'
                   f'<div class="tw"><table class="tb"><thead><tr><th class="nm">Título</th><th>Taxa de compra</th><th>Mínimo</th><th>Preço do título</th><th>Vencimento</th><th>Taxa em 30 dias</th></tr></thead>'
                   f'<tbody>{lin}</tbody></table></div></section>')
    selic, cdi, ipca = ind(B, "selic"), ind(B, "cdi"), ind(B, "ipca12")
    inds = (f'<div class="inds"><div class="ind"><p>Selic (meta)</p><strong>{pct(selic, 2) if selic else "–"}</strong></div>'
            f'<div class="ind"><p>CDI</p><strong>{pct(cdi, 2) if cdi else "–"}</strong></div>'
            f'<div class="ind"><p>IPCA em 12 meses</p><strong>{pct(ipca, 2) if ipca else "–"}</strong></div></div>')
    graf = ""
    ref = [t for t in ts if t["tipo"] in ("Tesouro IPCA+", "Tesouro Prefixado")]
    for tipo, alvo in (("Tesouro IPCA+", 10), ("Tesouro Prefixado", 5)):
        cs = [t for t in ref if t["tipo"] == tipo]
        if not cs:
            continue
        t = min(cs, key=lambda x: abs((dt.date.fromisoformat(x["venc"]) - dt.date.fromisoformat(base or x["venc"])).days / 365 - alvo))
        pts = [(x[0], x[1]) for x in t["h"] if x[1] is not None and x[1] > -5]
        graf += (f'<section class="cd"><div class="cab"><h2>{esc(nome_tit(t))}</h2>{gs.seletor_periodo()}</div><p class="sm">Taxa de compra, % ao ano'
                 f'{" acima do IPCA" if "IPCA" in tipo else ""}. <a href="{url(t)}">Ver o título</a></p>{gs.graficos_periodo(pts, f"Taxa do {nome_tit(t)}", "Taxa (% ao ano)")}{nota_eleicao(pts)}</section>')
    corpo = (f'<section class="cd hero"><div><p class="eyebrow">Tesouro Direto</p><h1>Tesouro Direto hoje: taxas e preços de todos os títulos</h1>'
             f'<p class="lede">{len(ts)} títulos à venda, com as taxas de {data_br(base)}. Toque num título para ver o histórico da taxa, se ela está alta ou baixa '
             f'na história e quanto rende até o vencimento, já com IR e custódia.</p>{inds}'
             f'<p><a class="btn on" href="/tesouro/simulador/">Simulador: Tesouro × CDB × LCI × poupança</a></p></div></section>'
             + (f'<div class="g2">{graf}</div>' if graf else "") + secoes
             + '<section class="cd texto"><h2>Como ler</h2><p>Taxa de compra é a rentabilidade que você contrata comprando hoje e levando até o vencimento. '
               'No Tesouro Selic, ela é somada à Selic; no IPCA+, à inflação; no Prefixado, é a taxa total. Se vender antes do vencimento, o valor depende das '
               'taxas do dia: pode ganhar mais ou menos do que o contratado.</p><p class="sm">Dados do Tesouro Transparente (Tesouro Nacional) e do Banco Central. '
               'Não é recomendação de investimento.</p></section>')
    return gs.pagina(B, "/tesouro/", "Tesouro Direto hoje: taxas e preços do Tesouro Selic, Prefixado e IPCA+",
                     f"Taxas e preços de hoje de todos os títulos do Tesouro Direto: Tesouro Selic, Prefixado, IPCA+, Renda+ e Educa+, com histórico e simulação.",
                     corpo, "/tesouro/")


def pg_simulador(B) -> str:
    ts = titulos(B)
    pre = [{"n": nome_tit(t), "v": t["venc"], "tx": t["h"][-1][1]} for t in ts if t["tipo"] == "Tesouro Prefixado"]
    ipca = [{"n": nome_tit(t), "v": t["venc"], "tx": t["h"][-1][1]} for t in ts if t["tipo"] == "Tesouro IPCA+"]
    sel = [{"n": nome_tit(t), "v": t["venc"], "tx": t["h"][-1][1]} for t in ts if t["tipo"] == "Tesouro Selic"]
    tr = ind(B, "tr")
    cfg = {"selic": ind(B, "selic"), "cdi": ind(B, "cdi"), "ipca": ind(B, "ipca12"), "tr": ((1 + tr / 100) ** 12 - 1) * 100 if tr is not None else 0,
           "pre": pre, "ipcap": ipca, "sel": sel, "hoje": carregar(B).get("data_base")}
    corpo = (f'<p class="sm migalha"><a href="/tesouro/">Tesouro Direto</a> › Simulador</p><section class="cd hero"><div><p class="eyebrow">Simulador</p>'
             f'<h1>Simulador de renda fixa: Tesouro Direto, CDB, LCI, LCA e poupança</h1><p class="lede">Quanto o seu dinheiro vira em cada investimento, '
             f'já descontados IR e custódia. Taxas do Tesouro e indicadores de {data_br(cfg["hoje"] or "")}, que você pode mudar.</p></div></section>'
             f'<section class="cd calc" id="sim" data-cfg=\'{esc(json.dumps(cfg, ensure_ascii=False))}\'>'
             '<div class="sim-campos">'
             '<label>Valor investido (R$)<input id="s-valor" type="text" inputmode="decimal" value="10000"></label>'
             '<label>Prazo (anos)<input id="s-anos" type="text" inputmode="decimal" value="3"></label>'
             '<label>Selic / CDI esperado (% ao ano)<input id="s-cdi" type="text" inputmode="decimal"></label>'
             '<label>IPCA esperado (% ao ano)<input id="s-ipca" type="text" inputmode="decimal"></label>'
             '<label>CDB (% do CDI)<input id="s-cdb" type="text" inputmode="decimal" value="100"></label>'
             '<label>LCI / LCA (% do CDI)<input id="s-lci" type="text" inputmode="decimal" value="90"></label>'
             '</div><div class="tw"><table class="tb" id="s-tab"><thead><tr><th class="nm">Investimento</th><th>Valor bruto</th><th>IR</th><th>Custódia</th>'
             '<th>Valor líquido</th><th>Líquido ao ano</th></tr></thead><tbody></tbody></table></div>'
             '<p class="sm" id="s-nota"></p></section>'
             '<section class="cd texto"><h2>Premissas</h2><ul>'
             '<li>Selic, CDI e IPCA ficam constantes no prazo todo, nos valores que você escolher (começam nos de hoje).</li>'
             '<li>Tesouro Prefixado e IPCA+: o título com vencimento mais perto do prazo, pela taxa de compra de hoje, levado até o fim do prazo pela mesma taxa.</li>'
             '<li>IR pela tabela regressiva (22,5% a 15%) sobre o ganho, em todos menos LCI, LCA e poupança, que são isentas para pessoa física. '
             'Custódia da B3 de 0,20% ao ano no Tesouro, com isenção até R$ 10 mil no Tesouro Selic.</li>'
             '<li>Poupança: 0,5% ao mês mais TR quando a Selic está acima de 8,5% ao ano; 70% da Selic mais TR quando está abaixo.</li>'
             '<li>CDB, LCI e LCA têm garantia do FGC até R$ 250 mil por instituição; o Tesouro é garantido pelo Tesouro Nacional.</li></ul>'
             '<p class="sm">Conta aproximada para comparar. Não é recomendação de investimento.</p></section>'
             f'<script src="/simulador.js?v={gs.CSS_V}" defer></script>')
    return gs.pagina(B, "/tesouro/simulador/", "Simulador de renda fixa: Tesouro Direto × CDB × LCI × LCA × poupança",
                     "Compare quanto rendem Tesouro Selic, Prefixado e IPCA+, CDB, LCI, LCA e poupança no seu prazo, já com imposto de renda e taxa de custódia.",
                     corpo, "/tesouro/")


def dados_carteira(B) -> dict:
    """Títulos para a carteira: código TD..., valor de venda de hoje, tipo como setor."""
    out = {}
    for t in titulos(B, so_venda=False):
        hoje = t["h"][-1]
        p = hoje[4] or hoje[3]
        if not p:
            continue
        out[t["cod"]] = {"n": nome_tit(t), "t": "td", "u": url(t), "s": CURTO.get(t["tipo"], t["tipo"]), "p": round(p, 2), "dy": None, "r12": 0, "pv": [], "m": {}, "d": []}
        pa = _anterior_carteira(B, t, 4 if hoje[4] else 3)
        if pa:
            out[t["cod"]]["pa"] = pa
    return out


def _anterior_carteira(B, t, col):
    """Valor do dia útil anterior, para a variação do dia na carteira. None se o último preço não é do último pregão da
    bolsa ou se pode ter havido pagamento de cupom no intervalo (juros semestrais: o preço cai o valor do cupom)."""
    h = t["h"]
    if len(h) < 2 or h[-1][0] != B.ult_pregao or not h[-2][col]:
        return None
    d0, d1 = h[-2][0], h[-1][0]
    if "Semestrais" in t["tipo"]:
        a0, a1 = dt.date.fromisoformat(d0), dt.date.fromisoformat(d1)
        cupons = [dt.date(a, m, d) for a in {a0.year, a1.year} for m, d in ((1, 1), (2, 15), (5, 15), (7, 1), (8, 15), (11, 15))]
        if any(a0 < c <= a1 for c in cupons):
            return None
    return round(h[-2][col], 2)


def gerar_tesouro(B, saida, paginas: list, escrever) -> list:
    ts = titulos(B)
    if not ts:
        return []
    for caminho, html in (("/tesouro/", pg_lista(B)), ("/tesouro/simulador/", pg_simulador(B))):
        escrever(saida, caminho, html)
        paginas.append(caminho)
    for t in titulos(B, so_venda=False):
        if not t["a_venda"] and t["h"][-1][0] < (carregar(B).get("data_base") or ""):
            continue
        escrever(saida, url(t), pg_titulo(B, t))
        paginas.append(url(t))
    return ts
