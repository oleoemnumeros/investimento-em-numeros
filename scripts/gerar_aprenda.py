"""Área educativa (/aprenda/): guias por tipo de produto, com os números de hoje do próprio site dentro do texto
(taxas do Tesouro, CDI e IPCA, as maiores ações, os FIIs, ETFs, BDRs e debêntures mais negociados, contas de IR).

Menu no topo com um item por produto que o site cobre. Regras de IR conferidas em dezembro de 2026
(LC 224/2025: JCP a 17,5%; Lei 15.270/2025: 10% na fonte sobre dividendos acima de R$ 50 mil/mês da mesma empresa).
"""
from __future__ import annotations

import datetime as dt
import statistics

import aprenda_opcoes as aop
import gerar_site as gs
import gerar_tesouro as gt
from gerar_site import brl as _brl, brl_abrev as _abrev, data_br, esc, nf as _nf, pct


def nf(v, casas=1):
    return "–" if v is None else _nf(v, casas)


def brl(v, casas=2):
    return "–" if v is None else _brl(v, casas)


def ab(v):
    return "–" if v is None else _abrev(v)

TEMAS = [("comecar", "Primeiros passos", "Reserva de emergência, renda fixa e variável, juros compostos: o básico antes do primeiro investimento.", None),
         ("acoes", "Ações", "O que é uma ação, como analisar uma empresa pelos números, dividendos e JCP e como ler o balanço.", "/"),
         ("fiis", "FIIs e fundos", "Fundos imobiliários, Fiagros e FI-Infra: como funcionam, como analisar e o que é isento.", "/fiis/"),
         ("bdrs", "BDRs", "Como investir em empresas de fora pela bolsa brasileira, o efeito do dólar e o imposto.", "/bdrs/"),
         ("etfs", "ETFs", "Fundos de índice: o que são, os tipos e como escolher entre eles.", "/etfs/"),
         ("tesouro", "Tesouro Direto", "Como funciona, qual título escolher e por que o preço oscila antes do vencimento.", "/tesouro/"),
         ("debentures", "Debêntures", "Dívida de empresas: incentivadas isentas de IR, como comparar com o Tesouro e como analisar.", "/debentures/"),
         ("opcoes", "Opções", "Curso completo, do zero às estratégias: o que é opção, grade, gregas, volatilidade, venda coberta, travas, riscos e IR.", "/opcoes/"),
         ("imposto", "Imposto de renda", "Quanto se paga em cada investimento, isenções e as regras novas de dividendos e JCP.", None)]
NOME_TEMA = {k: n for k, n, *_ in TEMAS}


# ---------------------------------------------------------------- números do site
def _ind(B):
    return gt.ind(B, "selic"), gt.ind(B, "cdi"), gt.ind(B, "ipca12")


def _tit(B, tipo, anos=None):
    ts = [t for t in gt.titulos(B) if t["tipo"] == tipo]
    if not ts:
        return None
    if anos is None:
        return ts[0]
    hoje = dt.date.fromisoformat(gt.carregar(B).get("data_base") or B.ult_pregao)
    return min(ts, key=lambda t: abs((dt.date.fromisoformat(t["venc"]) - hoje).days / 365.25 - anos))


def _maiores(B, acoes, n=10):
    por = {}
    for tk in acoes:
        if B.ibov and tk not in B.ibov:
            continue
        c = B.tk_emp[tk]
        vol = sum(l[5] for l in B.serie(tk)[-60:])
        if c not in por or vol > por[c][1]:
            por[c] = (tk, vol)
    top = sorted(por.items(), key=lambda kv: -((gs.indicadores_cache(B, kv[0]) or {}).get("vm") or 0))
    return [tk for _, (tk, _) in top[:n]]


def _tab(cab, linhas, nota=""):
    return (f'<div class="tw"><table class="tb"><thead><tr>{cab}</tr></thead><tbody>{"".join(linhas)}</tbody></table></div>'
            + (f'<p class="sm">{nota}</p>' if nota else ""))


def _tab_acoes(B, tks, nota=""):
    return _tab(gs.CAB_TABELA.replace("<th>Ação</th>", '<th class="nm">Ação</th>'), [gs.linha_tabela(B, t) for t in tks], nota)


def _tab_td(B, tipos=None):
    tds = gt.titulos(B)
    ref = []
    for tipo, anos in (("Tesouro Selic", 2), ("Tesouro Prefixado", 3), ("Tesouro Prefixado", 6), ("Tesouro IPCA+", 5), ("Tesouro IPCA+", 10), ("Tesouro IPCA+", 20)):
        if tipos and tipo not in tipos:
            continue
        t = _tit(B, tipo, anos)
        if t and t not in ref:
            ref.append(t)
    lin = [f'<tr><td class="nm"><a href="{gt.url(t)}"><strong>{esc(gt.nome_tit(t))}</strong></a></td><td><strong>{gt.fmt_taxa(t, t["h"][-1][1])}</strong></td>'
           f'<td>{brl(gt.minimo(t["h"][-1][3]))}</td><td>{data_br(t["venc"])}</td></tr>' for t in ref]
    return _tab('<th class="nm">Título</th><th>Taxa de compra</th><th>Mínimo</th><th>Vencimento</th>', lin,
                f'Taxas de {data_br(gt.carregar(B).get("data_base") or "")}, ao ano. <a href="/tesouro/">Todos os títulos</a>')


def _ret(B, tk="BOVA11"):
    try:
        import gerar_etf as ge
        return ge.resumo(B, tk)
    except Exception:  # noqa: BLE001
        return {}


def _caixa(titulo, html, nota=""):
    return f'<section class="cd aprenda-dados"><p class="eyebrow">Em números hoje</p><h2>{titulo}</h2>{html}{f"<p class=sm>{nota}</p>" if nota else ""}</section>'


def _txt(*blocos):
    return '<section class="cd texto">' + "".join(blocos) + '</section>'


def _ir_tab():
    return ('<div class="tw"><table class="tb"><thead><tr><th class="nm">Prazo da aplicação</th><th>IR sobre o ganho</th></tr></thead><tbody>'
            '<tr><td class="nm">Até 180 dias</td><td>22,5%</td></tr><tr><td class="nm">181 a 360 dias</td><td>20%</td></tr>'
            '<tr><td class="nm">361 a 720 dias</td><td>17,5%</td></tr><tr><td class="nm">Acima de 720 dias</td><td>15%</td></tr></tbody></table></div>')


# ---------------------------------------------------------------- guias: primeiros passos
def g_comecar(B, ctx):
    selic, cdi, ipca = _ind(B)
    ts = _tit(B, "Tesouro Selic")
    liq = 10000 * (cdi or 0) / 100 * (1 - 0.175) if cdi else None
    return [
        _txt('<h2>1. Organize as contas antes</h2><p>Investir com dívida cara aberta não fecha a conta. Cartão de crédito rotativo e cheque especial cobram juros '
             'muito acima do que qualquer investimento paga. Quitar essas dívidas é, na prática, o investimento de maior retorno garantido.</p>'
             '<h2>2. Monte a reserva de emergência</h2><p>É o dinheiro para imprevistos: perda de emprego, conserto do carro, uma despesa médica. '
             'A referência comum é de 3 a 6 meses do seu custo de vida (mais, se a renda é variável). A reserva precisa de três coisas: '
             '<strong>segurança</strong>, <strong>liquidez diária</strong> (sacar quando quiser, sem perder dinheiro) e rendimento perto da Selic.</p>'
             '<p>Os candidatos naturais são o <a href="/tesouro/">Tesouro Selic</a> e CDBs de liquidez diária que paguem pelo menos 100% do CDI, de bancos grandes '
             'ou cobertos pelo FGC. Ações, FIIs e títulos longos não servem para reserva: o preço oscila e você pode precisar vender na hora errada.</p>'),
        _caixa("Quanto rende a reserva", f'<div class="inds"><div class="ind"><p>Selic (meta)</p><strong>{pct(selic, 2)}</strong></div>'
               f'<div class="ind"><p>CDI</p><strong>{pct(cdi, 2)}</strong></div><div class="ind"><p>IPCA em 12 meses</p><strong>{pct(ipca, 2)}</strong></div>'
               + (f'<div class="ind"><p>{esc(gt.nome_tit(ts))}</p><strong>{gt.fmt_taxa(ts, ts["h"][-1][1])}</strong></div>' if ts else "")
               + (f'<div class="ind"><p>R$ 10 mil por 1 ano a 100% do CDI</p><strong>+{brl(liq)}</strong><span class="sm"> líquido (IR de 17,5%)</span></div>' if liq else "")
               + '</div>', "Conta simples: CDI de hoje constante por 12 meses."),
        _txt('<h2>3. Defina para que é cada dinheiro</h2><p>O prazo do objetivo decide o investimento, mais do que o "melhor investimento do momento":</p><ul>'
             '<li><strong>Até 2 anos</strong> (viagem, troca de carro): renda fixa pós-fixada ou prefixada com vencimento antes da data, sem risco de vender no prejuízo.</li>'
             '<li><strong>De 2 a 10 anos</strong> (entrada do imóvel, estudo dos filhos): títulos prefixados ou atrelados à inflação com vencimento perto da data, '
             'e uma parte em renda variável se o prazo for mais longo.</li>'
             '<li><strong>Mais de 10 anos</strong> (aposentadoria, independência financeira): é onde ações, FIIs e títulos IPCA+ longos fazem mais sentido, '
             'porque há tempo para atravessar as quedas.</li></ul>'
             '<h2>4. Diversifique e mantenha a constância</h2><p>Nenhum investimento é o melhor em todos os anos. Uma carteira com renda fixa e variável, '
             'e dentro da variável empresas de setores diferentes, sofre menos com o tropeço de um só ativo. E o que mais pesa no resultado de longo prazo '
             'é aportar todo mês e deixar os <a href="/aprenda/comecar/juros-compostos/">juros compostos</a> trabalharem.</p>'
             '<h2>5. Olhe os custos</h2><p>Hoje a maioria das corretoras não cobra corretagem em ações e no Tesouro Direto, mas existe a custódia da B3 no '
             'Tesouro (0,20% ao ano, com isenção no Tesouro Selic até R$ 10 mil) e a taxa de administração de fundos e ETFs. Custos pequenos, repetidos '
             'por décadas, viram muito dinheiro.</p>'),
    ]


def g_rf_rv(B, ctx):
    selic, cdi, ipca = _ind(B)
    b = _ret(B)
    t_ip = _tit(B, "Tesouro IPCA+", 10)
    tiles = [("CDI hoje", pct(cdi, 2) + " ao ano")]
    if t_ip:
        tiles.append((gt.nome_tit(t_ip), gt.fmt_taxa(t_ip, t_ip["h"][-1][1])))
    for k, r in (("v12", "Ibovespa em 12 meses"), ("v36", "Ibovespa em 3 anos"), ("v60", "Ibovespa em 5 anos")):
        if b.get(k) is not None:
            tiles.append((r, pct(b[k], 1, True)))
    return [
        _txt('<h2>Renda fixa: as regras são combinadas antes</h2><p>Na renda fixa você empresta dinheiro (ao governo, a um banco, a uma empresa) e a forma de '
             'remuneração é definida na compra: um percentual do CDI, uma taxa prefixada ou a inflação mais uma taxa. Exemplos: '
             '<a href="/tesouro/">Tesouro Direto</a>, CDB, LCI, LCA e <a href="/debentures/">debêntures</a>.</p>'
             '<p>"Fixa" não quer dizer que o valor não oscila: um título prefixado ou IPCA+ vendido antes do vencimento pode valer menos do que você pagou '
             '(veja <a href="/aprenda/tesouro/marcacao-a-mercado/">marcação a mercado</a>). Levando até o vencimento, você recebe o combinado, se o emissor pagar.</p>'
             '<h2>Renda variável: você vira sócio ou dono de um pedaço</h2><p>Em <a href="/aprenda/acoes/o-que-e-acao/">ações</a>, '
             '<a href="/aprenda/fiis/o-que-e-fii/">fundos imobiliários</a>, <a href="/aprenda/etfs/o-que-e-etf/">ETFs</a> e BDRs, não há rendimento combinado. '
             'O retorno vem dos lucros (dividendos, aluguéis) e da valorização, que dependem do desempenho do negócio e do humor do mercado. '
             'No longo prazo, a renda variável tende a render mais, mas com anos ruins no caminho.</p>'),
        _caixa("Renda fixa e bolsa hoje", '<div class="inds">' + "".join(f'<div class="ind"><p>{esc(a)}</p><strong>{c}</strong></div>' for a, c in tiles) + '</div>',
               "Variação do Ibovespa medida pelo BOVA11, o ETF que o replica (preço, com os proventos reinvestidos pelo próprio fundo)."),
        _txt('<h2>Qual escolher?</h2><p>Não é uma escolha de um ou outro. A pergunta certa é <strong>quanto em cada um</strong>, e a resposta depende de prazo e de '
             'estômago. Dinheiro que você vai usar em até dois anos fica na renda fixa. Dinheiro de longo prazo pode ter uma parte relevante em renda variável, '
             'desde que você aguente ver o valor cair 20% ou 30% num ano ruim sem vender no desespero.</p>'
             '<p>Uma regra prática: compare o retorno esperado da bolsa com o que a renda fixa paga sem risco. Quando o Tesouro IPCA+ paga uma taxa real alta, '
             'como hoje, a renda variável precisa entregar bastante para compensar o risco a mais.</p>'),
    ]


def g_juros(B, ctx):
    selic, cdi, ipca = _ind(B)
    taxa = cdi or 10.0
    linhas = []
    for anos in (1, 5, 10, 20, 30):
        bruto = 10000 * (1 + taxa / 100) ** anos
        m = (1 + taxa / 100) ** (1 / 12) - 1
        ap = 500 * (((1 + m) ** (anos * 12) - 1) / m)
        real = bruto / (1 + (ipca or 0) / 100) ** anos
        linhas.append(f'<tr><td class="nm">{anos} {"ano" if anos == 1 else "anos"}</td><td>{brl(bruto, 0)}</td><td>{brl(real, 0)}</td><td>{brl(ap, 0)}</td></tr>')
    return [
        _txt('<h2>Juros sobre juros</h2><p>Juros compostos são os juros que rendem sobre os juros já recebidos. No primeiro ano, R$ 1.000 a 10% viram R$ 1.100. '
             'No segundo, os 10% incidem sobre R$ 1.100 e viram R$ 1.210, e assim por diante. O ganho de cada ano é maior que o do anterior, e a curva '
             'acelera com o tempo.</p><p>A fórmula é <strong>valor final = valor inicial × (1 + taxa)<sup>anos</sup></strong>. A regra dos 72 dá uma noção rápida: '
             '72 dividido pela taxa anual é mais ou menos o número de anos para dobrar o dinheiro. A 12% ao ano, dobra em cerca de 6 anos.</p>'),
        _caixa(f"R$ 10 mil e R$ 500 por mês a {nf(taxa, 2)}% ao ano (o CDI de hoje)",
               _tab('<th class="nm">Prazo</th><th>R$ 10 mil viram</th><th>Em dinheiro de hoje</th><th>R$ 500/mês viram</th>', linhas),
               f'Antes do IR. "Em dinheiro de hoje" desconta a inflação de {pct(ipca, 2)} ao ano (IPCA dos últimos 12 meses), mostrando o poder de compra. '
               'Taxa e inflação constantes: na vida real elas mudam.'),
        _txt('<h2>O que isso ensina</h2><ul><li><strong>Tempo pesa mais que valor.</strong> Começar cedo, mesmo com pouco, costuma superar começar tarde com muito.</li>'
             '<li><strong>Inflação come uma parte.</strong> O que importa é o ganho acima da inflação (o juro real). Por isso títulos IPCA+ e ações, que acompanham '
             'preços, são a base do longo prazo.</li><li><strong>Custos e impostos também compõem.</strong> Uma taxa de administração de 1% ao ano a mais parece '
             'pouco, mas em 30 anos tira uma fatia grande do resultado. O mesmo vale para o IR: investimentos isentos ou com imposto só no fim rendem mais.</li>'
             '<li><strong>Reinvestir os rendimentos</strong> (dividendos, aluguéis de FIIs, cupons) é o que faz a bola de neve crescer.</li></ul>'
             '<p>Para comparar o Tesouro, CDB, LCI e poupança no seu prazo, já com IR, use o <a href="/tesouro/simulador/">simulador de renda fixa</a>.</p>'),
    ]


# ---------------------------------------------------------------- ações
def g_acao(B, ctx):
    top = _maiores(B, ctx["acoes"], 10)
    return [
        _txt('<h2>Uma ação é um pedaço da empresa</h2><p>Quem compra uma ação vira sócio da companhia, na proporção das ações que tem. Ganha de duas formas: '
             'com a <strong>valorização</strong> (se a empresa cresce e lucra mais, a ação tende a subir) e com os <strong>proventos</strong>, a parte do lucro '
             'distribuída como <a href="/aprenda/acoes/dividendos-e-jcp/">dividendos e JCP</a>. Também divide o risco: se a empresa vai mal, a ação cai.</p>'
             '<h2>Os códigos: 3, 4 e 11</h2><ul><li><strong>Final 3 (ON, ordinária):</strong> dá direito a voto nas assembleias. Ex.: PETR3, VALE3.</li>'
             '<li><strong>Final 4, 5, 6 (PN, preferencial):</strong> sem voto, mas com preferência no recebimento de proventos. Ex.: PETR4, ITUB4.</li>'
             '<li><strong>Final 11 (unit):</strong> um pacote de ações ON e PN negociado junto. Ex.: TAEE11. ETFs e FIIs também terminam em 11.</li></ul>'
             '<h2>Como comprar</h2><p>Pela corretora, no home broker ou no aplicativo. O lote padrão é de 100 ações, mas dá para comprar a partir de 1 no '
             'mercado fracionário, com um F no fim do código (PETR4F). A compra é liquidada em dois dias úteis (D+2) e as ações ficam guardadas na B3, '
             'no seu CPF, não na corretora.</p>'),
        _caixa("As 10 maiores empresas do Ibovespa", _tab_acoes(B, top),
               f'Por valor de mercado, fechamento de {data_br(B.ult_pregao)}. <a href="/acoes/">Todas as ações</a> · <a href="/filtro/">Filtro de ações</a>'),
        _txt('<h2>Riscos que vale conhecer</h2><ul><li><strong>Volatilidade:</strong> o preço muda todo dia e pode cair muito em crises, mesmo em empresas boas.</li>'
             '<li><strong>Risco da empresa:</strong> endividamento, perda de mercado, má gestão. Diversificar em várias empresas e setores reduz esse risco.</li>'
             '<li><strong>Liquidez:</strong> ações pequenas negociam pouco; pode ser difícil vender sem baixar o preço.</li></ul>'
             '<p>Para começar a olhar uma empresa pelos números, veja <a href="/aprenda/acoes/como-analisar-uma-acao/">como analisar uma ação</a>.</p>'),
    ]


def _empresa_ex(B, acoes):
    for tk in _maiores(B, acoes, 15):
        i = gs.indicadores_cache(B, B.tk_emp[tk])
        if i and not i.get("fin") and i.get("dl_ebitda") is not None and i.get("pl_x"):
            return tk, i
    return None, None


def g_analisar(B, ctx):
    top = _maiores(B, ctx["acoes"], 10)
    tk, i = _empresa_ex(B, ctx["acoes"])
    ex = ""
    if tk:
        nome = esc(B.emp[B.tk_emp[tk]]["nome"])
        ex = _caixa(f"Exemplo com a {nome} ({tk})",
                    '<div class="inds">' + "".join(f'<div class="ind"><p>{a}</p><strong>{b}</strong></div>' for a, b in (
                        ("Valor de mercado", ab(i["vm"])), ("Lucro em 12 meses", ab(i["lucro"])), ("P/L", gs.mult(i["pl_x"])),
                        ("Patrimônio líquido", ab(i["pl"])), ("P/VP", gs.mult(i["pvp"])), ("ROE", pct(i["roe"], 1)),
                        ("Dívida líquida / EBITDA", f'{nf(i["dl_ebitda"], 1)}x'), ("Margem líquida", pct(i["ml"], 1)))) + '</div>',
                    f'P/L = {ab(i["vm"])} ÷ {ab(i["lucro"])}: o mercado paga {nf(i["pl_x"], 1)} anos do lucro atual pela empresa. '
                    f'<a href="/acoes/{tk.lower()}/">Ver a página da {tk}</a>')
    return [
        _txt('<h2>Preço não diz se está caro</h2><p>Uma ação de R$ 10 não é mais barata que uma de R$ 100. O que importa é quanto você paga pelo que a empresa '
             'entrega. Os múltiplos fazem essa comparação.</p>'
             '<h2>Os indicadores principais</h2><ul>'
             '<li><strong>P/L (preço sobre lucro):</strong> valor de mercado ÷ lucro dos últimos 12 meses. Quantos anos do lucro atual o mercado paga. '
             'P/L baixo pode ser oportunidade ou sinal de que o lucro vai cair; alto pode ser crescimento esperado ou exagero.</li>'
             '<li><strong>P/VP (preço sobre valor patrimonial):</strong> valor de mercado ÷ patrimônio líquido. Abaixo de 1, a bolsa paga menos do que o '
             'patrimônio contábil. Útil sobretudo em bancos e empresas de ativos.</li>'
             '<li><strong>ROE (retorno sobre o patrimônio):</strong> lucro ÷ patrimônio. Quanto a empresa gera para cada real dos sócios. Acima de 15% ao ano é '
             'considerado bom na maioria dos setores.</li>'
             '<li><strong>Margens:</strong> quanto da receita vira EBITDA (geração de caixa operacional) e lucro.</li>'
             '<li><strong>Dívida líquida / EBITDA:</strong> em quantos anos de geração de caixa a empresa pagaria a dívida. Até 2x é confortável para a maioria; '
             'acima de 3,5x pede atenção (setores como energia e saneamento convivem com mais).</li>'
             '<li><strong>EV/EBITDA:</strong> valor da empresa (mercado + dívida líquida) ÷ EBITDA. Compara empresas com níveis de dívida diferentes.</li>'
             '<li><strong>DY (dividend yield):</strong> proventos dos últimos 12 meses ÷ preço. Veja o <a href="/aprenda/acoes/dividendos-e-jcp/">guia de dividendos</a>.</li></ul>'),
        ex,
        _caixa("P/L, P/VP e DY das maiores empresas", _tab_acoes(B, top), 'Compare empresas do mesmo setor: bancos, mineradoras e varejistas têm múltiplos típicos bem diferentes.'),
        _txt('<h2>Cuidados</h2><ul><li><strong>Compare dentro do setor</strong> e com a própria história da empresa. Cada página de ação do site tem o histórico '
             'do P/L e do P/VP e um termômetro de onde o múltiplo de hoje está.</li><li><strong>Lucro não recorrente</strong> (venda de um ativo, crédito fiscal) '
             'distorce o P/L. Olhe a evolução do lucro em vários anos.</li><li><strong>Múltiplo baixo não é sinônimo de barganha.</strong> Muitas vezes o '
             'mercado está prevendo lucro menor à frente.</li></ul><p>Para filtrar ações por esses números, use o <a href="/filtro/">filtro de ações</a>. '
             'Para entender de onde eles vêm, veja <a href="/aprenda/acoes/como-ler-o-balanco/">como ler o balanço</a>.</p>'),
    ]


def g_dividendos(B, ctx):
    cand = _maiores(B, ctx["acoes"], 60)
    top = sorted([t for t in cand if B.dy12(t)[1]], key=lambda t: -B.dy12(t)[1])[:10]
    return [
        _txt('<h2>Dividendos e JCP</h2><p>São as duas formas de a empresa dividir o lucro com os acionistas. Por lei, a companhia distribui pelo menos 25% do '
             'lucro ajustado (o dividendo mínimo obrigatório, que o estatuto pode aumentar).</p><ul>'
             '<li><strong>Dividendos:</strong> a parte do lucro paga aos sócios. Para pessoa física, isentos de IR até R$ 50 mil por mês da mesma empresa '
             '(veja as regras novas abaixo).</li><li><strong>JCP (juros sobre capital próprio):</strong> outra forma de distribuir, que a empresa pode '
             'descontar do próprio imposto. Para o investidor, tem <strong>17,5% de IR retido na fonte</strong> desde janeiro de 2026 (era 15%).</li></ul>'
             '<h2>As datas que importam</h2><ul><li><strong>Data-com:</strong> último dia para ter a ação e receber. Quem compra até o fim do pregão desse dia '
             'tem direito.</li><li><strong>Data ex:</strong> o dia seguinte. A ação passa a ser negociada sem o direito, e o preço costuma cair perto do valor '
             'do provento.</li><li><strong>Data de pagamento:</strong> quando o dinheiro cai na conta. Pode ser semanas ou meses depois da data-com.</li></ul>'
             '<h2>Dividend yield e payout</h2><p><strong>DY</strong> = proventos pagos em 12 meses ÷ preço da ação. <strong>Payout</strong> = quanto do lucro a '
             'empresa distribuiu. DY alto atrai, mas olhe se é sustentável: um lucro extraordinário ou um preço que despencou inflam o DY de um ano só.</p>'),
        _caixa("Maior DY entre as 60 maiores empresas", _tab_acoes(B, top),
               f'Proventos com data-com nos últimos 12 meses ÷ preço de {data_br(B.ult_pregao)}. DY passado não garante o futuro. '
               '<a href="/proventos/">Agenda de proventos</a> · <a href="/rankings/">Rankings</a>'),
        _txt('<h2>O imposto em 2026</h2><ul><li><strong>JCP:</strong> 17,5% retidos na fonte, sempre (Lei Complementar 224/2025).</li>'
             '<li><strong>Dividendos:</strong> continuam isentos para a maioria. Se uma mesma empresa pagar <strong>mais de R$ 50 mil no mês</strong> à mesma '
             'pessoa física, há retenção de 10% sobre o valor total do mês, não só sobre o que passou (Lei 15.270/2025).</li>'
             '<li><strong>Imposto mínimo anual:</strong> quem tem renda total acima de R$ 600 mil no ano passa por um cálculo de imposto mínimo na declaração, '
             'que chega a 10% para rendas acima de R$ 1,2 milhão, com os dividendos entrando na conta.</li></ul>'
             '<p>Mais detalhes em <a href="/aprenda/imposto/dividendos-jcp-2026/">IR sobre dividendos e JCP</a>. A <a href="/carteira/">carteira</a> do site '
             'estima o valor líquido dos seus proventos.</p>'),
    ]


def g_balanco(B, ctx):
    tk, i = _empresa_ex(B, ctx["acoes"])
    ex = ""
    if tk:
        nome = esc(B.emp[B.tk_emp[tk]]["nome"])
        ex = _caixa(f"Os números da {nome} em 12 meses",
                    '<div class="inds">' + "".join(f'<div class="ind"><p>{a}</p><strong>{b}</strong></div>' for a, b in (
                        ("Receita líquida", ab(i["receita"])), ("EBITDA", ab(i.get("ebitda"))), ("Margem EBITDA", pct(i.get("mebitda"), 1)),
                        ("Lucro líquido", ab(i["lucro"])), ("Margem líquida", pct(i["ml"], 1)), ("Dívida líquida", ab(i.get("dl"))),
                        ("Patrimônio líquido", ab(i["pl"])), ("ROE", pct(i["roe"], 1)))) + '</div>',
                    f'Balanço consolidado até {data_br(i["fim"])} (ITR/DFP da CVM). <a href="/acoes/{tk.lower()}/">Gráficos anuais e trimestrais da {tk}</a>')
    return [
        _txt('<p>Toda companhia aberta entrega à CVM, a cada trimestre (ITR) e no fim do ano (DFP), três demonstrações principais. O site lê esses arquivos e '
             'monta os gráficos de cada empresa; aqui está o que olhar em cada uma.</p>'
             '<h2>1. DRE: de onde vem o lucro</h2><p>A demonstração do resultado vai de cima para baixo: <strong>receita líquida</strong> (vendas sem impostos), '
             'menos custos, dá o <strong>lucro bruto</strong>; menos despesas operacionais, o <strong>lucro operacional (EBIT)</strong>; somando de volta '
             'depreciação e amortização, o <strong>EBITDA</strong>, uma medida de geração de caixa da operação; depois do resultado financeiro (juros) e do IR, '
             'o <strong>lucro líquido</strong>.</p>'
             '<h2>2. Balanço patrimonial: o que a empresa tem e deve</h2><p><strong>Ativo</strong> é o que a empresa tem (caixa, estoques, fábricas). '
             '<strong>Passivo</strong> é o que deve (fornecedores, empréstimos). A diferença é o <strong>patrimônio líquido</strong>, o que é dos sócios. '
             'A <strong>dívida líquida</strong> é empréstimos e financiamentos menos caixa e aplicações.</p>'
             '<h2>3. Fluxo de caixa: o dinheiro de verdade</h2><p>Lucro é contábil; caixa é o que entrou e saiu. O fluxo separa o caixa da operação, '
             'o dos investimentos (capex) e o dos financiamentos (dívidas, dividendos). Empresa que lucra mas não gera caixa por anos seguidos merece desconfiança.</p>'),
        ex,
        _txt('<h2>Dicas de leitura</h2><ul><li><strong>Use 12 meses:</strong> somar os últimos quatro trimestres tira o efeito de sazonalidade (varejo vende '
             'mais no Natal, açúcar tem safra).</li><li><strong>Compare com o mesmo trimestre do ano anterior</strong>, não com o trimestre imediatamente antes.</li>'
             '<li><strong>Olhe vários anos.</strong> As páginas das ações têm o histórico anual e trimestral de receita, EBITDA, lucro e margens, com o '
             'botão Anual/Trimestral.</li><li><strong>Bancos são diferentes:</strong> não têm EBITDA nem dívida líquida no sentido usual; olhe lucro, ROE e P/VP.</li></ul>'
             '<p>Com esses números em mãos, os múltiplos de <a href="/aprenda/acoes/como-analisar-uma-acao/">como analisar uma ação</a> fazem mais sentido.</p>'),
    ]


# ---------------------------------------------------------------- FIIs
def _fiis_por_classe(B, fiis, classe):
    import gerar_fii as gf
    return [t for t in fiis if gf.classe_de(B, B.fii_tk[t]) == classe]


def _tab_fiis(B, tks, nota=""):
    import gerar_fii as gf
    return _tab(gf.CAB, [gf.linha(B, t) for t in tks], nota)


def _mais_liq(B, tks, n=10):
    return sorted(tks, key=lambda t: -sum(l[5] for l in B.serie(t)[-21:]))[:n]


def g_fii(B, ctx):
    so = _fiis_por_classe(B, ctx["fiis"], "fii")
    return [
        _txt('<h2>Um condomínio de investidores em imóveis</h2><p>O fundo imobiliário junta o dinheiro de milhares de cotistas e investe em imóveis ou em '
             'títulos ligados a imóveis. As cotas são negociadas na bolsa como ações (código terminado em 11), e o fundo distribui o resultado todo mês: '
             'por lei, pelo menos 95% do lucro em caixa de cada semestre.</p>'
             '<h2>Os tipos</h2><ul><li><strong>Tijolo:</strong> donos de imóveis que geram aluguel: lajes corporativas, galpões logísticos, shoppings, '
             'agências bancárias, hospitais.</li><li><strong>Papel:</strong> investem em CRIs, títulos de dívida imobiliária que rendem CDI ou IPCA mais uma taxa. '
             'O rendimento acompanha os juros e a inflação.</li><li><strong>Fundos de fundos (FoF):</strong> compram cotas de outros FIIs.</li>'
             '<li><strong>Híbridos e de desenvolvimento:</strong> misturam estratégias ou constroem para vender ou alugar.</li></ul>'
             '<h2>Imposto</h2><p>Os <strong>rendimentos mensais são isentos de IR</strong> para pessoa física, desde que o fundo tenha pelo menos 100 cotistas, '
             'cotas negociadas em bolsa e você tenha menos de 10% das cotas. O <strong>lucro na venda das cotas paga 20%</strong>, sem isenção, por DARF.</p>'),
        _caixa("Os 10 FIIs mais negociados", _tab_fiis(B, _mais_liq(B, so)),
               f'Pelo volume do último mês, fechamento de {data_br(B.ult_pregao)}. <a href="/fiis/">Todos os FIIs</a> · <a href="/fiis/agenda/">Agenda de rendimentos</a>'),
        _txt('<h2>Riscos</h2><ul><li><strong>Vacância:</strong> imóvel vazio não paga aluguel, e o rendimento cai.</li><li><strong>Crédito:</strong> nos fundos '
             'de papel, o devedor do CRI pode não pagar.</li><li><strong>Juros:</strong> quando a Selic sobe, o preço das cotas tende a cair (a renda fixa fica '
             'mais atraente). Os de papel compensam em parte, porque o rendimento sobe junto.</li><li><strong>Preço:</strong> a cota oscila na bolsa como ação.</li></ul>'
             '<p>Para escolher, veja <a href="/aprenda/fiis/como-analisar-um-fii/">como analisar um FII</a>.</p>'),
    ]


def g_analisar_fii(B, ctx):
    import gerar_fii as gf
    so = _fiis_por_classe(B, ctx["fiis"], "fii")
    rs = [gf.resumo(B, t) for t in so]
    dys = [r["dy"] for r in rs if r.get("dy")]
    pvps = [r["pvp"] for r in rs if r.get("pvp")]
    tiles = [("FIIs com página no site", str(len(so)))]
    if dys:
        tiles.append(("DY mediano em 12 meses", pct(statistics.median(dys), 1)))
    if pvps:
        tiles.append(("P/VP mediano", nf(statistics.median(pvps), 2)))
        tiles.append(("Negociados abaixo do patrimônio (P/VP < 1)", f'{sum(1 for v in pvps if v < 1)} de {len(pvps)}'))
    return [
        _txt('<h2>DY: quanto rende, mas com contexto</h2><p>O dividend yield do FII é a soma dos rendimentos dos últimos 12 meses dividida pelo preço da cota. '
             'Compare com o que a renda fixa paga: um FII de papel com DY parecido com o CDI está só repassando os juros. DY muito acima dos pares costuma '
             'indicar risco (um inquilino em dificuldade, CRIs de qualidade baixa) ou um rendimento não recorrente.</p>'
             '<h2>P/VP: preço contra patrimônio</h2><p>O valor patrimonial (VP) é o valor dos imóveis e títulos do fundo, dividido pelo número de cotas, '
             'informado à CVM todo mês. P/VP abaixo de 1 quer dizer que a bolsa paga menos que o valor contábil. Pode ser oportunidade, ou o mercado '
             'desconfiar da avaliação dos imóveis.</p>'
             '<h2>Nos fundos de tijolo</h2><ul><li><strong>Vacância</strong> física e financeira, e a tendência.</li><li><strong>Inquilinos:</strong> '
             'concentração em poucos é risco; contratos atípicos (longos, com multa alta) dão previsibilidade.</li><li><strong>Localização e qualidade</strong> '
             'dos imóveis.</li></ul><h2>Nos fundos de papel</h2><ul><li><strong>Indexador</strong> dos CRIs (CDI ou IPCA) e a taxa média.</li>'
             '<li><strong>Qualidade do crédito</strong> e garantias; atrasos e renegociações aparecem nos relatórios gerenciais.</li></ul>'
             '<h2>Em todos</h2><ul><li><strong>Liquidez:</strong> quanto o fundo negocia por dia.</li><li><strong>Taxa de administração</strong> e de performance.</li>'
             '<li><strong>Número de cotistas:</strong> abaixo de 100, os rendimentos perdem a isenção.</li></ul>'),
        _caixa("Os FIIs da bolsa hoje", '<div class="inds">' + "".join(f'<div class="ind"><p>{a}</p><strong>{b}</strong></div>' for a, b in tiles) + '</div>',
               'Cada página de FII do site tem o DY, o P/VP com o histórico, vacância, imóveis no mapa, inquilinos e os documentos. '
               '<a href="/fiis/filtro/">Filtro de FIIs</a> · <a href="/fiis/rankings/">Rankings</a>'),
    ]


def g_fiagro_infra(B, ctx):
    fa = _mais_liq(B, _fiis_por_classe(B, ctx["fiis"], "fiagro"), 6)
    fi = _mais_liq(B, _fiis_por_classe(B, ctx["fiis"], "infra"), 6)
    out = [_txt('<h2>Fiagro: o fundo do agronegócio</h2><p>Funciona como um FII, mas investe na cadeia do agro: principalmente CRAs (dívida de empresas e '
                'produtores rurais, em geral corrigida por CDI ou IPCA) e, em alguns, terras agrícolas arrendadas. Paga rendimentos mensais.</p>'
                '<p><strong>Imposto:</strong> igual ao FII. Rendimentos isentos para pessoa física com as mesmas condições (100 cotistas, cotas em bolsa, '
                'menos de 10% das cotas); lucro na venda das cotas paga 20%.</p>'
                '<h2>FI-Infra: o fundo de debêntures incentivadas</h2><p>Investe em <a href="/aprenda/debentures/debenture-incentivada/">debêntures incentivadas</a> '
                'de projetos de infraestrutura (energia, saneamento, rodovias). Na prática, é uma carteira diversificada de dívida de empresas, negociada na bolsa, '
                'com rendimentos mensais que acompanham IPCA ou CDI mais uma taxa.</p>'
                '<p><strong>Imposto:</strong> é o mais vantajoso dos três. Para pessoa física, tanto os <strong>rendimentos quanto o ganho na venda das cotas '
                'são isentos</strong> (Lei 12.431).</p>'
                '<h2>Cuidados</h2><ul><li>O risco principal é de <strong>crédito</strong>: se os devedores atrasam, o rendimento cai e a cota desvaloriza.</li>'
                '<li>Muitos têm <strong>liquidez</strong> menor que os FIIs grandes.</li><li>Compare o rendimento com o Tesouro e com debêntures isentas: o fundo '
                'cobra taxa de administração em troca da diversificação.</li></ul>')]
    if fa:
        out.append(_caixa("Fiagros mais negociados", _tab_fiis(B, fa), '<a href="/fiagros/">Todos os Fiagros</a>'))
    if fi:
        out.append(_caixa("FI-Infra mais negociados", _tab_fiis(B, fi), '<a href="/fi-infra/">Todos os FI-Infra</a>'))
    return out


# ---------------------------------------------------------------- BDRs
def g_bdr(B, ctx):
    import gerar_bdr as gb
    top = _mais_liq(B, ctx["bdrs"], 10)
    dol = list(B.ptax.items())[-1] if getattr(B, "ptax", None) else None
    return [
        _txt('<h2>Um recibo de ação estrangeira</h2><p>BDR (Brazilian Depositary Receipt) é um certificado negociado na B3 que representa ações de uma empresa '
             'de fora: Apple, Nvidia, Mercado Livre. Uma instituição compra as ações lá fora, guarda (é o "lastro") e emite os recibos aqui, em reais. '
             'O código termina em 34, 35, 32 ou 33 (AAPL34, NVDC34). Desde 2020 qualquer investidor pode comprar BDRs.</p>'
             '<h2>O preço tem dois motores</h2><p>O BDR sobe e desce com <strong>a ação lá fora</strong> e com <strong>o dólar</strong>. Se a ação fica parada '
             'e o dólar sobe 10%, o BDR sobe perto de 10%. Por isso o BDR também funciona como proteção cambial: parte do patrimônio fica dolarizada.</p>'
             '<p>Cada BDR representa uma fração (ou um múltiplo) da ação original. Preço do BDR ≈ preço da ação × dólar ÷ quantos BDRs equivalem a uma ação. '
             'As páginas de BDR do site mostram os números da empresa em dólares, dos relatórios entregues à SEC.</p>'),
        _caixa("Os BDRs mais negociados", _tab(gb.CAB_BDR, [gb.linha_bdr(B, t) for t in top]),
               (f'Dólar PTAX de {data_br(dol[0])}: R$ {nf(dol[1], 4)}. ' if dol else "") + '<a href="/bdrs/">Todos os BDRs</a> · <a href="/bdrs/filtro/">Filtro de BDRs</a>'),
        _txt('<h2>Imposto</h2><ul><li><strong>Lucro na venda:</strong> 15% (20% em day trade), <strong>sem a isenção de R$ 20 mil por mês</strong> que vale para '
             'ações brasileiras. Recolhido por você, em DARF, até o último dia útil do mês seguinte.</li>'
             '<li><strong>Dividendos:</strong> chegam já com o imposto do país de origem descontado (nos Estados Unidos, em geral 30%). No Brasil, entram no '
             'carnê-leão, pela tabela progressiva, até o último dia útil do mês seguinte ao recebimento; o imposto pago lá fora pode ser compensado nos '
             'casos que a Receita permite.</li></ul>'
             '<h2>Cuidados</h2><ul><li><strong>Liquidez:</strong> muitos BDRs negociam pouco; prefira os que têm volume diário relevante.</li>'
             '<li><strong>Horário:</strong> o BDR negocia no horário da B3; notícias da empresa saem no horário de lá.</li>'
             '<li><strong>Concentração:</strong> uma carteira só de big techs americanas não é diversificação internacional. ETFs de índice (como os de '
             'S&amp;P 500) fazem isso com um papel só; veja <a href="/aprenda/etfs/o-que-e-etf/">ETFs</a>.</li></ul>'),
    ]


# ---------------------------------------------------------------- ETFs
def g_etf(B, ctx):
    import gerar_etf as ge
    top = _mais_liq(B, ctx["etfs"], 10)
    return [
        _txt('<h2>Um fundo que compra o índice inteiro</h2><p>O ETF (fundo de índice) é negociado na bolsa como uma ação e procura acompanhar um índice: '
             'Ibovespa (BOVA11), S&amp;P 500 (IVVB11), small caps, títulos públicos, ouro, bitcoin. Com uma cota você compra a cesta toda, com taxa em geral '
             'menor que a de um fundo tradicional e sem precisar escolher ação por ação.</p>'
             '<h2>Os tipos</h2><ul><li><strong>Ações do Brasil:</strong> Ibovespa, small caps, dividendos, setores.</li>'
             '<li><strong>Exterior:</strong> S&amp;P 500, Nasdaq, mercados globais; o preço sobe e desce também com o dólar, a não ser nos que têm hedge cambial.</li>'
             '<li><strong>Renda fixa:</strong> carteiras de títulos públicos (IMA-B, Tesouro Selic, prefixados) ou de debêntures.</li>'
             '<li><strong>Cripto, ouro e commodities.</strong></li></ul>'
             '<h2>Reinvestir ou distribuir</h2><p>A maioria dos ETFs brasileiros reinveste os dividendos que recebe: o retorno já aparece no preço. Alguns, os ETFs '
             'de distribuição, pagam proventos aos cotistas, com 15% de IR retido na fonte.</p>'),
        _caixa("Os ETFs mais negociados", _tab(ge.CAB, [ge.linha(B, t) for t in top]),
               f'Fechamento de {data_br(B.ult_pregao)}. <a href="/etfs/">Todos os ETFs</a> · <a href="/etfs/rankings/">Rankings</a>'),
        _txt('<h2>Imposto</h2><ul><li><strong>ETF de ações (e de cripto e exterior negociados aqui):</strong> 15% sobre o lucro na venda (20% em day trade), '
             '<strong>sem isenção de R$ 20 mil</strong>, por DARF.</li><li><strong>ETF de renda fixa:</strong> retido na fonte, com alíquota que depende do prazo '
             'médio dos títulos da carteira, não do tempo que você ficou: 25% até 180 dias, 20% de 181 a 720 dias, 15% acima de 720 dias.</li></ul>'
             '<p>Para escolher entre ETFs parecidos, veja <a href="/aprenda/etfs/como-escolher-um-etf/">como escolher um ETF</a>.</p>'),
    ]


def g_escolher_etf(B, ctx):
    import gerar_etf as ge
    secoes = []
    for cat in ("acoes", "exterior", "rf"):
        tks = _mais_liq(B, [t for t in ctx["etfs"] if B.etf[t]["cat"] == cat], 4)
        if tks:
            secoes.append(f'<h3>{esc(ge.GRUPOS[cat][0])}</h3>' + _tab(ge.CAB, [ge.linha(B, t) for t in tks]))
    return [
        _txt('<h2>1. Qual índice ele segue</h2><p>É a decisão mais importante. Dois ETFs de "ações americanas" podem seguir índices diferentes (S&amp;P 500, '
             'Nasdaq, um índice de dividendos) e ter resultados muito diferentes. A página de cada ETF do site mostra o índice e, para os de ações '
             'brasileiras, a composição do dia.</p>'
             '<h2>2. Taxa de administração</h2><p>É cobrada todo ano, embutida no preço. Entre ETFs do mesmo índice, a diferença de taxa vira diferença de '
             'retorno no longo prazo.</p>'
             '<h2>3. Liquidez</h2><p>Quanto o ETF negocia por dia. ETF com pouco volume pode ter diferença grande entre o preço de compra e o de venda. '
             'Prefira os mais negociados quando houver opções do mesmo índice.</p>'
             '<h2>4. Quanto ele se afasta do índice</h2><p>Compare a rentabilidade do ETF com a do índice em 1, 3 e 5 anos. A diferença (tracking error) '
             'mostra custos e eficiência da gestão.</p>'
             '<h2>5. Dólar e hedge</h2><p>ETFs de ações de fora sem hedge sobem com o dólar; os com hedge tiram esse efeito e ficam só com a variação do índice '
             '(e o custo da proteção). Escolha conforme você queira ou não exposição ao câmbio.</p>'
             '<h2>6. O imposto no caso da renda fixa</h2><p>Nos ETFs de renda fixa, a alíquota depende do prazo médio da carteira. Um ETF de títulos longos '
             'paga 15% mesmo que você venda em um mês, o que pode ser vantagem sobre o Tesouro para prazos curtos.</p>'),
        _caixa("Os mais negociados de cada grupo", "".join(secoes), '<a href="/etfs/filtro/">Filtro de ETFs</a>') if secoes else "",
    ]


# ---------------------------------------------------------------- Tesouro
def g_tesouro(B, ctx):
    return [
        _txt('<h2>Emprestar para o governo</h2><p>No Tesouro Direto, você compra títulos públicos federais, ou seja, empresta dinheiro ao governo, que paga '
             'juros. É considerado o investimento de menor risco de crédito do país. Compra-se pela corretora ou banco, todos os dias, pela internet, a partir de '
             '1% do preço do título: de poucos reais nos prefixados a cerca de R$ 200 no Tesouro Selic (veja o mínimo de cada um abaixo).</p>'
             '<h2>Os títulos</h2><ul><li><strong>Tesouro Selic:</strong> rende a Selic do período. Quase não oscila de preço; ideal para reserva de emergência.</li>'
             '<li><strong>Tesouro Prefixado:</strong> taxa fixa, conhecida na compra.</li>'
             '<li><strong>Tesouro IPCA+:</strong> inflação mais uma taxa fixa; protege o poder de compra no longo prazo.</li>'
             '<li><strong>Com juros semestrais:</strong> versões do Prefixado e do IPCA+ que pagam juros a cada seis meses.</li>'
             '<li><strong>Renda+ e Educa+:</strong> feitos para aposentadoria e educação, pagam parcelas mensais depois de uma data.</li></ul>'),
        _caixa("As taxas de hoje", _tab_td(B)),
        _txt('<h2>Custos e imposto</h2><ul><li><strong>Custódia da B3:</strong> 0,20% ao ano sobre o valor, isenta no Tesouro Selic até R$ 10 mil.</li>'
             '<li><strong>IR</strong> sobre o ganho, retido na venda ou no vencimento, pela tabela regressiva:</li></ul>' + _ir_tab() +
             '<p>IOF só em resgates com menos de 30 dias.</p>'
             '<h2>Vender antes do vencimento</h2><p>O Tesouro recompra os títulos todo dia útil, pelo preço do dia. No Tesouro Selic o preço quase não varia; '
             'nos prefixados e IPCA+, pode estar acima ou abaixo do que você pagou. Entenda por quê em '
             '<a href="/aprenda/tesouro/marcacao-a-mercado/">marcação a mercado</a>. Levando até o vencimento, você recebe a taxa contratada.</p>'
             '<p>Para escolher o título, veja <a href="/aprenda/tesouro/selic-prefixado-ou-ipca/">Selic, Prefixado ou IPCA+</a>. Para simular, o '
             '<a href="/tesouro/simulador/">simulador de renda fixa</a>.</p>'),
    ]


def g_qual_tesouro(B, ctx):
    selic, cdi, ipca = _ind(B)
    pre, ip = None, None
    pres = [t for t in gt.titulos(B) if t["tipo"] == "Tesouro Prefixado"]
    ips = [t for t in gt.titulos(B) if t["tipo"] == "Tesouro IPCA+"]
    if pres and ips:
        pre, ip = min(((a, b) for a in pres for b in ips), key=lambda ab: abs((dt.date.fromisoformat(ab[0]["venc"]) - dt.date.fromisoformat(ab[1]["venc"])).days))
    impl = ""
    if pre and ip and pre["h"][-1][1] and ip["h"][-1][1] is not None:
        inf = ((1 + pre["h"][-1][1] / 100) / (1 + ip["h"][-1][1] / 100) - 1) * 100
        impl = _caixa("A inflação implícita de hoje",
                      f'<div class="inds"><div class="ind"><p>{esc(gt.nome_tit(pre))}</p><strong>{gt.fmt_taxa(pre, pre["h"][-1][1])}</strong></div>'
                      f'<div class="ind"><p>{esc(gt.nome_tit(ip))}</p><strong>{gt.fmt_taxa(ip, ip["h"][-1][1])}</strong></div>'
                      f'<div class="ind"><p>Inflação que empata os dois</p><strong>{pct(inf, 2)} ao ano</strong></div>'
                      f'<div class="ind"><p>IPCA dos últimos 12 meses</p><strong>{pct(ipca, 2)}</strong></div></div>',
                      f'Se a inflação média até lá ficar acima de {pct(inf, 2)}, o IPCA+ rende mais; abaixo, o Prefixado ganha. '
                      'Conta: (1 + taxa do prefixado) ÷ (1 + taxa real do IPCA+) − 1.')
    return [
        _txt('<h2>Comece pelo objetivo</h2><ul><li><strong>Reserva de emergência ou dinheiro que pode ser usado a qualquer hora:</strong> Tesouro Selic.</li>'
             '<li><strong>Objetivo com data, de 2 a 5 anos:</strong> Prefixado ou IPCA+ com vencimento perto da data. Assim você leva até o fim e recebe o contratado.</li>'
             '<li><strong>Longo prazo e aposentadoria:</strong> IPCA+ (ou Renda+), que garante ganho acima da inflação.</li>'
             '<li><strong>Precisa de renda periódica:</strong> as versões com juros semestrais, sabendo que o IR é cobrado a cada pagamento.</li></ul>'
             '<h2>Prefixado ou IPCA+?</h2><p>Os dois travam uma taxa. A diferença está na inflação: o Prefixado já embute uma expectativa de inflação na taxa; '
             'o IPCA+ paga a inflação que acontecer mais a taxa real. Comparar as duas taxas de vencimentos parecidos mostra a "inflação implícita": '
             'o ponto de empate.</p>'),
        impl,
        _caixa("As taxas de hoje", _tab_td(B)),
        _txt('<h2>E se os juros mudarem?</h2><p>Quem compra Prefixado ou IPCA+ e os juros caem depois ganha duas vezes: travou a taxa alta e o preço do título sobe '
             '(dá para vender antes com lucro). Se os juros sobem, o preço cai, mas quem leva até o vencimento recebe o contratado. Por isso, só use '
             'títulos longos com dinheiro que pode esperar o vencimento.</p>'),
    ]


def g_marcacao(B, ctx):
    ts = [t for t in gt.titulos(B) if t["tipo"] == "Tesouro IPCA+"]
    ex = ""
    if ts:
        t = max(ts, key=lambda x: x["venc"])
        h = t["h"]
        alvo = (dt.date.fromisoformat(h[-1][0]) - dt.timedelta(days=365)).isoformat()
        ant = next((x for x in reversed(h) if x[0] <= alvo and x[1] is not None and x[3]), None)
        if ant and h[-1][4] and ant[3]:
            var_p = (h[-1][4] / ant[3] - 1) * 100
            ex = _caixa(f"Um ano no {esc(gt.nome_tit(t))}",
                        f'<div class="inds"><div class="ind"><p>Taxa em {data_br(ant[0])}</p><strong>{gt.fmt_taxa(t, ant[1])}</strong></div>'
                        f'<div class="ind"><p>Taxa em {data_br(h[-1][0])}</p><strong>{gt.fmt_taxa(t, h[-1][1])}</strong></div>'
                        f'<div class="ind"><p>Preço de compra há um ano</p><strong>{brl(ant[3])}</strong></div>'
                        f'<div class="ind"><p>Preço de venda hoje</p><strong>{brl(h[-1][4])}</strong></div>'
                        f'<div class="ind"><p>Resultado de quem comprou e vendeu</p><strong class="{"up" if var_p > 0 else "dn"}">{pct(var_p, 1, True)}</strong></div></div>',
                        f'Bruto, antes do IR e da custódia. O resultado mistura duas forças: a inflação e os juros do período, que somam, e a mudança da taxa, que '
                        f'{"tirou" if h[-1][1] > ant[1] else "somou"} (a taxa {"subiu" if h[-1][1] > ant[1] else "caiu"} {nf(abs(h[-1][1] - ant[1]), 2)} ponto). '
                        f'<a href="{gt.url(t)}">Ver o histórico da taxa</a>')
    return [
        _txt('<h2>Por que o preço muda</h2><p>Um título prefixado ou IPCA+ promete pagar um valor certo no vencimento. O preço de hoje é esse valor trazido a valor '
             'presente pela taxa de juros do mercado. Se as taxas sobem, o mesmo valor futuro vale menos hoje: o preço cai. Se as taxas caem, o preço sobe.</p>'
             '<p>Exemplo simples: um título que paga R$ 1.000 daqui a 10 anos. Com taxa de 6% ao ano, vale hoje R$ 558. Se a taxa vai para 7%, passa a valer '
             'R$ 508, quase 9% a menos, de um dia para o outro.</p>'
             '<h2>Quanto mais longo, mais oscila</h2><p>A sensibilidade do preço aos juros é medida pela <strong>duration</strong> (prazo médio dos pagamentos). '
             'Uma regra aproximada: <strong>variação do preço ≈ − duration × variação da taxa</strong>. Um título com duration de 15 anos perde cerca de 15% se a '
             'taxa sobe 1 ponto. O Tesouro Selic tem duration quase zero, por isso quase não oscila.</p>'),
        ex,
        _txt('<h2>O que fazer com isso</h2><ul><li><strong>Levando até o vencimento</strong>, a marcação a mercado não importa: você recebe a taxa contratada.</li>'
             '<li><strong>Vender antes</strong> pode dar lucro (se os juros caíram) ou prejuízo (se subiram).</li>'
             '<li><strong>Casar o vencimento com o objetivo</strong> é a melhor proteção. Dinheiro que pode ser necessário antes vai para o Tesouro Selic.</li>'
             '<li>O mesmo vale para <a href="/aprenda/debentures/o-que-e-debenture/">debêntures</a>, CDBs prefixados e fundos de renda fixa: todos são marcados a mercado.</li></ul>'),
    ]


# ---------------------------------------------------------------- debêntures
def _debs(B):
    import gerar_debentures as gd
    D = gd.carregar(B)
    return gd, D, (gd.codigos(B) if D["hoje"] else [])


def g_debenture(B, ctx):
    gd, D, cods = _debs(B)
    top = sorted(cods, key=lambda c: -gd.resumo(B, c)["vol"])[:10]
    n_isen = sum(1 for c in cods if gd.resumo(B, c)["isenta"])
    return [
        _txt('<h2>Emprestar para uma empresa</h2><p>Debênture é um título de dívida emitido por uma empresa. Quem compra empresta dinheiro e recebe juros, '
             'em geral a cada seis meses, e o valor de volta no vencimento (ou em parcelas, as amortizações). As empresas usam para financiar projetos, '
             'trocar dívidas mais caras ou crescer.</p>'
             '<h2>Como rende</h2><ul><li><strong>IPCA+:</strong> inflação mais uma taxa, a mais comum entre as incentivadas.</li>'
             '<li><strong>CDI+:</strong> CDI mais uma taxa fixa (spread).</li><li><strong>% do CDI</strong> e <strong>prefixadas</strong>, menos comuns.</li></ul>'
             '<h2>Incentivadas: isentas de IR</h2><p>As debêntures da Lei 12.431, de projetos de infraestrutura, são <strong>isentas de IR para pessoa física</strong>. '
             'As demais pagam IR pela tabela regressiva, como o Tesouro e os CDBs. Atenção: as "debêntures de infraestrutura" da Lei 14.801, de 2024, '
             'não são isentas para pessoa física; o benefício delas é para a empresa. Veja <a href="/aprenda/debentures/debenture-incentivada/">debênture '
             'incentivada</a>.</p>'
             '<h2>Os riscos</h2><ul><li><strong>Não tem FGC.</strong> Se a empresa não pagar, você entra na fila de credores. A garantia (real, quirografária, '
             'subordinada) diz em que lugar da fila.</li><li><strong>Liquidez:</strong> a venda antes do vencimento é no mercado secundário, pelo preço do dia, e '
             'muitas debêntures passam dias sem negócio.</li><li><strong>Marcação a mercado:</strong> o preço cai quando os juros sobem.</li>'
             '<li><strong>Quem pode comprar:</strong> parte das emissões é só para investidores profissionais ou qualificados no início.</li></ul>'),
        _caixa("As debêntures mais negociadas", _tab(gd.CAB, [gd.linha(B, c) for c in top]),
               f'{len(cods)} debêntures com taxa da ANBIMA de {data_br(D["data"] or "")}, {n_isen} incentivadas. Volume nos últimos 30 dias. '
               '<a href="/debentures/">Todas as debêntures</a> · <a href="/debentures/filtro/">Filtro</a>') if top else "",
        _txt('<h2>Onde comprar</h2><p>Pela corretora, nas ofertas novas (mercado primário) ou de outros investidores (secundário). A taxa oferecida pela corretora '
             'costuma ser um pouco menor que a taxa indicativa da ANBIMA mostrada no site: a diferença é a remuneração da corretora. Compare antes de fechar.</p>'
             '<p>Para comparar com o Tesouro e entender o prêmio, veja <a href="/aprenda/debentures/como-analisar-uma-debenture/">como analisar uma debênture</a>.</p>'),
    ]


def g_incentivada(B, ctx):
    gd, D, cods = _debs(B)
    selic, cdi, ipca = _ind(B)
    lin = []
    if ipca is not None:
        for r in (6, 7, 8, 9):
            nom = (1 + ipca / 100) * (1 + r / 100) - 1
            eq = ((1 + nom / 0.85) / (1 + ipca / 100) - 1) * 100
            lin.append(f'<tr><td class="nm">IPCA + {nf(r, 1)}% isenta</td><td>IPCA + {nf(eq, 2)}%</td></tr>')
    if cdi:
        for s in (0.5, 1.0, 2.0):
            tot = ((1 + cdi / 100) * (1 + s / 100) - 1) * 100
            lin.append(f'<tr><td class="nm">CDI + {nf(s, 1)}% isenta</td><td>{nf(tot / cdi * 100 / 0.85, 0)}% do CDI</td></tr>')
    top = sorted([c for c in cods if gd.resumo(B, c)["isenta"]], key=lambda c: -gd.resumo(B, c)["vol"])[:8]
    return [
        _txt('<h2>Por que são isentas</h2><p>Para atrair dinheiro de pessoas físicas para obras de infraestrutura (geração e transmissão de energia, saneamento, '
             'rodovias, ferrovias, portos), a Lei 12.431, de 2011, zerou o IR dessas debêntures para pessoa física, tanto nos juros quanto no ganho na venda. '
             'Precisam de aprovação do projeto pelo ministério do setor. No site, aparecem com o selo "Isenta de IR".</p>'
             '<h2>Como comparar com um investimento com IR</h2><p>Não dá para comparar a taxa de uma isenta direto com a do Tesouro ou de um CDB, que pagam IR. '
             'É preciso "bruteá-la": dividir o ganho por (1 − alíquota do IR). Para prazos acima de 2 anos, a alíquota é 15%, então divide-se por 0,85.</p>'
             '<p>Na IPCA+, a conta é feita sobre o ganho nominal (inflação mais taxa), não só sobre a taxa real. Por isso a vantagem da isenção cresce quando a '
             'inflação está alta.</p>'),
        _caixa("Quanto um investimento com IR precisa pagar para empatar", _tab('<th class="nm">Debênture isenta</th><th>Equivalente com IR de 15%</th>', lin),
               f'Com o IPCA dos últimos 12 meses ({pct(ipca, 2)}) e o CDI de hoje ({pct(cdi, 2)}), mantidos constantes. Cada página de debênture faz essa conta.') if lin else "",
        _caixa("Incentivadas mais negociadas", _tab(gd.CAB, [gd.linha(B, c) for c in top]), '<a href="/debentures/isentas/">Todas as isentas</a>') if top else "",
        _txt('<h2>Isenção não elimina o risco</h2><p>A isenção melhora o retorno, mas o risco de crédito continua o mesmo de qualquer debênture, e não há FGC. '
             'Uma taxa isenta muito acima das outras costuma refletir risco maior. Para quem prefere diversificar, os '
             '<a href="/aprenda/fiis/fiagro-e-fi-infra/">FI-Infra</a> têm a mesma isenção numa carteira de várias debêntures.</p>'),
    ]


def g_analisar_deb(B, ctx):
    gd, D, cods = _debs(B)
    ex = ""
    cand = [c for c in cods if gd.resumo(B, c)["idx"] == "IPCA" and gd.resumo(B, c)["isenta"] and gd.resumo(B, c)["cnpj"]
            and D["cnpj_emp"].get(gd.resumo(B, c)["cnpj"])]
    if cand:
        c = max(cand, key=lambda c: gd.resumo(B, c)["vol"])
        y = gd.resumo(B, c)
        cm = gd.comparacao(B, c)
        ind = gs.indicadores_cache(B, D["cnpj_emp"][y["cnpj"]])
        tiles = [("Taxa indicativa", gd.fmt_tx(y["idx"], y["txi"]))]
        if cm.get("ref"):
            tiles.append((gt.nome_tit(cm["ref"]), gt.fmt_taxa(cm["ref"], cm["ref"]["h"][-1][1])))
        if cm.get("premio") is not None:
            tiles.append(("Prêmio sobre o Tesouro", f'{nf(cm["premio"], 2)} p.p.'))
        if cm.get("equiv_txt"):
            tiles.append(("Equivalente com IR", cm["equiv_txt"]))
        tiles += [("Duration", f'{nf(y["dur"], 1)} anos' if y["dur"] else "–"), ("Negociado em 30 dias", ab(y["vol"]))]
        if ind and ind.get("dl_ebitda") is not None:
            tiles.append(("Dívida líquida / EBITDA do emissor", f'{nf(ind["dl_ebitda"], 1)}x'))
        if y.get("garantia"):
            tiles.append(("Garantia", y["garantia"]))
        ex = _caixa(f'Exemplo: {c}, da {esc(y["emp"])}', '<div class="inds">' + "".join(f'<div class="ind"><p>{esc(a)}</p><strong>{b}</strong></div>' for a, b in tiles) + '</div>',
                    f'<a href="{gd.url(c)}">Ver a página completa da {c}</a>')
    return [
        _txt('<h2>1. O prêmio sobre o Tesouro</h2><p>O ponto de partida é comparar com o título público de prazo parecido: a NTN-B (Tesouro IPCA+ com juros '
             'semestrais) para as IPCA+, o Tesouro Selic para as CDI+. A diferença é o prêmio que o mercado exige pelo risco da empresa e pela menor liquidez. '
             'Prêmio pequeno indica empresa vista como sólida; prêmio muito alto é sinal de alerta.</p>'
             '<h2>2. A saúde do emissor</h2><p>Quando a empresa tem ações na bolsa, a página da debênture mostra dívida líquida/EBITDA, lucro e margem. Olhe a '
             'tendência da dívida e se a geração de caixa cobre os juros com folga. Emissores que são subsidiárias ou empresas de projeto (SPE) dependem da '
             'controladora ou do próprio projeto; os balanços ficam no site de RI.</p>'
             '<h2>3. Garantia e estrutura</h2><p><strong>Real</strong> tem um bem específico em garantia; <strong>quirografária</strong> não tem, e o credor '
             'disputa com os demais; <strong>subordinada</strong> fica depois de todos. Veja também se há resgate antecipado previsto e o agente fiduciário.</p>'
             '<h2>4. Prazo e duration</h2><p>Quanto maior a duration, mais o preço oscila com os juros. Se você pode precisar vender antes, prefira prazos curtos.</p>'
             '<h2>5. Liquidez</h2><p>Veja quanto foi negociado e em quantos dias. Debênture que não negocia é difícil de vender sem desconto.</p>'
             '<h2>6. Rating</h2><p>As agências (S&amp;P, Fitch, Moody\'s) dão notas às emissões, mas as notas não são dado aberto. O site mostra qual agência avaliou, '
             'quando a CVM informa; a nota está no site da agência e nos documentos da oferta. O prêmio sobre o Tesouro costuma reagir antes do rating.</p>'),
        ex,
        _txt('<h2>Sinais de alerta</h2><ul><li>Taxa muito acima das debêntures de empresas parecidas.</li><li>Preço bem abaixo de 100% do PU par sem que os '
             'juros gerais tenham subido (o mercado está desconfiando).</li><li>Emissor em recuperação judicial, com dívida/EBITDA alta e subindo ou com '
             'prejuízos seguidos.</li><li>Concentração: muitas debêntures do mesmo emissor ou setor na carteira.</li></ul>'
             '<p>Para comparar várias, use o <a href="/debentures/filtro/">filtro de debêntures</a>.</p>'),
    ]


# ---------------------------------------------------------------- imposto de renda
def g_ir_rv(B, ctx):
    lin = [("Ações (operação comum)", "15%", "Vendas de até R$ 20 mil no mês: lucro isento"),
           ("Ações (day trade)", "20%", "Não há"), ("FIIs, Fiagros (venda de cotas)", "20%", "Não há"),
           ("FIIs, Fiagros (rendimentos)", "Isentos*", "*Com 100 cotistas ou mais e menos de 10% das cotas"),
           ("FI-Infra (rendimentos e venda)", "Isentos", "Para pessoa física"),
           ("ETFs de ações, exterior e cripto", "15% (20% day trade)", "Não há"),
           ("ETFs de renda fixa", "25% a 15%, na fonte", "Alíquota pelo prazo médio da carteira"),
           ("BDRs (venda)", "15% (20% day trade)", "Não há"), ("BDRs (dividendos)", "Tabela progressiva", "Carnê-leão, mês seguinte")]
    return [
        _txt('<p>Na renda variável, o imposto sobre o lucro das vendas é calculado e pago por você, todo mês, por DARF (código 6015), até o último dia útil do '
             'mês seguinte ao da venda. A corretora só retém um valor simbólico na fonte, o "dedo-duro" (0,005% do valor vendido nas operações comuns e 1% do '
             'lucro no day trade), que você desconta do imposto devido.</p>'),
        _caixa("Quanto se paga em cada produto", _tab('<th class="nm">Produto</th><th>IR</th><th>Isenção</th>',
                                                      [f'<tr><td class="nm">{a}</td><td><strong>{b}</strong></td><td>{c}</td></tr>' for a, b, c in lin]),
               'Regras para pessoa física residente no Brasil em 2026.'),
        _txt('<h2>A isenção de R$ 20 mil</h2><p>Vale só para <strong>ações</strong>, em operações comuns. O limite é sobre o <strong>total vendido no mês</strong>, '
             'não sobre o lucro. Vendeu R$ 19 mil com lucro de R$ 3 mil: isento. Vendeu R$ 21 mil com lucro de R$ 500: paga 15% sobre os R$ 500. '
             'ETFs, BDRs e FIIs não têm essa isenção.</p>'
             '<h2>Prejuízo abate lucro</h2><p>Prejuízo em um mês pode ser descontado de lucros futuros, sem prazo, desde que seja da mesma natureza: operação '
             'comum com operação comum, day trade com day trade. Prejuízo com FIIs só abate lucro com FIIs. Registre tudo na declaração anual, mesmo sem '
             'imposto a pagar.</p>'
             '<h2>Na declaração anual</h2><p>As posições vão em Bens e Direitos pelo custo de compra (não pelo valor de mercado), o lucro isento vai em '
             'Rendimentos Isentos e as operações tributáveis, mês a mês, na ficha de Renda Variável.</p>'
             '<p class="sm">Informação geral, não substitui a orientação de um contador.</p>'),
    ]


def g_ir_rf(B, ctx):
    selic, cdi, ipca = _ind(B)
    lin = []
    if cdi:
        for meses, dias in ((6, 182), (12, 365), (24, 730), (36, 1095)):
            g = 10000 * ((1 + cdi / 100) ** (meses / 12) - 1)
            al = gt.ir_aliquota(dias)
            lin.append(f'<tr><td class="nm">{meses} meses</td><td>{brl(g)}</td><td>{nf(al, 1)}%</td><td>−{brl(g * al / 100)}</td><td><strong>{brl(g * (1 - al / 100))}</strong></td></tr>')
    return [
        _txt('<h2>A tabela regressiva</h2><p>Tesouro Direto, CDB, debêntures não incentivadas e fundos de renda fixa pagam IR sobre o ganho, com alíquota que '
             'cai conforme o tempo da aplicação. O imposto é retido na fonte: o valor que cai na conta já é líquido.</p>' + _ir_tab() +
             '<p><strong>IOF:</strong> só em resgates com menos de 30 dias, regressivo de 96% do rendimento no 1º dia a zero no 30º.</p>'),
        _caixa("R$ 10 mil a 100% do CDI: quanto fica de IR", _tab('<th class="nm">Prazo</th><th>Ganho bruto</th><th>Alíquota</th><th>IR</th><th>Ganho líquido</th>', lin),
               f'CDI de hoje ({pct(cdi, 2)}) mantido constante. <a href="/tesouro/simulador/">Simulador de renda fixa</a>') if lin else "",
        _txt('<h2>Os isentos para pessoa física</h2><ul><li><strong>LCI e LCA</strong> (letras de crédito imobiliário e do agronegócio).</li>'
             '<li><strong>CRI e CRA.</strong></li><li><strong>Debêntures incentivadas</strong> (Lei 12.431) e os <strong>FI-Infra</strong>.</li>'
             '<li><strong>Poupança.</strong></li></ul><p>A tributação desses papéis voltou ao debate em Brasília mais de uma vez; a proposta de 2025 que cobraria 5% '
             'não virou lei. Para comparar um isento com um tributado, divida o ganho do isento por (1 − alíquota); veja o '
             '<a href="/aprenda/debentures/debenture-incentivada/">exemplo das debêntures</a>.</p>'
             '<h2>Fundos de renda fixa: o come-cotas</h2><p>Nos fundos abertos, o IR é antecipado em maio e novembro (15% nos fundos de longo prazo, 20% nos de '
             'curto prazo), descontando cotas. No resgate, cobra-se a diferença até a alíquota da tabela. ETFs de renda fixa não têm come-cotas.</p>'
             '<h2>Custódia do Tesouro</h2><p>Não é imposto, mas pesa: 0,20% ao ano, com isenção no Tesouro Selic até R$ 10 mil.</p>'
             '<p class="sm">Informação geral, não substitui a orientação de um contador.</p>'),
    ]


def g_ir_div(B, ctx):
    return [
        _txt('<h2>O que mudou em 2026</h2><p>Duas leis aprovadas no fim de 2025 mudaram a tributação dos proventos de ações:</p><ul>'
             '<li><strong>JCP:</strong> a retenção na fonte subiu de 15% para <strong>17,5%</strong> a partir de 1º de janeiro de 2026 (Lei Complementar 224/2025). '
             'Vale também para JCP aprovado em 2025 e pago em 2026.</li>'
             '<li><strong>Dividendos:</strong> continuam isentos até <strong>R$ 50 mil por mês, pagos pela mesma empresa à mesma pessoa</strong>. Acima disso, '
             'a empresa retém <strong>10% sobre o total pago no mês</strong>, não só sobre o excedente (Lei 15.270/2025).</li>'
             '<li><strong>Imposto mínimo (IRPFM):</strong> quem tem renda total acima de R$ 600 mil no ano paga um imposto mínimo na declaração, com alíquota que '
             'sobe de 0% a 10% entre R$ 600 mil e R$ 1,2 milhão, considerando inclusive dividendos isentos. Os 10% retidos funcionam como antecipação.</li></ul>'),
        _caixa("Na prática", _tab('<th class="nm">Situação</th><th>IR</th>', [
            '<tr><td class="nm">JCP de R$ 1.000</td><td>R$ 175 retidos; recebe R$ 825</td></tr>',
            '<tr><td class="nm">Dividendos de R$ 30 mil de uma empresa no mês</td><td>Sem retenção</td></tr>',
            '<tr><td class="nm">R$ 30 mil da empresa A e R$ 30 mil da empresa B no mesmo mês</td><td>Sem retenção (o limite é por empresa)</td></tr>',
            '<tr><td class="nm">R$ 60 mil de uma mesma empresa no mês</td><td>R$ 6.000 retidos (10% do total)</td></tr>']),
            'Para a maioria dos investidores pessoa física, só o JCP muda. A carteira do site já estima os proventos líquidos.'),
        _txt('<h2>E os outros produtos</h2><ul><li><strong>FIIs e Fiagros:</strong> rendimentos continuam isentos, com 100 cotistas ou mais, cotas em bolsa e '
             'menos de 10% das cotas.</li><li><strong>FI-Infra:</strong> isentos.</li><li><strong>ETFs que distribuem:</strong> 15% retidos na fonte.</li>'
             '<li><strong>BDRs:</strong> dividendos no carnê-leão, pela tabela progressiva, com o imposto do país de origem já descontado.</li></ul>'
             '<h2>O que muda na escolha das ações</h2><p>Para o pequeno investidor, quase nada, fora o JCP um pouco menor. Empresas que distribuem muito em JCP '
             '(bancos, por exemplo) rendem um pouco menos líquido do que antes. Para quem recebe valores altos de uma só empresa, pagar dividendos em '
             'parcelas mensais menores evita a retenção, decisão que é da empresa, não do acionista.</p>'
             '<p>Veja o básico de proventos em <a href="/aprenda/acoes/dividendos-e-jcp/">dividendos e JCP</a>.</p>'
             '<p class="sm">Informação geral, não substitui a orientação de um contador.</p>'),
    ]


# ---------------------------------------------------------------- catálogo
GUIAS = [
    ("comecar", "por-onde-comecar", "Por onde começar a investir: dívidas, reserva de emergência e objetivos",
     "Por onde começar a investir", "Os cinco passos antes do primeiro investimento, com as taxas de hoje para a reserva de emergência.", g_comecar),
    ("comecar", "renda-fixa-ou-variavel", "Renda fixa ou renda variável: diferenças, riscos e quanto colocar em cada uma",
     "Renda fixa ou renda variável?", "O que muda entre emprestar e ser sócio, com as taxas e o Ibovespa de hoje.", g_rf_rv),
    ("comecar", "juros-compostos", "Juros compostos: como funcionam e quanto seu dinheiro rende com o CDI de hoje",
     "Juros compostos", "Juros sobre juros, a regra dos 72 e uma tabela com R$ 10 mil e R$ 500 por mês no CDI de hoje.", g_juros),
    ("acoes", "o-que-e-acao", "O que é uma ação e como investir: ON, PN, units e como comprar",
     "O que é uma ação", "Como funciona uma ação, os códigos 3, 4 e 11, como comprar e as maiores empresas da bolsa hoje.", g_acao),
    ("acoes", "como-analisar-uma-acao", "Como analisar uma ação: P/L, P/VP, ROE, dívida e outros indicadores",
     "Como analisar uma ação", "Os múltiplos que dizem se uma ação está cara ou barata, com o exemplo de uma das maiores empresas da bolsa.", g_analisar),
    ("acoes", "dividendos-e-jcp", "Dividendos e JCP: datas, dividend yield e o imposto em 2026",
     "Dividendos e JCP", "Data-com, data ex, DY e payout, as ações com maior DY hoje e o que mudou no IR.", g_dividendos),
    ("acoes", "como-ler-o-balanco", "Como ler o balanço de uma empresa: DRE, balanço patrimonial e fluxo de caixa",
     "Como ler o balanço", "Receita, EBITDA, lucro, dívida e patrimônio: o que olhar nas demonstrações da CVM.", g_balanco),
    ("fiis", "o-que-e-fii", "O que é fundo imobiliário (FII): tipos, rendimentos e imposto",
     "O que é FII", "Tijolo, papel, fundos de fundos, rendimentos mensais isentos e os FIIs mais negociados hoje.", g_fii),
    ("fiis", "como-analisar-um-fii", "Como analisar um FII: dividend yield, P/VP, vacância e outros pontos",
     "Como analisar um FII", "O que olhar em fundos de tijolo e de papel, com o DY e o P/VP medianos da bolsa hoje.", g_analisar_fii),
    ("fiis", "fiagro-e-fi-infra", "Fiagro e FI-Infra: o que são, diferenças para o FII e imposto",
     "Fiagro e FI-Infra", "Os fundos do agro e de infraestrutura, por que o FI-Infra é o mais isento e os mais negociados.", g_fiagro_infra),
    ("bdrs", "o-que-e-bdr", "O que é BDR: como investir em empresas de fora pela B3, dólar e imposto",
     "O que é BDR", "Como funciona o recibo de ação estrangeira, o efeito do dólar, o imposto e os BDRs mais negociados.", g_bdr),
    ("etfs", "o-que-e-etf", "O que é ETF: fundos de índice, tipos e imposto",
     "O que é ETF", "Como funciona um fundo de índice, os tipos, reinvestimento ou distribuição e o imposto.", g_etf),
    ("etfs", "como-escolher-um-etf", "Como escolher um ETF: índice, taxa, liquidez e dólar",
     "Como escolher um ETF", "Seis critérios para comparar ETFs parecidos, com os mais negociados de cada grupo.", g_escolher_etf),
    ("tesouro", "como-funciona-o-tesouro-direto", "Como funciona o Tesouro Direto: títulos, custos, imposto e as taxas de hoje",
     "Como funciona o Tesouro Direto", "Os títulos, quanto custa, o imposto e o que acontece se vender antes, com as taxas de hoje.", g_tesouro),
    ("tesouro", "selic-prefixado-ou-ipca", "Tesouro Selic, Prefixado ou IPCA+: qual escolher para cada objetivo",
     "Selic, Prefixado ou IPCA+?", "Qual título usar em cada objetivo e a inflação implícita de hoje entre Prefixado e IPCA+.", g_qual_tesouro),
    ("tesouro", "marcacao-a-mercado", "Marcação a mercado: por que o preço do Tesouro e das debêntures oscila",
     "Marcação a mercado", "Por que títulos de renda fixa sobem e caem antes do vencimento, com o exemplo do último ano.", g_marcacao),
    ("debentures", "o-que-e-debenture", "O que é debênture: como funciona, riscos, isenção e onde comprar",
     "O que é debênture", "Dívida de empresas, indexadores, incentivadas isentas, riscos e as debêntures mais negociadas hoje.", g_debenture),
    ("debentures", "debenture-incentivada", "Debênture incentivada: por que é isenta de IR e como comparar com o Tesouro e o CDB",
     "Debênture incentivada", "A Lei 12.431, a conta para comparar uma isenta com um investimento com IR e as incentivadas mais negociadas.", g_incentivada),
    ("debentures", "como-analisar-uma-debenture", "Como analisar uma debênture: prêmio sobre o Tesouro, emissor, garantia e liquidez",
     "Como analisar uma debênture", "Seis pontos para avaliar uma debênture, com um exemplo real e os sinais de alerta.", g_analisar_deb),
] + [("opcoes", a[0], a[1], a[2], a[3], a[4]) for a in aop.AULAS] + [
    ("imposto", "renda-variavel", "Imposto de renda em ações, FIIs, ETFs e BDRs: alíquotas, isenção de R$ 20 mil e DARF",
     "IR em ações, FIIs, ETFs e BDRs", "Quanto se paga em cada produto, a isenção de R$ 20 mil, prejuízos e DARF.", g_ir_rv),
    ("imposto", "renda-fixa", "Imposto de renda na renda fixa: tabela regressiva, IOF, isentos e come-cotas",
     "IR na renda fixa", "A tabela regressiva com um exemplo no CDI de hoje, os investimentos isentos e o come-cotas.", g_ir_rf),
    ("imposto", "dividendos-jcp-2026", "IR sobre dividendos e JCP em 2026: o que mudou e quem paga",
     "IR sobre dividendos e JCP", "JCP a 17,5%, retenção de 10% acima de R$ 50 mil por mês e o imposto mínimo anual, com exemplos.", g_ir_div),
]


def url_guia(tema, slug):
    return f"/aprenda/{tema}/{slug}/"


def menu(ativo) -> str:
    itens = [("/aprenda/", "Início")] + [(f"/aprenda/{k}/", n) for k, n, *_ in TEMAS]
    return '<nav class="abas-tipo" aria-label="Aprenda por produto">' + "".join(
        f'<a href="{u}"{" aria-current=page" if u == ativo else ""}>{n}</a>' for u, n in itens) + '</nav>'


def n_aula(slug):
    return next((i + 1 for i, a in enumerate(aop.AULAS) if a[0] == slug), None)


def cartoes(guias) -> str:
    return '<div class="aprenda-grade">' + "".join(
        f'<a class="cd aprenda-card" href="{url_guia(t, s)}"><p class="eyebrow">{"Aula " + str(n_aula(s)) if t == "opcoes" else esc(NOME_TEMA[t])}</p>'
        f'<h3>{esc(curto)}</h3><p class="sm">{esc(res)}</p></a>'
        for t, s, _, curto, res, _ in guias) + '</div>'


AVISO = '<p class="sm aprenda-aviso">Conteúdo educativo, com dados públicos atualizados todo dia. Não é recomendação de investimento.</p>'


def pg_inicio(B) -> str:
    blocos = ""
    for k, n, desc, hub in TEMAS:
        gs_ = [g for g in GUIAS if g[0] == k]
        blocos += (f'<section class="aprenda-tema"><h2><a href="/aprenda/{k}/">{esc(n)}</a></h2><p class="sm">{esc(desc)}</p>{cartoes(gs_)}</section>')
    corpo = (f'<section class="cd hero"><div><p class="eyebrow">Aprenda</p><h1>Aprenda a investir com os números de hoje</h1>'
             f'<p class="lede">Guias curtos sobre cada investimento do site, com as taxas, as empresas e os fundos de verdade, atualizados todo dia. '
             f'Comece pelos primeiros passos ou escolha um produto.</p>{menu("/aprenda/")}</div></section>{blocos}{AVISO}')
    return gs.pagina(B, "/aprenda/", "Aprenda a investir: ações, FIIs, ETFs, BDRs, Tesouro Direto e debêntures",
                     "Guias para aprender a investir em ações, fundos imobiliários, ETFs, BDRs, Tesouro Direto e debêntures, com os números de hoje e o imposto de 2026.",
                     corpo, "/aprenda/")


def pg_tema(B, k) -> str:
    _, n, desc, hub = next(t for t in TEMAS if t[0] == k)
    gs_ = [g for g in GUIAS if g[0] == k]
    rot_hub = {"/": "Ver todas as ações", "/fiis/": "Ver os FIIs", "/bdrs/": "Ver os BDRs", "/etfs/": "Ver os ETFs", "/tesouro/": "Ver as taxas do Tesouro",
               "/debentures/": "Ver as debêntures"}.get(hub)
    corpo = (f'<p class="sm migalha"><a href="/aprenda/">Aprenda</a> › {esc(n)}</p><section class="cd hero"><div><p class="eyebrow">Aprenda</p>'
             f'<h1>{"Curso de opções: do zero às estratégias" if k == "opcoes" else esc(n) + ": guias para entender e investir"}</h1><p class="lede">{esc(desc)}</p>{menu(f"/aprenda/{k}/")}'
             + (f'<p><a class="btn on" href="{hub}">{rot_hub}</a></p>' if hub else "") + f'</div></section>{cartoes(gs_)}{AVISO}')
    return gs.pagina(B, f"/aprenda/{k}/", "Curso de opções grátis: do zero às estratégias, com preços de hoje" if k == "opcoes" else f"{n}: guias para aprender a investir", f"{desc} Guias com os números de hoje.", corpo, "/aprenda/")


def pg_guia(B, ctx, g) -> str:
    tema, slug, titulo, curto, resumo, fn = g
    blocos = "".join(b for b in fn(B, ctx) if b)
    irmaos = [x for x in GUIAS if x[0] == tema and x[1] != slug]
    nav_aula, eyebrow = "", f"Aprenda · {esc(NOME_TEMA[tema])}"
    if tema == "opcoes":
        n = n_aula(slug)
        eyebrow = f"Curso de opções · Aula {n} de {len(aop.AULAS)}"
        ant = aop.AULAS[n - 2] if n > 1 else None
        prox_a = aop.AULAS[n] if n < len(aop.AULAS) else None
        nav_aula = ('<section class="cd aula-nav">'
                    + (f'<a class="btn on" href="{url_guia("opcoes", ant[0])}">← Aula {n - 1}: {esc(ant[2])}</a>' if ant else "")
                    + (f'<a class="btn" href="{url_guia("opcoes", prox_a[0])}">Aula {n + 1}: {esc(prox_a[2])} →</a>' if prox_a else
                       '<a class="btn" href="/opcoes/">Fim do curso: ver as opções de hoje →</a>') + '</section>')
        irmaos = []
    i = next(n for n, x in enumerate(TEMAS) if x[0] == tema)
    prox = TEMAS[(i + 1) % len(TEMAS)]
    hub = TEMAS[i][3]
    mais = "" if tema == "opcoes" else (f'<section class="cd"><h2>Continue aprendendo</h2><ul class="mini">'
            + "".join(f'<li><a href="{url_guia(x[0], x[1])}"><strong>{esc(x[3])}</strong></a><span class="sm">{esc(x[4][:70])}</span></li>' for x in irmaos)
            + f'<li><a href="/aprenda/{prox[0]}/"><strong>Próximo tema: {esc(prox[1])}</strong></a></li></ul>'
            + (f'<p><a class="btn on" href="{hub}">Ver os dados de {esc(NOME_TEMA[tema]).lower()}</a></p>' if hub else "") + '</section>')
    corpo = (f'<p class="sm migalha"><a href="/aprenda/">Aprenda</a> › <a href="/aprenda/{tema}/">{esc(NOME_TEMA[tema])}</a> › {esc(curto)}</p>'
             f'<section class="cd hero"><div><p class="eyebrow">{eyebrow}</p><h1>{esc(titulo)}</h1><p class="lede">{esc(resumo)}</p>'
             f'<p class="sm">Números atualizados em {data_br(B.ult_pregao)}.</p>{menu(f"/aprenda/{tema}/")}</div></section>'
             f'{blocos}{nav_aula}{mais}{AVISO}')
    return gs.pagina(B, url_guia(tema, slug), titulo, resumo, corpo, "/aprenda/")


# links "Aprenda" no fim das páginas de dados
LINKS = [("/opcoes/", "opcoes"), ("/debentures/", "debentures"), ("/tesouro/", "tesouro"), ("/etfs/", "etfs"), ("/bdrs/", "bdrs"), ("/fiis/", "fiis"), ("/fiagros/", "fiis"),
         ("/fi-infra/", "fiis"), ("/acoes/", "acoes"), ("/proventos/", "acoes"), ("/filtro/", "acoes"), ("/rankings/", "acoes"), ("/carteira/", "imposto")]


def rodape(caminho: str) -> str:
    if caminho.startswith("/aprenda/") or caminho in ("/sobre/",):
        return ""
    tema = "acoes" if caminho == "/" else next((t for p, t in LINKS if caminho.startswith(p)), None)
    if not tema:
        return ""
    gs_ = [g for g in GUIAS if g[0] == tema]
    if caminho.startswith("/proventos/"):
        gs_ = [g for g in GUIAS if g[1] in ("dividendos-e-jcp", "dividendos-jcp-2026")]
    if caminho.startswith("/fiagros/") or caminho.startswith("/fi-infra/"):
        gs_ = [g for g in GUIAS if g[1] in ("fiagro-e-fi-infra", "o-que-e-fii")]
    links = " · ".join(f'<a href="{url_guia(g[0], g[1])}">{esc(g[3])}</a>' for g in gs_[:3])
    return f'<section class="cd aprenda-lnk"><p><strong>Aprenda:</strong> {links} · <a href="/aprenda/">todos os guias</a></p></section>'


def gerar_aprenda(B, saida, paginas: list, escrever, acoes, bdrs, fiis, etfs) -> None:
    ctx = {"acoes": acoes, "bdrs": bdrs, "fiis": fiis, "etfs": etfs}
    pags = [("/aprenda/", pg_inicio(B))] + [(f"/aprenda/{k}/", pg_tema(B, k)) for k, *_ in TEMAS]
    for g in GUIAS:
        try:
            pags.append((url_guia(g[0], g[1]), pg_guia(B, ctx, g)))
        except Exception as e:  # noqa: BLE001  (um guia com problema de dados não derruba o site)
            print(f"  aprenda: {g[1]}: {e}")
    for caminho, html in pags:
        escrever(saida, caminho, html)
        paginas.append(caminho)
