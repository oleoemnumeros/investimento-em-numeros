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
MAX_DOCS = 4          # por ativo


def _br_iso(d: str) -> str:
    """dd/mm/aaaa -> aaaa-mm-dd (as datas do Fundos.NET vêm assim)."""
    try:
        dd, mm, aa = d.split("/")
        return f"{aa}-{mm}-{dd}"
    except ValueError:
        return d[:10]


def _proventos(B, tk, desde):
    out = []
    for x in B.proventos(tk):
        if max(x["com"], x.get("pag") or "") < desde:
            continue
        out.append([x["com"], x.get("pag") or "", round(x["valor"], 8), gs.tipo_prov(x.get("tipo") or "")])
    return sorted(out)[-8:]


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
        cls = "cm"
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


def dados(B, acoes, bdrs, fiis) -> dict:
    import gerar_fii as gf
    hoje = dt.date.fromisoformat(B.ult_pregao)
    desde_p = (hoje - dt.timedelta(days=DIAS_PROVENTOS)).isoformat()
    desde_d = (hoje - dt.timedelta(days=DIAS_DOCS)).isoformat()
    ativos = {}
    for tipo, lista in (("acao", acoes), ("bdr", bdrs), ("fii", fiis)):
        for tk in lista:
            s = B.serie(tk)
            if not s:
                continue
            preco = s[-1][4]
            if tipo == "fii":
                r = gf.resumo(B, tk)
                nome, setor, dy, r12 = r["nome"], r.get("segmento") or r.get("tipo") or "", r.get("dy"), r.get("tot12")
                docs = _docs_fii(B, B.fii_tk[tk], desde_d)
                url = f"/fiis/{tk.lower()}/"
            else:
                e = B.emp[B.tk_emp[tk]]
                nome, setor = e["nome"], e.get("setor") or ""
                r12, dy = B.dy12(tk)
                docs = [] if tipo == "bdr" else _docs_acao(B, B.tk_emp[tk], desde_d)
                url = f"/{'bdrs' if tipo == 'bdr' else 'acoes'}/{tk.lower()}/"
            ativos[tk] = {"n": nome, "t": tipo, "u": url, "s": setor, "p": round(preco, 4),
                          "dy": round(dy, 2) if dy else None, "r12": round(r12, 6) if r12 else 0,
                          "pv": _proventos(B, tk, desde_p), "d": docs}
    return {"pregao": B.ult_pregao, "ativos": ativos}


def pg_carteira(B) -> str:
    corpo = f"""<section class="cd hero"><div><p class="eyebrow">Minha carteira</p><h1>Sua carteira de ações, FIIs e BDRs</h1>
<p class="lede">Coloque os papéis que você tem e as quantidades. A página mostra quanto vale a carteira, quanto ela rende em dividendos,
quanto você vai receber nos próximos pagamentos e os fatos relevantes e comunicados recentes dos seus papéis.</p>
<p class="sm"><strong>Sua carteira fica guardada neste navegador:</strong> não pedimos cadastro e nada é enviado para nós. Ela continua aqui
quando você volta ou quando o site é atualizado. Para garantir (ou levar para outro aparelho), use <strong>"Guardar link da carteira"</strong>
e salve o link nos favoritos ou mande para você mesmo. Cotações e proventos do fechamento de {gs.data_br(B.ult_pregao)}.</p></div></section>
<section class="cd" id="cart-montar"><h2>Montar a carteira</h2>
<form id="cart-form" class="cart-form" autocomplete="off">
<label>Papel <input id="cart-tk" list="cart-lista" placeholder="Ex.: BBDC4, MXRF11" required maxlength="8" style="text-transform:uppercase"></label>
<label>Quantidade <input id="cart-q" type="number" min="0" step="any" inputmode="decimal" placeholder="Ex.: 100" required></label>
<button class="btn" type="submit">Adicionar</button></form>
<datalist id="cart-lista"></datalist>
<p class="sm" id="cart-msg" aria-live="polite"></p>
<details class="cart-colar"><summary>Colar ou copiar a lista inteira</summary>
<p class="sm">Um papel por linha, com a quantidade ao lado (ex.: <code>BBDC4 300</code>). Serve para levar a carteira para outro aparelho.</p>
<textarea id="cart-texto" rows="6" style="width:100%"></textarea>
<p><button class="btn" type="button" id="cart-importar">Usar esta lista</button> <button class="btn on" type="button" id="cart-copiar">Copiar a lista</button>
<button class="btn on" type="button" id="cart-limpar">Apagar a carteira</button></p></details>
<p><button class="btn on" type="button" id="cart-link">Guardar link da carteira</button></p></section>
<div id="cart-saida" hidden>
<section class="cd"><h2>Resumo</h2><div class="inds" id="cart-resumo"></div>
<p class="sm">Renda em 12 meses: proventos que cada papel pagou nos últimos 12 meses × a sua quantidade (dividendos e JCP brutos, antes do imposto do JCP).
Não é promessa de pagamento futuro.</p></section>
<section class="cd"><h2>Próximos proventos</h2><div class="tw"><table class="tb"><thead><tr><th>Papel</th><th>Tipo</th><th>Data-com</th><th>Pagamento</th><th>Por cota</th><th>Você recebe</th></tr></thead>
<tbody id="cart-prov"></tbody></table></div>
<p class="sm">Recebe quem tinha o papel no fim do pregão da data-com. A conta usa a quantidade de hoje. JCP tem 15% de imposto retido na fonte; o valor mostrado é bruto.</p></section>
<section class="cd"><h2>Seus papéis</h2><div id="cart-pos"></div>
<p class="sm">% da carteira: peso do papel no valor total (ações, FIIs e BDRs juntos).</p></section>
<div class="g2"><section class="cd"><h2>Por setor</h2><div id="cart-setor"></div></section>
<section class="cd"><h2>Fatos relevantes e comunicados recentes</h2><ul class="docs" id="cart-docs"></ul>
<p class="sm">Documentos dos últimos {DIAS_DOCS} dias dos seus papéis (CVM e Fundos.NET). Para FIIs, os avisos de rendimento estão em "Próximos proventos".</p></section></div>
</div>
<section class="cd" id="cart-vazia"><p>Sua carteira está vazia. Adicione o primeiro papel acima ou cole a lista inteira.</p></section>
<script src="/carteira.js?v={gs.CSS_V}" defer></script>"""
    return gs.pagina(B, "/carteira/", "Minha carteira: dividendos a receber, renda e fatos relevantes dos seus papéis",
                     "Monte sua carteira de ações, FIIs e BDRs e veja quanto ela vale, quanto rende, quanto você vai receber de dividendos e os fatos relevantes recentes. Sem cadastro.",
                     corpo, "/carteira/")


def gerar_carteira(B, saida, paginas, escrever, acoes, bdrs, fiis):
    escrever(saida, "/dados/carteira.json", json.dumps(dados(B, acoes, bdrs, fiis), ensure_ascii=False, separators=(",", ":")))
    escrever(saida, "/carteira/", pg_carteira(B))
    paginas.append("/carteira/")
