"""Curso de opções (/aprenda/opcoes/): 14 aulas em sequência, cada uma com exemplos calculados com os preços do último pregão
(PETR4 quando disponível): grade real, prêmios, valor intrínseco, gregas, volatilidade e o gráfico de resultado de cada
estratégia no vencimento.

Regras conferidas em dezembro de 2026: vencimento mensal na 3ª sexta-feira e semanais nas outras sextas (código AAAABCCCWn,
sem W3); exercício automático das séries pelo menos R$ 0,01 dentro do dinheiro; strike ajustado pelos proventos em dinheiro;
IR de 15% (operações comuns) e 20% (day trade), sem a isenção de R$ 20 mil, DARF 6015.
"""
from __future__ import annotations

import math

import gerar_opcoes as go
import gerar_tesouro as gt
from gerar_site import data_br, esc, pct

nf, brl, ab = go.nf, go.brl, go.ab


def _txt(*b):
    return '<section class="cd texto">' + "".join(b) + '</section>'


def _caixa(titulo, html, nota=""):
    return f'<section class="cd aprenda-dados"><p class="eyebrow">Com os preços de hoje</p><h2>{titulo}</h2>{html}{f"<p class=sm>{nota}</p>" if nota else ""}</section>'


def _tiles(pares):
    return '<div class="inds">' + "".join(f'<div class="ind"><p>{esc(a)}</p><strong>{b}</strong></div>' for a, b in pares) + '</div>'


def _ex(B):
    return go.exemplo(B)


def _sem_dados():
    return _caixa("Exemplo indisponível", "<p>Os preços de opções do último pregão ainda não foram carregados. O exemplo volta na próxima atualização.</p>")


def _serie(x):
    return f'<strong>{esc(x["cod"])}</strong> ({"call" if x["t"] == "C" else "put"}, strike {brl(x["k"])}, último {brl(x["ult"])})'


def _cab(e):
    return (f'{esc(e["und"])} fechou {data_br(e["data"])} a <strong>{brl(e["S"])}</strong>. Vencimento usado: <strong>{data_br(e["venc"])}</strong>, '
            f'{e["du"]} dias úteis à frente.')


def _payoff(pernas, e, aria):
    return go.svg_payoff(pernas, e["S"], aria)


# ---------------------------------------------------------------- aulas
def a1(B, ctx):
    e = _ex(B)
    out = [_txt('<h2>Um contrato de direito</h2><p>Uma opção é um contrato que dá a quem compra o <strong>direito</strong>, mas não a obrigação, de '
                'comprar ou vender um ativo (uma ação, um ETF) por um preço combinado até uma data. Quem vende a opção assume a <strong>obrigação</strong> '
                'de cumprir o contrato se o comprador quiser exercer.</p><ul>'
                '<li><strong>Call (opção de compra):</strong> direito de comprar o ativo pelo preço combinado.</li>'
                '<li><strong>Put (opção de venda):</strong> direito de vender o ativo pelo preço combinado.</li>'
                '<li><strong>Titular:</strong> quem compra a opção e paga por ela. Tem o direito.</li>'
                '<li><strong>Lançador:</strong> quem vende a opção e recebe por ela. Tem a obrigação.</li>'
                '<li><strong>Prêmio:</strong> o preço da opção, pago pelo titular ao lançador. Na B3 é cotado por unidade do ativo e as opções são '
                'negociadas em lotes de 100.</li><li><strong>Strike (preço de exercício):</strong> o preço combinado para comprar ou vender o ativo.</li>'
                '<li><strong>Vencimento:</strong> a data-limite. Opções mensais de ações vencem na terceira sexta-feira do mês.</li></ul>'
                '<h2>Para que servem</h2><ul><li><strong>Proteção:</strong> uma put funciona como seguro contra a queda de uma ação que você tem.</li>'
                '<li><strong>Renda:</strong> quem tem a ação pode vender calls e receber o prêmio (a venda coberta).</li>'
                '<li><strong>Alavancagem:</strong> com pouco dinheiro, uma call ganha muito se a ação sobe, e perde tudo se não sobe.</li></ul>')]
    if not e:
        return out + [_sem_dados()]
    c = e["call_atm"]
    custo = c["ult"] * 100
    linhas = []
    for f in (0.85, 0.95, 1.0, 1.05, 1.15):
        pf = e["S"] * f
        r = (max(0, pf - c["k"]) - c["ult"]) * 100
        linhas.append(f'<tr><td class="nm">{brl(pf)} ({pct((f - 1) * 100, 0, True)})</td><td>{brl(max(0, pf - c["k"]) * 100)}</td>'
                      f'<td class="{"up" if r > 0 else "dn" if r < 0 else ""}"><strong>{("+" if r > 0 else "−" if r < 0 else "") + brl(abs(r))}</strong></td></tr>')
    out.append(_caixa(f"Comprar 100 calls de {e['und']}",
                      f'<p>{_cab(e)}</p><p>A série {_serie(c)} dá o direito de comprar {e["und"]} a {brl(c["k"])} até {data_br(e["venc"])}. '
                      f'Comprar 100 custa <strong>{brl(custo)}</strong>, contra {brl(e["S"] * 100)} para comprar 100 ações.</p>'
                      '<div class="tw"><table class="tb"><thead><tr><th class="nm">Ação no vencimento</th><th>Opções valem</th><th>Resultado</th></tr></thead>'
                      f'<tbody>{"".join(linhas)}</tbody></table></div>' + _payoff([("C", c["k"], c["ult"], 1)], e, f"Resultado de comprar calls de {e['und']}"),
                      'Sem custos e impostos. O risco máximo do titular é o prêmio pago.'))
    return out


def a2(B, ctx):
    e = _ex(B)
    out = [_txt('<h2>O código</h2><p>O código de uma opção mensal tem quatro letras do ativo, uma letra de tipo e mês, e um número de série. '
                'Exemplo: <strong>PETRL45</strong>.</p><ul><li><strong>PETR:</strong> o ativo (Petrobras). O ativo exato (PETR3 ou PETR4) fica na '
                'especificação da série; a grade do site já separa.</li><li><strong>L:</strong> letras de <strong>A a L são calls</strong>, de janeiro (A) a '
                'dezembro (L); de <strong>M a X são puts</strong>, de janeiro (M) a dezembro (X). PETRX45 seria uma put de dezembro.</li>'
                '<li><strong>45:</strong> o número da série. <strong>Não é necessariamente o strike</strong>: quando a ação paga dividendos, a B3 reduz o '
                'strike e o número fica igual. Sempre confira o strike na grade.</li></ul>'
                '<p><strong>Semanais:</strong> nos ativos mais negociados há vencimentos em todas as sextas, menos a terceira (que é a mensal). O código ganha '
                '<strong>W1, W2, W4 ou W5</strong> no fim, indicando a sexta-feira do mês: PETRL420W2 vence na segunda sexta de dezembro.</p>'
                '<h2>A grade</h2><p>A grade (ou cadeia) lista as séries de um ativo por vencimento e strike. Em cada linha: o código, o strike, o último '
                'preço, os negócios do dia e, no site, a volatilidade implícita e o delta. As séries com strike perto do preço da ação ("no dinheiro") '
                'costumam ser as mais negociadas.</p><p>Outros detalhes da grade: <strong>eur.</strong> marca opções europeias (só exercem no vencimento) e '
                'séries com "FM" no nome têm formador de mercado, que mantém ofertas de compra e venda.</p>')]
    if not e:
        return out + [_sem_dados()]
    cad = go.cadeia(B, e["und"]).get(e["venc"], {})
    calls = sorted([x for x in cad.get("C", []) if abs(x["k"] / e["S"] - 1) <= 0.08], key=lambda x: x["k"])
    out.append(_caixa(f"Um pedaço real da grade de {e['und']}", f'<p>{_cab(e)}</p>' + go.tabela_lado(calls, e["S"], "Calls perto do dinheiro"),
                      f'Linha destacada: a mais perto do dinheiro; sombreadas: dentro do dinheiro. <a href="{go.url(e["und"])}">Grade completa de {e["und"]}</a>'))
    return out


def a3(B, ctx):
    O = go.carregar(B)
    vs = go.proximos_vencimentos(O["data"]) if O["data"] else []
    cal = "".join(f'<li><strong>{data_br(v.isoformat())}</strong><span>mensal</span></li>' for v in vs[:4])
    out = [_txt('<h2>Americanas e europeias</h2><p><strong>Americana:</strong> o titular pode exercer em qualquer dia até o vencimento. '
                '<strong>Europeia:</strong> só no dia do vencimento. Na B3, a maioria das puts é europeia; as calls existem nos dois estilos. Na prática, '
                'quase ninguém exerce uma call americana antes, porque vender a opção costuma render mais (ela ainda tem valor de tempo).</p>'
                '<h2>O dia do vencimento</h2><p>Opções mensais de ações e ETFs vencem na <strong>terceira sexta-feira do mês</strong>; as semanais, nas '
                'outras sextas. O último dia de negociação é o próprio vencimento. Depois do fechamento:</p><ul>'
                '<li>Séries <strong>pelo menos R$ 0,01 dentro do dinheiro</strong> são <strong>exercidas automaticamente</strong> pela B3. Quem não '
                'quer o exercício precisa avisar a corretora.</li><li>Séries fora do dinheiro <strong>"viram pó"</strong>: expiram sem valor. O titular '
                'perde o prêmio; o lançador fica com ele.</li></ul>'
                '<h2>O que acontece no exercício</h2><ul><li><strong>Call exercida:</strong> o titular compra as ações pelo strike e o lançador entrega.'
                '</li><li><strong>Put exercida:</strong> o titular vende as ações pelo strike e o lançador compra.</li></ul>'
                '<p>Quem tem uma opção dentro do dinheiro e não tem dinheiro (ou ações) para o exercício costuma vender a opção antes, no próprio dia '
                'do vencimento. O exercício é liquidado como uma compra ou venda de ações comum.</p>'
                '<h2>Proventos</h2><p>Quando a ação paga dividendos ou JCP, a B3 <strong>reduz o strike</strong> das opções pelo valor do provento na data '
                'ex. Assim, nem quem tem a call nem quem tem a put perde com a queda "técnica" do preço da ação.</p>')]
    if cal:
        out.append(_caixa("Próximos vencimentos mensais", f'<ul class="mini">{cal}</ul>', '<a href="/opcoes/">Calendário completo e ativos com opções</a>'))
    return out


def a4(B, ctx):
    e = _ex(B)
    out = [_txt('<h2>Dentro, no e fora do dinheiro</h2><ul><li><strong>Dentro do dinheiro (ITM):</strong> exercer hoje daria lucro. Call com strike '
                'abaixo do preço da ação; put com strike acima.</li><li><strong>No dinheiro (ATM):</strong> strike perto do preço da ação.</li>'
                '<li><strong>Fora do dinheiro (OTM):</strong> exercer hoje não compensaria. Call com strike acima do preço; put com strike abaixo.</li></ul>'
                '<h2>Valor intrínseco e extrínseco</h2><p>O prêmio tem duas partes:</p><ul><li><strong>Valor intrínseco:</strong> o que a opção valeria '
                'se fosse exercida agora. Call: preço da ação − strike (se positivo). Put: strike − preço da ação (se positivo). Fora do dinheiro, é zero.</li>'
                '<li><strong>Valor extrínseco (de tempo):</strong> o resto do prêmio. É quanto se paga pela chance de a opção ganhar valor até o vencimento. '
                'Vai encolhendo com o passar dos dias e chega a zero no vencimento.</li></ul>'
                '<p>Opções no dinheiro têm o maior valor extrínseco. Opções muito dentro do dinheiro são quase só valor intrínseco e se movem quase como a ação.</p>')]
    if not e:
        return out + [_sem_dados()]
    cad = go.cadeia(B, e["und"]).get(e["venc"], {})
    calls = sorted([x for x in cad.get("C", []) if x["hoje"] and abs(x["k"] / e["S"] - 1) <= 0.12], key=lambda x: x["k"])
    sel = calls[:: max(1, len(calls) // 6)][:7]
    lin = []
    for x in sel:
        intr = max(0.0, e["S"] - x["k"])
        extr = max(0.0, x["ult"] - intr)
        situ = "dentro" if x["k"] < e["S"] * 0.98 else "fora" if x["k"] > e["S"] * 1.02 else "no dinheiro"
        lin.append(f'<tr><td class="nm"><strong>{esc(x["cod"])}</strong><br><span class="sm">{situ}</span></td><td>{brl(x["k"])}</td><td>{brl(x["ult"])}</td>'
                   f'<td>{brl(intr)}</td><td>{brl(extr)}</td></tr>')
    out.append(_caixa(f"Calls de {e['und']}: quanto do prêmio é tempo", f'<p>{_cab(e)}</p><div class="tw"><table class="tb"><thead><tr><th class="nm">Série</th>'
                      f'<th>Strike</th><th>Prêmio</th><th>Intrínseco</th><th>Extrínseco</th></tr></thead><tbody>{"".join(lin)}</tbody></table></div>',
                      'Pelo último negócio do dia. Repare como o valor extrínseco é maior perto do dinheiro.'))
    return out


def a5(B, ctx):
    e = _ex(B)
    out = [_txt('<h2>Os cinco fatores</h2><p>O prêmio de uma opção depende de:</p><ol><li><strong>Preço da ação:</strong> sobe, a call vale mais e a put menos.</li>'
                '<li><strong>Strike:</strong> quanto mais perto (ou dentro) do dinheiro, mais cara.</li><li><strong>Prazo:</strong> mais tempo, mais chance de '
                'a opção dar lucro, prêmio maior.</li><li><strong>Juros:</strong> juros maiores encarecem um pouco as calls e barateiam as puts.</li>'
                '<li><strong>Volatilidade:</strong> quanto mais a ação oscila, maior a chance de grandes movimentos e mais caras as opções. É o único fator '
                'que não se observa diretamente.</li></ol>'
                '<h2>Black-Scholes, sem susto</h2><p>O modelo de Black-Scholes junta esses cinco fatores numa fórmula para o preço "justo" de uma opção. '
                'A B3 usa a mesma ideia no seu manual de apreçamento, com o prazo em dias úteis divididos por 252. Como preço, strike, prazo e juros são '
                'conhecidos, dá para fazer a conta ao contrário: a partir do prêmio negociado, descobrir que volatilidade o mercado está embutindo. '
                'Essa é a <strong>volatilidade implícita</strong>, que o site calcula para cada série.</p>'
                '<p>O modelo é uma simplificação (supõe que a volatilidade é constante e que os preços se movem de um jeito "bem comportado"), mas é a '
                'linguagem comum do mercado de opções.</p>')]
    if not e:
        return out + [_sem_dados()]
    c = e["call_atm"]
    T, r, iv = c["du"] / 252, e["r"], (c["iv"] or 30) / 100
    base = go.oc.bs("C", e["S"], c["k"], T, r, iv)
    cen = [("Hoje (modelo com a VI da série)", base), ("Ação 5% mais cara", go.oc.bs("C", e["S"] * 1.05, c["k"], T, r, iv)),
           ("Metade do prazo", go.oc.bs("C", e["S"], c["k"], T / 2, r, iv)), ("Volatilidade 10 pontos maior", go.oc.bs("C", e["S"], c["k"], T, r, iv + 0.10)),
           ("Volatilidade 10 pontos menor", go.oc.bs("C", e["S"], c["k"], T, r, max(0.02, iv - 0.10)))]
    lin = "".join(f'<tr><td class="nm">{a}</td><td><strong>{brl(v)}</strong></td><td>{pct((v / base - 1) * 100, 0, True) if base else "–"}</td></tr>' for a, v in cen)
    out.append(_caixa(f"Quanto vale a call {esc(c['cod'])} em cada cenário",
                      f'<p>{_cab(e)} Série {_serie(c)}, volatilidade implícita {pct(c["iv"], 1)}, CDI de {pct(gt.ind(B, "cdi"), 2)}.</p>'
                      f'<div class="tw"><table class="tb"><thead><tr><th class="nm">Cenário</th><th>Prêmio teórico</th><th>Variação</th></tr></thead><tbody>{lin}</tbody></table></div>',
                      'Cada linha muda um fator e mantém os outros. Black-Scholes, prazo em dias úteis/252.'))
    return out


def a6(B, ctx):
    e = _ex(B)
    out = [_txt('<h2>Delta</h2><p>Quanto o prêmio muda quando a ação sobe R$ 1. Call: de 0 a 1; put: de 0 a −1. Uma call com delta 0,50 ganha cerca de '
                'R$ 0,50 se a ação sobe R$ 1. O delta também é uma estimativa grosseira da chance de a opção terminar dentro do dinheiro.</p>'
                '<h2>Gama</h2><p>Quanto o delta muda quando a ação sobe R$ 1. É maior nas opções no dinheiro e perto do vencimento: ali o delta pula de '
                'perto de 0 para perto de 1 com pequenos movimentos.</p>'
                '<h2>Theta</h2><p>Quanto o prêmio perde por dia que passa, com o resto constante. É o "aluguel" que o titular paga e o lançador recebe. '
                'Acelera nas últimas semanas antes do vencimento.</p>'
                '<h2>Vega</h2><p>Quanto o prêmio muda se a volatilidade implícita sobe 1 ponto percentual. Opções longas e no dinheiro têm vega maior.</p>'
                '<p>Juntas, as gregas mostram de onde vem o risco de uma posição: do preço (delta e gama), do tempo (theta) ou da volatilidade (vega).</p>')]
    if not e:
        return out + [_sem_dados()]
    lin = []
    for x in (e["call_atm"], e["call_otm"], e["put_atm"], e["put_otm"]):
        g = x["g"]
        if not g:
            continue
        lin.append(f'<tr><td class="nm"><strong>{esc(x["cod"])}</strong><br><span class="sm">{"call" if x["t"] == "C" else "put"} {brl(x["k"])}</span></td>'
                   f'<td>{brl(x["ult"])}</td><td>{nf(g["delta"], 2)}</td><td>{nf(g["gama"], 3)}</td><td>{brl(g["theta"], 3)}</td><td>{brl(g["vega"], 3)}</td></tr>')
    out.append(_caixa(f"As gregas de quatro séries de {e['und']}", f'<p>{_cab(e)}</p><div class="tw"><table class="tb"><thead><tr><th class="nm">Série</th><th>Prêmio</th>'
                      f'<th>Delta</th><th>Gama</th><th>Theta (dia)</th><th>Vega (1 ponto)</th></tr></thead><tbody>{"".join(lin)}</tbody></table></div>',
                      'Por opção. Theta em R$ por dia útil; vega em R$ por ponto de volatilidade. Calculadas com a volatilidade implícita de cada série.'))
    return out


def a7(B, ctx):
    e = _ex(B)
    out = [_txt('<h2>Duas volatilidades</h2><ul><li><strong>Histórica:</strong> quanto a ação oscilou de fato, medida pelo desvio-padrão dos retornos '
                'diários, anualizado. Olha para trás.</li><li><strong>Implícita:</strong> quanto o preço das opções diz que a ação vai oscilar até o '
                'vencimento. Olha para a frente.</li></ul>'
                '<p>Uma volatilidade de 30% ao ano quer dizer, grosso modo, que em um ano a ação fica dentro de ±30% do preço atual em cerca de dois terços '
                'dos cenários. Para um mês, divide-se pela raiz de 12: cerca de ±8,7%.</p>'
                '<h2>Opção cara ou barata</h2><p>Comparar a implícita com a histórica e com a própria faixa de 12 meses ajuda a saber se as opções estão '
                'caras ou baratas para aquele ativo:</p><ul><li><strong>Implícita alta</strong> (percentil alto, ou bem acima da histórica): '
                'favorece quem vende opções, desde que entenda o risco; é comum antes de balanços e em crises.</li><li><strong>Implícita baixa:</strong> '
                'favorece quem compra opções, porque a proteção e as apostas estão mais baratas.</li></ul>'
                '<p>Nada garante que a volatilidade vai voltar à média. Mas é o primeiro número que um operador de opções olha.</p>')]
    if not e:
        return out + [_sem_dados()]
    y = e["y"]
    mov = e["S"] * (y["vi"] or 0) / 100 * math.sqrt(e["du"] / 252)
    out.append(_caixa(f"{e['und']} hoje", _tiles([("Volatilidade implícita (1 mês)", pct(y["vi"], 1)), ("Volatilidade histórica (21 pregões)", pct(y["vh"], 1)),
                                                 ("Faixa usual da implícita em 12 meses", f'{pct(y["vi_min"], 0)} a {pct(y["vi_max"], 0)}'),
                                                 (f"Movimento esperado até {data_br(e['venc'])[:5]}", f'± {brl(mov)} ({pct(mov / e["S"] * 100, 1)})')]),
                      f'Movimento esperado = preço × volatilidade implícita × raiz do prazo (um desvio-padrão). <a href="{go.url(e["und"])}">Gráfico da volatilidade de {e["und"]}</a>'))
    unds = [u for u in go.ativos(B) if go.resumo(B, u)["rank"] is not None][:12]
    if unds:
        lin = "".join(f'<tr><td class="nm"><a href="{go.url(u)}"><strong>{u}</strong></a></td><td>{pct(go.resumo(B, u)["vi"], 1)}</td><td>{pct(go.resumo(B, u)["vh"], 1)}</td>'
                      f'<td>{nf(go.resumo(B, u)["rank"], 0)}%</td></tr>' for u in unds)
        out.append(_caixa("Os ativos mais negociados", f'<div class="tw"><table class="tb"><thead><tr><th class="nm">Ativo</th><th>VI</th><th>VH</th>'
                          f'<th>Percentil da VI (12m)</th></tr></thead><tbody>{lin}</tbody></table></div>', 'Percentil: em quantos % dos pregões do último ano a VI foi menor que hoje. Faixa usual: onde a VI ficou em 90% dos pregões.'))
    return out


def a8(B, ctx):
    e = _ex(B)
    out = [_txt('<h2>Comprar call: aposta na alta</h2><p>Quem compra uma call "a seco" (sem ter a ação) aposta que a ação vai subir acima do strike '
                'mais o prêmio até o vencimento. O risco é limitado ao prêmio; o ganho, em tese, é ilimitado. O problema é a probabilidade: a ação precisa '
                'subir, e subir rápido, porque o valor de tempo derrete todo dia.</p>'
                '<h2>Comprar put: aposta na queda (ou seguro)</h2><p>A put ganha valor quando a ação cai abaixo do strike. Sem ter a ação, é uma aposta '
                'na queda; tendo, é um seguro (próxima aula).</p>'
                '<h2>Cuidados</h2><ul><li>A maior parte das opções compradas fora do dinheiro vira pó. Não use dinheiro que você não pode perder inteiro.</li>'
                '<li>Liquidez importa: a diferença entre oferta de compra e de venda pode comer boa parte do ganho.</li>'
                '<li>Volatilidade implícita alta encarece a compra: mesmo acertando a direção, dá para perder se a volatilidade cair depois.</li></ul>')]
    if not e:
        return out + [_sem_dados()]
    c, p = e["call_atm"], e["put_atm"]
    ec, ep = go.empates([("C", c["k"], c["ult"], 1)], e["S"]), go.empates([("P", p["k"], p["ult"], 1)], e["S"])
    out.append(_caixa(f"Comprar a call {esc(c['cod'])}", f'<p>{_cab(e)} Série {_serie(c)}.</p>' + _tiles([
        ("Custo de 100 opções", brl(c["ult"] * 100)), ("Ponto de empate no vencimento", brl(ec[0]) if ec else "–"),
        ("A ação precisa subir", pct((ec[0] / e["S"] - 1) * 100, 1) if ec else "–"), ("Perda máxima", brl(c["ult"] * 100))])
        + _payoff([("C", c["k"], c["ult"], 1)], e, "Resultado da compra de call")))
    out.append(_caixa(f"Comprar a put {esc(p['cod'])}", f'<p>Série {_serie(p)}.</p>' + _tiles([
        ("Custo de 100 opções", brl(p["ult"] * 100)), ("Ponto de empate no vencimento", brl(ep[0]) if ep else "–"),
        ("A ação precisa cair", pct((1 - ep[0] / e["S"]) * 100, 1) if ep else "–"), ("Perda máxima", brl(p["ult"] * 100))])
        + _payoff([("P", p["k"], p["ult"], 1)], e, "Resultado da compra de put")))
    return out


def a9(B, ctx):
    e = _ex(B)
    out = [_txt('<h2>Como funciona</h2><p>Quem tem a ação vende calls com strike acima do preço atual e recebe o prêmio. Três cenários no vencimento:</p><ul>'
                '<li><strong>A ação fica abaixo do strike:</strong> a call vira pó, você fica com as ações e com o prêmio. Pode repetir no mês seguinte.</li>'
                '<li><strong>A ação passa do strike:</strong> a call é exercida e você vende as ações pelo strike. O ganho é limitado: strike + prêmio.</li>'
                '<li><strong>A ação cai:</strong> o prêmio amortece um pouco a queda, mas a perda nas ações continua.</li></ul>'
                '<p>É chamada de coberta porque as ações ficam depositadas como garantia: se houver exercício, já estão lá para entregar. É a estratégia '
                'com opções mais usada por quem investe a longo prazo, mas tem um custo: abrir mão da alta acima do strike.</p>'
                '<h2>Como escolher</h2><ul><li><strong>Strike mais alto:</strong> prêmio menor, mais espaço para a ação subir.</li><li><strong>Strike mais '
                'baixo:</strong> prêmio maior, mais chance de exercício.</li><li>Evite meses com balanço ou provento grande se não quiser surpresas, e '
                'compare a taxa do prêmio com o CDI do período.</li></ul>')]
    if not e:
        return out + [_sem_dados()]
    c = e["call_otm"]
    taxa = c["ult"] / e["S"] * 100
    anual = ((1 + taxa / 100) ** (252 / max(1, e["du"])) - 1) * 100
    exerc = (c["k"] + c["ult"]) / e["S"] * 100 - 100
    cdi_p = ((1 + (gt.ind(B, "cdi") or 0) / 100) ** (e["du"] / 252) - 1) * 100
    pernas = [("A", e["S"], 0, 1), ("C", c["k"], c["ult"], -1)]
    out.append(_caixa(f"Venda coberta com a {esc(c['cod'])}", f'<p>{_cab(e)} Quem tem 100 ações vende 100 calls {_serie(c)}.</p>' + _tiles([
        ("Prêmio recebido", brl(c["ult"] * 100)), ("Taxa no período (prêmio ÷ preço)", pct(taxa, 2)),
        ("Equivale a, ao ano (se repetida)", pct(anual, 1)), ("CDI no mesmo período", pct(cdi_p, 2)),
        ("Resultado máximo, se exercida", pct(exerc, 2)), ("Proteção contra queda", f'até {brl(e["S"] - c["ult"])}')])
        + _payoff(pernas, e, "Resultado da venda coberta (ações + call vendida)"),
        'A anualização supõe repetir a operação com a mesma taxa, o que não é garantido.'))
    return out


def a10(B, ctx):
    e = _ex(B)
    out = [_txt('<h2>Put como seguro</h2><p>Quem tem a ação e compra uma put garante um preço mínimo de venda (o strike) até o vencimento. Se a ação despencar, '
                'a put compensa a perda abaixo do strike. O custo é o prêmio: como qualquer seguro, se nada acontece, foi dinheiro gasto. Puts um pouco '
                'fora do dinheiro são mais baratas e funcionam como uma franquia.</p>'
                '<h2>Venda de put: comprar com desconto</h2><p>O lado oposto: vender uma put e receber o prêmio, com dinheiro separado para comprar as ações '
                'se for exercido. Se a ação ficar acima do strike, você fica com o prêmio; se cair abaixo, compra as ações pelo strike, com custo efetivo de '
                'strike − prêmio. Faz sentido para quem já queria comprar a ação naquele preço.</p>'
                '<p><strong>Cuidado:</strong> vender put sem ter o dinheiro para o exercício é alavancagem. Numa queda forte, a perda pode ser muito maior que o '
                'prêmio recebido, e a corretora pede garantia (margem).</p>')]
    if not e:
        return out + [_sem_dados()]
    p = e["put_otm"]
    custo = p["ult"] / e["S"] * 100
    pernas = [("A", e["S"], 0, 1), ("P", p["k"], p["ult"], 1)]
    pior = (p["k"] - e["S"] - p["ult"]) / e["S"] * 100
    out.append(_caixa(f"Proteger 100 ações de {e['und']} com a {esc(p['cod'])}", f'<p>{_cab(e)} Série {_serie(p)}.</p>' + _tiles([
        ("Custo da proteção", f'{brl(p["ult"] * 100)} ({pct(custo, 2)} do valor)'), ("Preço mínimo garantido", brl(p["k"])),
        ("Pior resultado até o vencimento", pct(pior, 1))]) + _payoff(pernas, e, "Resultado de ações com put de proteção")))
    pa = e["put_atm"]
    efetivo = pa["k"] - pa["ult"]
    taxa = pa["ult"] / pa["k"] * 100
    out.append(_caixa(f"Vender a put {esc(pa['cod'])}", f'<p>Série {_serie(pa)}.</p>' + _tiles([
        ("Prêmio recebido (100 opções)", brl(pa["ult"] * 100)), ("Dinheiro separado para o exercício", brl(pa["k"] * 100)),
        ("Taxa sobre o dinheiro separado", pct(taxa, 2)), ("Preço efetivo se exercida", f'{brl(efetivo)} ({pct((efetivo / e["S"] - 1) * 100, 1, True)} do preço de hoje)')])
        + _payoff([("P", pa["k"], pa["ult"], -1)], e, "Resultado da venda de put")))
    return out


def a11(B, ctx):
    e = _ex(B)
    out = [_txt('<h2>Trava de alta com calls</h2><p>Compra uma call de strike mais baixo e vende uma de strike mais alto, mesmo vencimento. O prêmio '
                'recebido na venda barateia a compra. Em troca, o ganho fica limitado à diferença entre os strikes menos o custo. Risco e ganho '
                'máximos conhecidos desde o início.</p>'
                '<h2>Trava de baixa com puts</h2><p>O espelho: compra uma put de strike mais alto e vende uma de strike mais baixo. Ganha se a ação cair, '
                'com ganho e perda limitados.</p>'
                '<h2>Borboleta</h2><p>Combina três strikes (compra 1 baixo, vende 2 do meio, compra 1 alto). Ganha se a ação terminar perto do strike do '
                'meio; custa pouco e tem perda limitada. É uma aposta de que a ação vai ficar parada.</p>'
                '<p>Travas são a forma mais controlada de usar opções para apostar em direção: você sabe o pior cenário antes de entrar. Atenção aos '
                'custos de corretagem e à liquidez das duas pontas.</p>')]
    if not e:
        return out + [_sem_dados()]
    c1, c2 = e["call_atm"], e["call_otm"]
    if c2["k"] > c1["k"]:
        custo = c1["ult"] - c2["ult"]
        pernas = [("C", c1["k"], c1["ult"], 1), ("C", c2["k"], c2["ult"], -1)]
        emp = go.empates(pernas, e["S"])
        out.append(_caixa(f"Trava de alta: compra {esc(c1['cod'])}, vende {esc(c2['cod'])}", f'<p>{_cab(e)}</p><ul><li>Compra {_serie(c1)}</li><li>Vende {_serie(c2)}</li></ul>'
                          + _tiles([("Custo (100 travas)", brl(custo * 100)), ("Ganho máximo", brl((c2["k"] - c1["k"] - custo) * 100)),
                                    ("Perda máxima", brl(custo * 100)), ("Ponto de empate", brl(emp[0]) if emp else "–")])
                          + _payoff(pernas, e, "Resultado da trava de alta")))
    p1, p2 = e["put_atm"], e["put_otm"]
    if p2["k"] < p1["k"]:
        custo = p1["ult"] - p2["ult"]
        pernas = [("P", p1["k"], p1["ult"], 1), ("P", p2["k"], p2["ult"], -1)]
        out.append(_caixa(f"Trava de baixa: compra {esc(p1['cod'])}, vende {esc(p2['cod'])}", _tiles([
            ("Custo (100 travas)", brl(custo * 100)), ("Ganho máximo", brl((p1["k"] - p2["k"] - custo) * 100)), ("Perda máxima", brl(custo * 100))])
            + _payoff(pernas, e, "Resultado da trava de baixa")))
    return out


def a12(B, ctx):
    e = _ex(B)
    out = [_txt('<h2>Straddle: aposta no movimento</h2><p>Compra uma call e uma put do mesmo strike (no dinheiro) e vencimento. Ganha se a ação se mover '
                'muito, para qualquer lado; perde os dois prêmios se ela ficar parada. É uma aposta de que a volatilidade real vai superar a implícita.</p>'
                '<h2>Strangle</h2><p>Igual, mas com a call e a put fora do dinheiro. Mais barato, precisa de um movimento maior.</p>'
                '<h2>O lado vendido</h2><p>Vender straddle ou strangle é apostar que a ação vai ficar parada. O ganho é limitado aos prêmios e a perda, '
                'ilimitada. É uma das estratégias mais arriscadas: poucos meses ruins apagam anos de prêmios.</p>'
                '<p>Compare sempre o movimento que a estratégia precisa com o movimento que a volatilidade implícita sugere (aula de volatilidade).</p>')]
    if not e:
        return out + [_sem_dados()]
    c, p = e["call_atm"], e["put_atm"]
    custo = c["ult"] + p["ult"]
    pernas = [("C", c["k"], c["ult"], 1), ("P", p["k"], p["ult"], 1)]
    emp = go.empates(pernas, e["S"])
    mov = e["S"] * (e["y"]["vi"] or 0) / 100 * math.sqrt(e["du"] / 252)
    out.append(_caixa(f"Straddle de {e['und']} até {data_br(e['venc'])[:5]}", f'<p>{_cab(e)}</p><ul><li>Compra {_serie(c)}</li><li>Compra {_serie(p)}</li></ul>'
                      + _tiles([("Custo (100 de cada)", brl(custo * 100)), ("Empates", " e ".join(brl(x) for x in emp[:2]) if emp else "–"),
                                ("Movimento necessário", pct(custo / e["S"] * 100, 1)), ("Movimento esperado pela VI", pct(mov / e["S"] * 100, 1))])
                      + _payoff(pernas, e, "Resultado do straddle comprado")))
    return out


def a13(B, ctx):
    e = _ex(B)
    out = [_txt('<h2>Os riscos que mais pegam</h2><ul>'
                '<li><strong>Perder tudo:</strong> quem compra opções perde todo o prêmio se a opção virar pó, o que acontece com a maioria das opções '
                'compradas fora do dinheiro.</li><li><strong>Venda descoberta:</strong> vender calls sem ter a ação (ou puts sem o dinheiro) tem perda '
                'potencialmente muito maior que o prêmio recebido.</li>'
                '<li><strong>Margem e chamada de garantia:</strong> a B3 exige garantia de quem vende opções. Se o mercado anda contra, a corretora pede mais '
                'garantia e pode zerar a posição no pior momento.</li><li><strong>Liquidez:</strong> séries pouco negociadas têm oferta de compra e venda '
                'distantes; sair da posição pode custar caro. Prefira séries com formador de mercado e muitos negócios.</li>'
                '<li><strong>Exercício inesperado:</strong> opções americanas podem ser exercidas antes, e opções dentro do dinheiro são exercidas '
                'automaticamente no vencimento.</li><li><strong>Alavancagem:</strong> opções movem muito mais que a ação em percentual. É o que atrai e o que '
                'destrói contas.</li><li><strong>Eventos:</strong> balanços, dividendos grandes e notícias causam saltos de preço que nenhuma grega prevê.</li></ul>'
                '<h2>Boas práticas</h2><ul><li>Comece pelo lado coberto (venda coberta, put de proteção) e por travas, com risco conhecido.</li>'
                '<li>Defina antes quanto aceita perder e não aumente a posição para "recuperar".</li><li>Tamanho: o valor em opções compradas deve ser uma '
                'fração pequena da carteira.</li><li>Leia o termo de ciência de risco da corretora e o funcionamento de margem antes de operar.</li></ul>')]
    if not e:
        return out
    c = e["call_atm"]
    perda = (e["S"] * 1.2 - c["k"] - c["ult"]) * 100
    out.append(_caixa("Venda descoberta: o que um dia ruim faz", f'<p>{_cab(e)} Quem vende 100 calls {_serie(c)} sem ter as ações recebe {brl(c["ult"] * 100)}. '
                      f'Se {e["und"]} subir 20% até o vencimento, o prejuízo é de cerca de <strong>{brl(perda)}</strong>, '
                      f'{nf(perda / (c["ult"] * 100), 1)} vezes o prêmio recebido.</p>' + _payoff([("C", c["k"], c["ult"], -1)], e, "Resultado da venda de call descoberta")))
    return out


def a14(B, ctx):
    e = _ex(B)
    out = [_txt('<h2>As regras</h2><ul><li><strong>Alíquota:</strong> 15% sobre o lucro em operações comuns e 20% em day trade.</li>'
                '<li><strong>Sem isenção:</strong> a isenção de R$ 20 mil por mês vale só para a venda de ações no mercado à vista, não para opções.</li>'
                '<li><strong>Como pagar:</strong> você mesmo calcula e paga por DARF (código 6015) até o último dia útil do mês seguinte. A corretora retém só '
                'o "dedo-duro" (0,005% do valor das vendas nas operações comuns, 1% do lucro no day trade).</li>'
                '<li><strong>Prejuízos</strong> com opções podem ser abatidos de lucros futuros em operações comuns na bolsa (e day trade com day trade).</li></ul>'
                '<h2>Prêmio, pó e exercício</h2><ul><li><strong>Comprou e vendeu a opção:</strong> lucro ou prejuízo = venda − compra.</li>'
                '<li><strong>Virou pó:</strong> o titular registra o prêmio como prejuízo e o lançador como ganho, no mês do vencimento.</li>'
                '<li><strong>Call exercida:</strong> para o titular, o custo das ações é o strike mais o prêmio pago. Para o lançador, o preço de venda das '
                'ações é o strike mais o prêmio recebido, e o lucro é apurado contra o custo médio das ações entregues.</li>'
                '<li><strong>Put exercida:</strong> para o lançador, o custo das ações compradas é o strike menos o prêmio recebido. Para o titular, o preço '
                'de venda é o strike menos o prêmio pago.</li></ul>'
                '<p>Na declaração anual, as operações vão mês a mês na ficha de Renda Variável, e opções em aberto em 31/12 em Bens e Direitos pelo custo.</p>'
                '<p class="sm">Informação geral, não substitui a orientação de um contador.</p>')]
    if e:
        c = e["call_otm"]
        lucro = c["ult"] * 100
        out.append(_caixa("Exemplo: venda coberta que virou pó", f'<p>Quem vendeu 100 calls {_serie(c)} e viu a opção virar pó no vencimento registra um ganho de '
                          f'{brl(lucro)} naquele mês e paga {brl(lucro * 0.15)} de IR (15%), por DARF, até o último dia útil do mês seguinte, se não tiver '
                          f'prejuízos anteriores para abater.</p>'))
    return out


AULAS = [
    ("o-que-e-opcao", "O que é opção: call, put, titular, lançador e prêmio", "O que é opção", "Os conceitos básicos e para que servem as opções, com um exemplo real de compra de call.", a1),
    ("como-ler-a-grade", "Como ler o código e a grade de opções", "Como ler a grade", "Letras dos meses, calls e puts, semanais, strike ajustado e um pedaço real da grade.", a2),
    ("vencimento-e-exercicio", "Vencimento e exercício: opções americanas, europeias e o exercício automático", "Vencimento e exercício", "O que acontece na terceira sexta-feira, quem exerce, quem vira pó e o ajuste por proventos.", a3),
    ("dentro-e-fora-do-dinheiro", "Dentro, no e fora do dinheiro: valor intrínseco e extrínseco", "Dentro e fora do dinheiro", "As duas partes do prêmio, com a conta feita em séries reais.", a4),
    ("o-que-move-o-preco", "O que move o preço de uma opção: Black-Scholes sem fórmula assustadora", "O que move o preço", "Os cinco fatores e o que acontece com o prêmio quando cada um muda.", a5),
    ("gregas", "As gregas: delta, gama, theta e vega", "As gregas", "Como o prêmio reage ao preço, ao tempo e à volatilidade, com as gregas de séries de hoje.", a6),
    ("volatilidade", "Volatilidade implícita e histórica: quando a opção está cara ou barata", "Volatilidade", "Implícita x histórica, faixa de 12 meses e o movimento que o mercado espera.", a7),
    ("comprar-opcoes", "Comprar call e put a seco: alavancagem e o risco de perder o prêmio", "Comprar opções", "Ponto de empate, perda máxima e o gráfico de resultado de uma call e de uma put.", a8),
    ("venda-coberta", "Venda coberta: como funciona, quanto rende e o que se perde", "Venda coberta", "A estratégia mais usada por quem tem ações, com a taxa de hoje comparada ao CDI.", a9),
    ("put-protecao-e-venda-de-put", "Put como seguro e venda de put para comprar com desconto", "Proteção e venda de put", "Quanto custa proteger a carteira e o preço efetivo de quem vende puts.", a10),
    ("travas", "Travas de alta e de baixa e borboleta: risco e ganho limitados", "Travas", "Apostar na direção sabendo o pior cenário, com travas montadas com preços reais.", a11),
    ("straddle-e-strangle", "Straddle e strangle: apostas na volatilidade", "Straddle e strangle", "Ganhar com movimentos grandes e o risco de vender volatilidade.", a12),
    ("riscos", "Riscos das opções: alavancagem, venda descoberta, margem e liquidez", "Riscos", "O que mais causa prejuízo e as boas práticas para começar.", a13),
    ("imposto-de-renda", "Imposto de renda em opções: prêmio, pó e exercício", "Imposto de renda", "15% ou 20%, sem isenção, DARF e como tratar prêmio, pó e exercício.", a14),
]
