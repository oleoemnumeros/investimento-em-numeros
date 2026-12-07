"""Minha carteira: a pessoa monta a carteira (ações, FIIs e BDRs com quantidades) e vê valor, renda, próximos proventos e documentos.

Tudo roda no navegador: a carteira fica guardada só ali (localStorage) e nada é enviado. O site publica um arquivo
com os números de cada ativo (/dados/carteira.json), refeito a cada pregão, e a página faz as contas.
"""
import datetime as dt
import json

import gerar_site as gs
from gerar_site import esc

DIAS_PROVENTOS = 45   # proventos com data-com ou pagamento a partir de 45 dias atrás
DIAS_DOCS = 60        # documentos entregues nos últimos 60 dias
MAX_DOCS = 6          # por ativo


def _br_iso(d: str) -> str:
    """dd/mm/aaaa -> aaaa-mm-dd (as datas do Fundos.NET vêm assim)."""
    try:
        dd, mm, aa = d.split("/")
        return f"{aa}-{mm}-{dd}"
    except ValueError:
        return d[:10]


def proventos(B, tk):
    """Proventos da B3; nos FIIs, completados pelos avisos de rendimento do Fundos.NET (fundo sem a lista da B3, como Fiagro)."""
    pv = list(B.proventos(tk))
    c = B.fii_tk.get(tk)
    if not c:
        return pv
    isin = (B.ativos.get(tk) or {}).get("isin")
    f = B.fii_rend.get(c) or {}
    vale = {}
    for i in f.get("ativos") or []:
        for it_isin, it_tk, tipo, com, pag, v in (f.get("docs") or {}).get(str(i)) or []:
            if tipo != "RENDIMENTO" or not (it_isin == isin or (it_tk or "").strip() == tk) or not com:
                continue
            if com not in vale or i > vale[com][0]:
                vale[com] = (i, pag, v)
    ja = {x["com"] for x in pv}
    pv += [{"tipo": "RENDIMENTO", "com": com, "pag": pag or "", "valor": v} for com, (_, pag, v) in vale.items() if com not in ja and v]
    pv.sort(key=lambda x: x["com"], reverse=True)
    return pv


def _dia(B, tk):
    """Variação do dia: (fechamento anterior, proventos em dinheiro que ficaram "ex" no último pregão) ou None.
    O fechamento anterior é ajustado por desdobramento, grupamento e bonificação que ficaram ex no dia; o provento é somado
    de volta na página, para a queda da data ex não parecer prejuízo. None se o papel não negociou no último pregão."""
    s = B.serie(tk)
    if len(s) < 2 or s[-1][0] != B.ult_pregao or not s[-2][4] or not s[-1][4]:
        return None
    d0, d1 = s[-2][0], s[-1][0]
    if (dt.date.fromisoformat(d1) - dt.date.fromisoformat(d0)).days > 10:
        return None
    m = 1.0
    for d, f in B.ajustes.get(tk) or []:
        if d0 <= d < d1:
            m *= f
    pa = s[-2][4] * m
    px = sum(x["valor"] for x in proventos(B, tk) if d0 <= x["com"] < d1)
    if abs((s[-1][4] + px) / pa - 1) > 0.45:
        return None   # salto grande demais para um dia: provável evento de ações ainda não informado pela B3
    return round(pa, 4), round(px, 6)


def _proventos(B, tk, desde):
    out = []
    for x in proventos(B, tk):
        if max(x["com"], x.get("pag") or "") < desde:
            continue
        out.append([x["com"], x.get("pag") or "", round(x["valor"], 8), gs.tipo_prov(x.get("tipo") or "")])
    return sorted(out)[-8:]


def _mensal(B, tk, hoje: str) -> dict:
    """Proventos por cota por mês (mês do pagamento; sem data de pagamento, o da data-com), dos últimos 12 meses aos
    pagamentos já anunciados: {"AAAA-MM": [pago, a receber]}. Amortização e restituição de capital não entram."""
    ini = (dt.date.fromisoformat(hoje) - dt.timedelta(days=365)).isoformat()[:7] + "-01"
    out = {}
    for x in proventos(B, tk):
        if str(x.get("tipo", "")).upper().startswith(("AMORT", "REST")):
            continue
        d = x.get("pag") or x["com"]
        if d < ini:
            continue
        k = d[:7]
        par = out.setdefault(k, [0.0, 0.0])
        par[0 if d <= hoje else 1] += x["valor"]
    return {k: [round(v[0], 6), round(v[1], 6)] for k, v in sorted(out.items())}


def _docs_acao(B, cnpj, desde):
    tags = {"Fato Relevante": "fr", "Comunicado ao Mercado": "cm", "Aviso aos Acionistas": "av"}
    out = []
    for d_ent, cat, tipo, esp, assunto, link in B.docs.get(cnpj) or []:
        if d_ent[:10] < desde:
            break
        out.append([d_ent[:10], tags.get(cat, "cm"), assunto or tipo or cat, link])
        if len(out) >= MAX_DOCS:
            break
    return out


def _docs_fii(B, cnpj, desde):
    import gerar_fii as gf
    out = []
    for ent, cat, tipo, ref, did in B.fii_docs.get(cnpj) or []:
        d = _br_iso(ent)
        if d < desde:
            continue
        cls = "ot"
        txt = f"{cat} {tipo}"
        for _nome, c, chaves in gf.CAT_DOC:
            if any(k in txt for k in chaves):
                cls = c
                break
        if cls == "rd":   # aviso de rendimento já aparece em "Próximos proventos"
            continue
        tit = (tipo or cat) + (f" ({ref})" if ref and ref != ent else "")
        out.append([d, cls, tit, f"https://fnet.bmfbovespa.com.br/fnet/publico/exibirDocumento?id={did}"])
        if len(out) >= MAX_DOCS:
            break
    return out


def dados(B, acoes, bdrs, fiis, etfs=()) -> dict:
    import gerar_etf as ge
    import gerar_fii as gf
    hoje = dt.date.fromisoformat(B.ult_pregao)
    desde_p = (hoje - dt.timedelta(days=DIAS_PROVENTOS)).isoformat()
    desde_d = (hoje - dt.timedelta(days=DIAS_DOCS)).isoformat()
    ativos = {}
    arq_nt = gs.RAIZ / "data" / "noticias.json"
    nt = (json.loads(arq_nt.read_text(encoding="utf-8")).get("tk") or {}) if arq_nt.exists() else {}
    for tipo, lista in (("acao", acoes), ("bdr", bdrs), ("fii", fiis), ("etf", etfs)):
        for tk in lista:
            s = B.serie(tk)
            if not s:
                continue
            preco = s[-1][4]
            if tipo == "fii":
                r = gf.resumo(B, tk)
                nome, setor, dy, r12 = r["nome"], r.get("segmento") or r.get("tipo") or "", r.get("dy"), r.get("tot12")
                docs = _docs_fii(B, B.fii_tk[tk], desde_d)
                url = gf.url_tk(B, tk)
                cl = gf.classe_de(B, B.fii_tk[tk])
                if cl != "fii":   # Fiagro e FI-Infra entram no grupo dos fundos, com a sigla no segmento
                    setor = f'{gf.CLASSES[cl]["sigla"]} · {setor}'

            elif tipo == "etf":
                r = ge.resumo(B, tk)
                nome, setor, dy, r12 = r["nome"], ge.GRUPOS[r["cat"]][0], r.get("dy"), r.get("tot12")
                docs, url = [], ge.url(tk)
            else:
                e = B.emp[B.tk_emp[tk]]
                nome, setor = e["nome"], e.get("setor") or ""
                r12, dy = B.dy12(tk)
                docs = [] if tipo == "bdr" else _docs_acao(B, B.tk_emp[tk], desde_d)
                url = f"/{'bdrs' if tipo == 'bdr' else 'acoes'}/{tk.lower()}/"
            ativos[tk] = {"n": nome, "t": tipo, "u": url, "s": setor, "p": round(preco, 4),
                          "dy": round(dy, 2) if dy else None, "r12": round(r12, 6) if r12 else 0,
                          "pv": _proventos(B, tk, desde_p), "m": _mensal(B, tk, B.ult_pregao), "d": docs}
            dia = _dia(B, tk)
            if dia:
                ativos[tk]["pa"] = dia[0]
                if dia[1]:
                    ativos[tk]["px"] = dia[1]
            if tipo == "fii" and gf.classe_de(B, B.fii_tk[tk]) != "fii":
                ativos[tk]["k"] = gf.classe_de(B, B.fii_tk[tk])
            if nt.get(tk):
                ativos[tk]["nt"] = nt[tk]
    import gerar_tesouro as gt
    ativos.update(gt.dados_carteira(B))   # títulos do Tesouro Direto (código TD...; preço de venda de hoje)
    import gerar_debentures as gd
    ativos.update(gd.dados_carteira(B))   # debêntures (PU indicativo da ANBIMA)
    return {"pregao": B.ult_pregao, "ativos": ativos}


def pg_carteira(B) -> str:
    sel_tipo = lambda g, padrao: ('<div class="seg cart-seg" role="group" aria-label="Tipo de investimento" data-grupo="' + g + '">'
                                  + "".join(f'<button type="button" data-v="{v}"{" class=on" if v == padrao else ""}>{n}</button>'
                                            for v, n in (("acao", "Ações"), ("fii", "FIIs"), ("bdr", "BDRs"), ("etf", "ETFs"), ("td", "Tesouro"), ("deb", "Debêntures"), ("todos", "Todos")))
                                  + "</div>")
    corpo = f"""<section class="cd hero cart-hero"><div><p class="eyebrow">Minha carteira</p><h1>Sua carteira de ações, fundos, ETFs, BDRs, Tesouro e debêntures</h1>
<p class="lede">Quanto vale, quanto rende, quanto você vai receber de proventos e o que saiu de novo sobre os seus papéis.</p>
<p class="sm"><strong>Sem cadastro:</strong> a carteira fica guardada neste navegador e nada é enviado para nós. Ela continua aqui quando você volta
ou quando o site é atualizado. Para levar para outro aparelho ou guardar uma cópia, use <strong>"Guardar link da carteira"</strong>.
Cotações e proventos do fechamento de {gs.data_br(B.ult_pregao)}.</p>
<p><a class="btn on" href="#cart-montar" id="cart-ir-editar">Adicionar ou editar papéis</a></p></div></section>

<section class="cd" id="cart-carregando"><p>Carregando sua carteira…</p></section>
<div id="cart-saida" hidden>
<section class="cd cart-resumo"><div class="cart-total"><p>Valor da carteira</p><strong id="cart-valor">–</strong><span class="cart-dia" id="cart-dia" hidden></span><span class="sm" id="cart-composicao"></span></div>
<div class="cart-kpis" id="cart-resumo"></div>
<p class="sm">Renda em 12 meses: proventos que cada papel pagou nos últimos 12 meses × a sua quantidade de hoje (brutos, antes do imposto do JCP). Não é promessa de pagamento futuro.
Variação do dia: fechamento de {gs.data_br(B.ult_pregao)} contra o pregão anterior; nos papéis que ficaram ex no dia, o provento é somado de volta (a queda do preço não é prejuízo).</p></section>

<div class="cart-graficos" id="cart-graficos"></div>

<section class="cd"><div class="cab"><div><h2>Proventos mês a mês</h2><p class="sm">Pela sua quantidade de hoje, no mês do pagamento. Barras claras: anunciados, ainda a receber.</p></div></div>
<div id="cart-mensal"></div></section>

<section class="cd"><h2>Próximos proventos</h2><div id="cart-prov"></div>
<p class="sm">Recebe quem tinha o papel no fim do pregão da data-com. JCP tem 15% de imposto retido na fonte; os valores são brutos.</p></section>

<section class="cd"><h2>Seus papéis</h2><div id="cart-pos"></div>
<p class="sm">% da carteira: peso do papel no valor total (ações, FIIs e BDRs juntos).</p></section>

<div class="g2"><section class="cd"><div class="cab"><h2>Por setor</h2>{sel_tipo("setor", "acao")}</div><div id="cart-setor"></div></section>
<section class="cd"><div class="cab"><h2>Fatos relevantes e comunicados</h2>{sel_tipo("docs", "todos")}</div>
<label class="sm cart-pick">Tipo de documento <select id="cart-doc-cat"><option value="">Todos</option></select></label>
<ul class="docs" id="cart-docs"></ul>
<p class="sm">Documentos dos últimos {DIAS_DOCS} dias (CVM e Fundos.NET). Para FIIs, os avisos de rendimento estão em "Próximos proventos".</p></section></div>

<section class="cd"><div class="cab"><div><h2>Notícias dos seus papéis</h2><p class="sm">Do Google Notícias, nos últimos 30 dias. O link abre a notícia no site do veículo.</p></div>{sel_tipo("nt", "todos")}</div>
<ul class="docs" id="cart-nt"></ul><p class="sm" id="cart-nt-busca"></p></section>
</div>

<section class="cd" id="cart-montar"><details id="cart-montar-det" open><summary><h2>Adicionar ou editar papéis</h2></summary>
<form id="cart-form" class="cart-form" autocomplete="off">
<label>Papel <input id="cart-tk" list="cart-lista" placeholder="Ex.: BBDC4, MXRF11" required maxlength="8" style="text-transform:uppercase"></label>
<label>Quantidade <input id="cart-q" type="number" min="0" step="any" inputmode="decimal" placeholder="Ex.: 100" required></label>
<button class="btn" type="submit">Adicionar</button></form>
<datalist id="cart-lista"></datalist>
<p class="sm" id="cart-msg" aria-live="polite"></p>
<details class="cart-colar"><summary>Colar ou copiar a lista inteira</summary>
<p class="sm">Um papel por linha, com a quantidade ao lado (ex.: <code>BBDC4 300</code>).</p>
<textarea id="cart-texto" rows="6" style="width:100%"></textarea>
<p><button class="btn" type="button" id="cart-importar">Usar esta lista</button> <button class="btn on" type="button" id="cart-copiar">Copiar a lista</button>
<button class="btn on" type="button" id="cart-limpar">Apagar a carteira</button></p></details>
<p><button class="btn on" type="button" id="cart-link">Guardar link da carteira</button></p></details></section>
<section class="cd" id="cart-vazia" hidden><p>Sua carteira está vazia. Adicione o primeiro papel acima ou cole a lista inteira.</p></section>
<script src="/carteira.js?v={gs.CSS_V}" defer></script>"""
    return gs.pagina(B, "/carteira/", "Minha carteira: dividendos a receber, renda e fatos relevantes dos seus papéis",
                     "Monte sua carteira de ações, FIIs e BDRs e veja quanto ela vale, quanto rende, quanto você vai receber de dividendos e os fatos relevantes recentes. Sem cadastro.",
                     corpo, "/carteira/")


def gerar_carteira(B, saida, paginas, escrever, acoes, bdrs, fiis, etfs=()):
    escrever(saida, "/dados/carteira.json", json.dumps(dados(B, acoes, bdrs, fiis, etfs), ensure_ascii=False, separators=(",", ":")))
    escrever(saida, "/carteira/", pg_carteira(B))
    paginas.append("/carteira/")
