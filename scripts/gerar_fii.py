"""Páginas de fundos imobiliários (FIIs): lista, página de cada fundo, agenda de rendimentos, IFIX, filtro e rankings.

Cotação e rendimentos: B3. Patrimônio, cotas, cotistas, composição, imóveis e resultado: informes mensal e trimestral da CVM.
Documentos e histórico de rendimentos: Fundos.NET (B3), pelos avisos estruturados de "Rendimentos e Amortizações".
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re

import gerar_site as gs
from comum import DADOS, le_json
from gerar_site import MESES, brl, brl_abrev, chip, data_br, esc, mult, nf, pct, var_pct

GENERICOS = {"", "multicategoria", "outros", "híbrido", "hibrido", "multiestratégia", "multiestrategia", "títulos e val. mob.", "titulos e val. mob."}
PALAVRAS = [("Shoppings", r"shopping|mall|outlet"), ("Logística", r"galp[aã]o|log[ií]stic|centro de distribui|\bcd\b|condom[ií]nio log|armaz|industrial"),
            ("Escritórios", r"\btorre\b|edif[ií]cio|corporate|office|escrit[oó]rio|\blaje|business|tower|faria lima|paulista|berrini"),
            ("Hospitais", r"hospital"), ("Hotéis", r"hotel|resort"), ("Agências bancárias", r"ag[eê]ncia"),
            ("Varejo", r"loja|supermercado|varejo|atacad|assa[ií]|carrefour|p[aã]o de a[cç]"),
            ("Educacional", r"escola|universidade|faculdade|campus|col[eé]gio"), ("Residencial", r"residencial|apartament")]
LIQ_RANKING_FII = 500_000
# Fundos do mesmo robô: FIIs, Fiagros e FI-Infra (campo "classe" em fiis.json.gz; sem o campo, é FII)
CLASSES = {"fii": {"base": "/fiis/", "sigla": "FII", "plural": "FIIs", "fonte": "informe mensal"},
           "fiagro": {"base": "/fiagros/", "sigla": "Fiagro", "plural": "Fiagros", "fonte": "informe mensal do Fiagro"},
           "infra": {"base": "/fi-infra/", "sigla": "FI-Infra", "plural": "FI-Infra", "fonte": "informe diário"}}


def classe_de(B, c) -> str:
    return (B.fii.get(c) or {}).get("classe") or "fii"


def url_tk(B, tk) -> str:
    return CLASSES[classe_de(B, B.fii_tk.get(tk))]["base"] + tk.lower() + "/"


def r_(v, c=4):
    return None if v is None else round(v, c)


# ---------------------------------------------------------------- dados do fundo
def mensal(B, c):
    f = B.fii[c]
    cols = f.get("colunas") or B.fii_cols
    out = []
    for mes, lin in sorted(f.get("mensal", {}).items()):
        d = dict(zip(cols, lin))
        dy = d.get("dy_mes")
        if dy is not None and dy > 0.25:   # alguns administradores informam em %, não em fração
            d["dy_mes"] = dy / 100
        out.append((mes, d))
    return out


def ultimo(B, c, campo="vp_cota", ate=None):
    """Último mês com o campo preenchido (até a data `ate`, contando que o informe sai ~45 dias depois do mês)."""
    lim = None
    if ate and classe_de(B, c) != "infra":   # FI-Infra: informe diário, sem a defasagem do mensal
        lim = (dt.date.fromisoformat(ate) - dt.timedelta(days=45)).isoformat()[:7]
    for mes, d in reversed(mensal(B, c)):
        if lim and mes > lim:
            continue
        if d.get(campo) not in (None, 0):
            return mes, d
    return None, None


def tipo_fundo(B, c):
    """Tijolo, papel, fundo de fundos ou híbrido, pela composição do ativo no último informe mensal."""
    if classe_de(B, c) != "fii":
        return CLASSES[classe_de(B, c)]["sigla"]
    corr = B.fii_corr.get((B.fii[c].get("tickers") or [""])[0], {})
    if corr.get("tipo"):
        return corr["tipo"]
    _, d = ultimo(B, c, "investido")
    if not d:
        return "Não informado"
    im, cri, lci, fii = (d.get(k) or 0 for k in ("imoveis", "cri", "lci", "fii"))
    tri = (B.fii[c].get("trimestral") or {}).get("ativos") or {}
    soc = sum(v for k, v in tri.items() if "Socied" in k)   # imóveis em sociedades (SPEs) contam como tijolo
    base = im + cri + lci + fii + soc
    if base <= 0:
        return "Não informado"
    if (im + soc) / base >= 0.6:
        return "Tijolo"
    if (cri + lci) / base >= 0.6:
        return "Papel"
    if fii / base >= 0.6:
        return "Fundo de fundos"
    return "Híbrido"


def segmento(B, c):
    f = B.fii[c]
    tk = (f.get("tickers") or [""])[0]
    corr = B.fii_corr.get(tk, {})
    if corr.get("segmento"):
        return corr["segmento"]
    if classe_de(B, c) != "fii":
        return f.get("segmento") or "Outros"
    seg = (f.get("segmento") or "").strip()
    tp = tipo_fundo(B, c)
    if seg.lower() not in GENERICOS and tp not in ("Papel", "Fundo de fundos"):
        return seg
    if tp == "Papel":
        return "Recebíveis (CRI)"
    if tp == "Fundo de fundos":
        return "Fundo de fundos"
    pesos = {}
    for i in (f.get("trimestral") or {}).get("imoveis", []):
        for nome, rx in PALAVRAS:
            if re.search(rx, (i.get("nome") or "").lower()):
                pesos[nome] = pesos.get(nome, 0) + (i.get("receitas") or 0.01)
                break
    if pesos:
        return max(pesos, key=pesos.get)
    return "Híbrido" if tp == "Híbrido" else "Diversificado"


def fator(B, tk, d):
    """Multiplicador para trazer valores por cota da data d para a base de cotas de hoje (desdobramentos/grupamentos)."""
    m = 1.0
    for dd, f in B.ajustes.get(tk) or []:
        if d <= dd:
            m *= f
    return m


def rendimentos(B, tk):
    """{AAAA-MM (mês da data-com): (R$ por cota na base de hoje, True)}. Fonte: avisos estruturados de "Rendimentos e Amortizações"
    que o fundo entrega ao Fundos.NET (B3), desde ~2016; meses que faltarem lá vêm da lista de proventos da B3 (últimos ~12 meses)."""
    c = B.fii_tk[tk]
    isin = (B.ativos.get(tk) or {}).get("isin")
    f = B.fii_rend.get(c) or {}
    docs = f.get("docs") or {}
    vale = {}   # (tipo, data-com) -> (id do aviso, valor): um aviso retificado vale o mais recente
    for i in f.get("ativos") or []:
        for it_isin, it_tk, tipo, com, pag, v in docs.get(str(i)) or []:
            if tipo != "RENDIMENTO" or not (it_isin == isin or (it_tk or "").strip() == tk):
                continue
            k = (tipo, com)
            if k not in vale or i > vale[k][0]:
                vale[k] = (i, v)
    out = {}
    for (_, com), (_, v) in vale.items():
        k = com[:7]
        out[k] = (out.get(k, (0.0,))[0] + v * fator(B, tk, com), True)
    b3 = {}
    for x in B.proventos(tk):
        if str(x.get("tipo", "")).upper().startswith(("AMORT", "REST")):
            continue
        k = x["com"][:7]
        b3[k] = b3.get(k, 0.0) + x["valor"] * fator(B, tk, x["com"])
    for k, v in b3.items():
        if k not in out:
            out[k] = (v, True)
    return dict(sorted(out.items()))


def janela12(rend: dict, d: str) -> list:
    """Os 12 meses que terminam no mês desta data, ou no anterior se este ainda não teve data-com."""
    fim = d[:7]
    if fim not in rend:
        y, m = int(fim[:4]), int(fim[5:7]) - 1
        fim = f"{y - (m == 0)}-{(m or 12):02d}"
    y, m = int(fim[:4]), int(fim[5:7])
    return [f"{y - (m - k <= 0)}-{((m - k - 1) % 12) + 1:02d}" for k in range(12)]


def dy12(B, tk, d=None, rend=None):
    d = d or B.ult_pregao
    rend = rendimentos(B, tk) if rend is None else rend
    tot = sum(rend[k][0] for k in janela12(rend, d) if k in rend)
    p = dict(B.serie_ajustada(tk)).get(d) or B.preco_em(tk, d) * fator(B, tk, d)
    return (tot, tot / p * 100) if p and tot else (tot, None)


def historico(B, tk, anos=10):
    """[(data, P/VP, DY 12m, valor patrimonial por cota na base de hoje)] no último pregão de cada mês."""
    c = B.fii_tk[tk]
    sa = B.serie_ajustada(tk)
    rend = rendimentos(B, tk)
    lim = (dt.date.fromisoformat(B.ult_pregao) - dt.timedelta(days=365 * anos)).isoformat()
    ult_mes = {}
    for d, p in sa:
        if d >= lim:
            ult_mes[d[:7]] = (d, p)
    ult_mes[B.ult_pregao[:7]] = (B.ult_pregao, sa[-1][1]) if sa else None
    out = []
    for k in sorted(ult_mes):
        if not ult_mes[k]:
            continue
        d, p = ult_mes[k]
        mes_vp, m = ultimo(B, c, "vp_cota", d)
        vp = m["vp_cota"] * fator(B, tk, f"{mes_vp}-28") if m else None   # base de cotas do mês do informe
        pvp = p / vp if vp else None
        tot = sum(rend[kk][0] for kk in janela12(rend, d) if kk in rend)
        out.append((d, pvp, tot / p * 100 if p and tot else None, vp))
    return out


_CACHE = {}


def resumo(B, tk):
    """Os números da página, da lista, do filtro e dos rankings."""
    if tk in _CACHE:
        return _CACHE[tk]
    c = B.fii_tk[tk]
    f = B.fii[c]
    s = B.serie(tk)
    preco = s[-1][4] if s else None
    rend = rendimentos(B, tk)
    tot12, dy = dy12(B, tk, rend=rend)
    mes_vp, m = ultimo(B, c, "vp_cota", B.ult_pregao)
    vp = m["vp_cota"] if m else None
    _, ml = ultimo(B, c, "pl")
    _, mc = ultimo(B, c, "cotistas")
    pv = [x for x in B.proventos(tk) if not str(x.get("tipo", "")).upper().startswith(("AMORT", "REST"))]
    ult = pv[0] if pv else None
    txa = sum((d.get("tx_adm") or 0) for _, d in mensal(B, c)[-12:]) * 100 if mensal(B, c) else None
    imv = (f.get("trimestral") or {}).get("imoveis") or []
    rec = sum(i.get("receitas") or 0 for i in imv)
    vac = (sum((i.get("vacancia") or 0) * (i.get("receitas") or 0) for i in imv) / rec * 100) if rec > 0 else None
    if vac is not None and vac > 100:
        vac = None
    meses_pagos = sum(1 for k in janela12(rend, B.ult_pregao) if rend.get(k, (0,))[0] > 0)
    liq = sum(l[5] for l in s[-21:]) / min(len(s), 21) if s else None
    hist = historico(B, tk)
    pvp = preco / vp if preco and vp else None
    cot_ant = None
    for mes, d in mensal(B, c):
        if mes <= (dt.date.fromisoformat(B.ult_pregao) - dt.timedelta(days=365 + 45)).isoformat()[:7] and d.get("cotistas"):
            cot_ant = d["cotistas"]
    x = {"tk": tk, "cnpj": c, "nome": curto(f["nome"]) if classe_de(B, c) == "fii" else (B.fii_corr.get(tk, {}).get("nome") or curto_outros(f["nome"], classe_de(B, c), f.get("segmento") or "")), "nome_completo": f["nome"], "tipo": tipo_fundo(B, c), "segmento": segmento(B, c),
         "preco": preco, "dy": dy, "tot12": tot12, "vp": vp, "mes_vp": mes_vp, "pvp": pvp, "pl": ml.get("pl") if ml else None,
         "cotistas": mc.get("cotistas") if mc else None, "cotistas_ant": cot_ant, "ult": ult, "txa": txa if txa else None, "vac": vac,
         "meses_pagos": meses_pagos, "liq": liq, "hist": hist, "rend": rend, "ifix": B.ifix.get(tk)}
    x["dym"] = (ult["valor"] / preco * 100) if ult and preco else None
    x["pvp_p"], x["pvp_m"] = gs.posicao_historica(pvp, [h[1] for h in hist], 0.05, 10)
    x["dy_p"], x["dy_m"] = gs.posicao_historica(dy, [h[2] for h in hist if h[2]], 0, 40)
    vps = [h for h in hist if h[3]]
    x["vp5"] = ((vps[-1][3] / next(h[3] for h in vps if h[0] >= (dt.date.fromisoformat(B.ult_pregao) - dt.timedelta(days=5 * 365)).isoformat()) - 1) * 100
                if vps and vps[0][0] <= (dt.date.fromisoformat(B.ult_pregao) - dt.timedelta(days=5 * 365 - 40)).isoformat() else None)
    x["cot12"] = ((x["cotistas"] / cot_ant - 1) * 100) if x["cotistas"] and cot_ant else None
    _CACHE[tk] = x
    return x


def curto_outros(nome: str, cl: str, seg: str = "") -> str:
    """Nome curto de Fiagro e FI-Infra: corta no primeiro "FI", "FIC", "Fundo", "Fiagro"... (ex.: "Sparta Infra FI em Cotas..." -> "Sparta Infra")."""
    n = re.sub(r"^(CLASSE \w+ DE COTAS (DO|DA|DE) |FUNDO DE INVESTIMENTO )", "", (nome or "").upper().strip())
    n = re.split(r"\s+-\s+|-FUNDO\b|\s(FI|FIF|FIC|FC|CIC|FUNDO|FDO|FIAGRO|FI-INFRA|FIAGRO-IMOBILI[ÁA]RIO|FIAGRO-DIREITOS|RESPONSABILIDADE|RESP|LTDA|R\.)\b", n)[0].strip(" -")
    n = re.sub(r"(\s(DO|DA|DE|DOS|DAS))+$", "", re.sub(r"(\s\w{1,2}\.)+$", "", n))   # abreviações soltas no fim ("CAPITANIA AGRO S.", "RECEBÍVEIS DO A.")
    if not n or n.startswith("FIAGRO"):
        n = re.sub(r"\bFIAGRO\b", "", (nome or "").upper()).strip(" -")[:30]
    t = n.title()
    for a, b in ((" De ", " de "), (" Do ", " do "), (" Da ", " da "), (" E ", " e "), ("Btg", "BTG"), ("Cdi", "CDI"), ("Ii", "II"), ("Usd", "USD"), ("Xp ", "XP "), ("Jgp", "JGP"), ("Brb", "BRB"), ("Fg ", "FG "), (" Cra", " CRA"), ("Az ", "AZ ")):
        t = t.replace(a, b)
    if len(t.split()) == 1:   # só o nome da gestora: completa com o tipo
        t += " Infra" + (" CDI" if "CDI" in seg else "") if cl == "infra" else " Agro"
    return t


def curto(nome: str) -> str:
    """Nome sem "Fundo de Investimento Imobiliário", "FII" e "Responsabilidade Limitada"."""
    n = (nome or "").upper()
    n = re.sub(r"\b(FUNDO DE INVESTIMENTO IMOBILI[ÁA]RIO|FUNDO DE INVESTIMENTO IMOB\.?|FDO\.? INV\.? IMOB\.?|FI IMOBILI[ÁA]RIO|FUNDO DE INVESTIMENTO|FII)\b", " ", n)
    n = re.sub(r"\b(RESPONSABILIDADE LIMITADA|RESP\.? LIMITADA|RESP\.? LTDA|RL)\b\.?", " ", n)
    n = re.sub(r"\s+", " ", n).strip(" -–")
    if len(n) < 3:
        return nome
    t = n.title()
    for a, b in ((" De ", " de "), (" Do ", " do "), (" Da ", " da "), (" Dos ", " dos "), (" Das ", " das "), (" E ", " e "), ("Ii", "II"), ("Iii", "III")):
        t = t.replace(a, b)
    return t


def fiis_com_pagina(B, classe="fii") -> list:
    lim = (dt.date.fromisoformat(B.ult_pregao) - dt.timedelta(days=30)).isoformat()
    return sorted(tk for tk in B.fii_tk if classe_de(B, B.fii_tk[tk]) == classe and B.serie(tk) and B.serie(tk)[-1][0] >= lim)


# ---------------------------------------------------------------- pedaços da página
def mapa(imoveis) -> str:
    """Mapa das cidades dos imóveis. Se os imóveis ficam numa região só, o mapa aproxima nela."""
    base = le_json(DADOS / "manuais" / "brasil_ufs.json", {}) or {}
    if not base:
        return ""
    pj = base["proj"]
    por = {}
    for i in imoveis:
        if i.get("lat") is None:
            continue
        k = (i["cidade"], i["uf"])
        x = por.setdefault(k, {"lat": i["lat"], "lon": i["lon"], "n": 0, "rec": 0.0, "im": []})
        x["n"] += 1
        x["rec"] += i.get("receitas") or 0
        x["im"].append(i)
    if not por:
        return ""
    tot = sum(v["rec"] for v in por.values())
    pts = []
    for (cid, uf), v in por.items():
        x = (v["lon"] * pj["k"] - pj["x0"]) * pj["esc"]
        y = (-v["lat"] - pj["y0"]) * pj["esc"]
        peso = v["rec"] / tot if tot else v["n"] / sum(w["n"] for w in por.values())
        pts.append((peso, cid, uf, x, y, v))
    pts.sort(key=lambda p: -p[0])
    # enquadramento: todos os pontos com folga; no mínimo 200 px de lado (no Brasil inteiro, 600)
    xs, ys = [p[3] for p in pts], [p[4] for p in pts]
    lado = max(max(xs) - min(xs), max(ys) - min(ys), 200) * 1.25
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    lado = min(lado, max(pj["w"], pj["h"]))
    vx = min(max(cx - lado / 2, 0), pj["w"] - lado) if lado < pj["w"] else (pj["w"] - lado) / 2
    vy = min(max(cy - lado / 2, 0), pj["h"] - lado) if lado < pj["h"] else (pj["h"] - lado) / 2
    z = lado / 600   # escala: raios e letras acompanham o zoom
    ufs = {p[2] for p in pts}
    paths = "".join(f'<path d="{d}" class="{"uf on" if u in ufs else "uf"}"/>' for u, d in base["ufs"].items())
    bolas, nomes, postos = "", "", []
    fonte = 19 * z
    for n, (peso, cid, uf, x, y, v) in enumerate(pts):
        r = (8 + 26 * math.sqrt(peso)) * z
        info = f'{v["n"]} imóve{"l" if v["n"] == 1 else "is"}' + (f", {nf(peso * 100, 0)}% da receita" if tot else "")
        bolas = (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" class="pt" data-c="{n}" tabindex="0" role="button">'
                 f'<title>{esc(cid)}/{uf}: {info}</title></circle>') + bolas
        # nome das maiores cidades, sem encavalar: pula se já houver um nome perto
        lx, ly = x + r + 4 * z, y + fonte * 0.35
        larg = len(cid) * fonte * 0.55
        if n < 6 and all(abs(ly - py) > fonte * 1.1 or lx > px + pl or lx + larg < px for px, py, pl in postos):
            if lx + larg > vx + lado:   # perto da borda direita: o nome vai à esquerda do ponto
                lx = x - r - 4 * z - larg
            postos.append((lx, ly, larg))
            nomes += f'<text x="{lx:.1f}" y="{ly:.1f}" font-size="{fonte:.1f}" class="rot">{esc(cid)}</text>'
    svg = (f'<svg class="mapa" viewBox="{vx:.0f} {vy:.0f} {lado:.0f} {lado:.0f}" role="img" aria-label="Mapa das cidades dos imóveis" '
           f'style="--z:{z:.3f}">{paths}{bolas}{nomes}</svg>')
    lista = "".join(f'<li><button type="button" data-c="{n}"><span class="bol" style="width:{8 + 14 * math.sqrt(p[0]):.0f}px;height:{8 + 14 * math.sqrt(p[0]):.0f}px"></span>'
                    f'<span>{esc(p[1])}/{p[2]}</span><b>{nf(p[0] * 100, 0) + "%" if tot else str(p[5]["n"])}</b></button></li>' for n, p in enumerate(pts[:8]))
    mais = f'<li class="sm">e mais {len(pts) - 8} cidades no mapa</li>' if len(pts) > 8 else ""
    # o que aparece ao tocar numa bolinha: até 6 imóveis da cidade, com área, vacância, parte da receita e setor dos inquilinos
    dados = []
    for peso, cid, uf, x, y, v in pts:
        ims = sorted(v["im"], key=lambda i: -(i.get("receitas") or 0))
        dados.append({"c": f"{cid}/{uf}", "n": v["n"], "p": round(peso * 100) if tot else None,
                      "i": [{"n": i.get("nome") or "Imóvel sem nome", "a": i.get("area"), "v": i.get("vacancia"), "r": i.get("receitas"),
                             "s": i.get("setores") or [], "o": obs_util(i.get("obs"))} for i in ims[:6]]})
    js = json.dumps(dados, ensure_ascii=False, separators=(",", ":"))
    return (f'<div class="mapa-box" data-imoveis="{esc(js)}">{svg}<div><div class="mapa-info" aria-live="polite">'
            f'<p class="sm">Toque numa bolinha (ou numa cidade da lista) para ver os imóveis daquela cidade.</p></div>'
            f'<ul class="mapa-leg"><li class="sm"><strong>Cidades</strong>{" (parte da receita dos imóveis)" if tot else " (imóveis)"}</li>'
            f'{lista}{mais}</ul></div></div>' + MAPA_JS)


def obs_util(t: str | None) -> str:
    """Observação do imóvel só quando diz algo (muitos administradores escrevem "-", "N/A" ou "Direito de propriedade")."""
    t = (t or "").strip()
    if len(t) < 25 or re.match(r"^(direito de (propriedade|superf[ií]cie)|n/?a|n[ãa]o se aplica|-)\b", t, re.I) and len(t) < 40:
        return ""
    return t


MAPA_JS = """<script>(function(){var bs=document.querySelectorAll('.mapa-box');bs.forEach(function(b){
var d=JSON.parse(b.getAttribute('data-imoveis')),box=b.querySelector('.mapa-info');
function nf(v,c){return v.toLocaleString('pt-BR',{minimumFractionDigits:c,maximumFractionDigits:c});}
function e(t){var x=document.createElement('div');x.textContent=t;return x.innerHTML;}
function mostra(k){var c=d[k];if(!c)return;var h='<h3>'+e(c.c)+'</h3><p class="sm">'+c.n+(c.n==1?' imóvel':' imóveis')+(c.p!=null?' · '+c.p+'% da receita dos imóveis':'')+'</p><ul class="im-lista">';
c.i.forEach(function(i){var a=[];if(i.a)a.push(nf(i.a,0)+' m²');if(i.v!=null)a.push('vacância '+nf(i.v*100,1)+'%');if(i.r)a.push(nf(i.r*100,1)+'% da receita do fundo');
h+='<li><strong>'+e(i.n)+'</strong>'+(a.length?'<br><span class="sm">'+a.join(' · ')+'</span>':'');
if(i.s.length)h+='<br><span class="sm">Inquilinos: '+i.s.map(function(s){return e(s[0])+(s[1]?' '+nf(s[1]*100,0)+'%':'');}).join(', ')+'</span>';
if(i.o)h+='<br><span class="sm obs">'+e(i.o)+'</span>';h+='</li>';});
if(c.n>c.i.length)h+='<li class="sm">e mais '+(c.n-c.i.length)+' imóveis nesta cidade</li>';box.innerHTML=h+'</ul>';
b.querySelectorAll('.pt').forEach(function(p){p.classList.toggle('sel',p.getAttribute('data-c')==k);});}
b.addEventListener('click',function(ev){var t=ev.target.closest('[data-c]');if(t)mostra(t.getAttribute('data-c'));});
b.addEventListener('keydown',function(ev){if(ev.key==='Enter'&&ev.target.getAttribute('data-c'))mostra(ev.target.getAttribute('data-c'));});
});})();</script>"""


def bloco_imoveis(B, x) -> str:
    f = B.fii[x["cnpj"]]
    t = f.get("trimestral") or {}
    imv = t.get("imoveis") or []
    if not imv:
        return ""
    data = t.get("data", "")
    por_uf = {}
    for i in imv:
        if i.get("uf"):
            por_uf[i["uf"]] = por_uf.get(i["uf"], 0) + (i.get("receitas") or 0)
    tot = sum(por_uf.values())
    ufs = " · ".join(f"{u} {nf(v / tot * 100, 0)}%" for u, v in sorted(por_uf.items(), key=lambda kv: -kv[1])) if tot else ""
    inq = {k: v for k, v in (t.get("inquilinos") or {}).items() if v and k not in ("-", "0")}
    tot_i = sum(inq.values())
    barras = ""
    if tot_i:
        for k, v in sorted(inq.items(), key=lambda kv: -kv[1])[:10]:
            p = v / tot_i * 100
            barras += f'<div class="barra-l"><span>{esc(k)}</span><i style="width:{max(p, 1):.0f}%"></i><b>{nf(p, 0)}%</b></div>'
    sem = sum(1 for i in imv if not i.get("cidade"))
    return (f'<section class="cd"><h2>Imóveis</h2><p class="sm">{len(imv)} imóve{"l" if len(imv) == 1 else "is"} no informe trimestral de {data_br(data)}. '
            f'O ponto fica no centro da cidade e cresce com a parte da receita.'
            f'{f" {sem} sem cidade identificada no endereço informado." if sem else ""}</p>'
            f'{mapa(imv)}{f"<p class=sm>Receita por estado: {ufs}</p>" if ufs else ""}'
            f'{"<h3>Setor dos inquilinos</h3><p class=sm>Parte da receita do fundo, pelo setor informado de cada inquilino.</p>" + barras if barras else ""}'
            f'<p class="sm">Dados como o administrador informou à CVM. O informe traz o setor de cada inquilino, não o nome; '
            f'quando o administrador cita o locatário, ele aparece nas observações do imóvel.</p></section>')


def bloco_papel(B, x) -> str:
    t = (B.fii[x["cnpj"]].get("trimestral") or {})
    at = {k: v for k, v in (t.get("ativos") or {}).items() if v and v > 0}
    _, d = ultimo(B, x["cnpj"], "investido")
    comp = {}
    if d:
        rural = classe_de(B, x["cnpj"]) == "fiagro"
        for k, n in (("imoveis", "Imóveis rurais" if rural else "Imóveis"), ("cri", "CRI e CRA"), ("lci", "LCI e LCA"), ("fii", "Cotas de outros FIIs"), ("caixa", "Caixa e renda fixa")):
            if d.get(k):
                comp[n] = d[k]
        soc = sum(v for k, v in at.items() if "Socied" in k)
        if soc:
            comp["Imóveis em sociedades (SPEs)"] = soc
    if classe_de(B, x["cnpj"]) == "fiagro" and d and d.get("investido"):   # no Fiagro, o resto do investido é crédito do agro (CRA e outros)
        resto = d["investido"] - sum(v for k, v in comp.items() if k != "Caixa e renda fixa")
        if resto > 0:
            comp["Crédito do agro e outros"] = resto
    tot = sum(comp.values())
    if not tot:
        return ""
    barras = ""
    for k, v in sorted(comp.items(), key=lambda kv: -kv[1]):
        p = v / tot * 100
        barras += f'<div class="barra-l"><span>{esc(k)}</span><i style="width:{max(p, 1):.0f}%"></i><b>{nf(p, 0)}%</b></div>'
    return (f'<section class="cd"><h2>Onde o dinheiro está</h2><p class="sm">Composição do ativo no informe mensal de {mes_br(ultimo(B, x["cnpj"], "investido")[0])}. '
            f'Valores contábeis informados à CVM.</p>{barras}</section>')


def mes_br(mes: str | None) -> str:
    return f"{MESES[int(mes[5:7]) - 1]}/{mes[:4]}" if mes else "–"


def bloco_resultado(B, x) -> str:
    res = (B.fii[x["cnpj"]].get("trimestral") or {}).get("resultado") or {}
    if not res:
        return ""
    meses = dict(mensal(B, x["cnpj"]))
    linhas = ""
    for fim in sorted(res)[-8:][::-1]:
        r = res[fim][0]
        # rendimentos do trimestre: soma de (rendimento por cota × cotas) nos 3 meses, pelo informe mensal
        y, m = int(fim[:4]), int(fim[5:7])
        dist = 0.0
        ok = True
        for k in range(3):
            mm = m - k
            yy = y if mm > 0 else y - 1
            mm = mm if mm > 0 else mm + 12
            d = meses.get(f"{yy}-{mm:02d}") or {}
            if d.get("dy_mes") is None or not d.get("pl"):
                ok = False
                break
            dist += d["dy_mes"] * d["pl"]
        tri = f"{(m - 1) // 3 + 1}º tri/{str(y)[2:]}"
        perc = dist / r * 100 if ok and r and r > 0 else None
        linhas += (f'<tr><td>{tri}</td><td>{brl_abrev(r) if r is not None else "–"}</td><td>{brl_abrev(dist) if ok else "–"}</td>'
                   f'<td>{pct(perc, 0) if perc is not None else "–"}</td></tr>')
    return (f'<section class="cd"><h2>Resultado e rendimentos</h2><p class="sm">Resultado financeiro líquido do trimestre (informe trimestral) contra o que o fundo distribuiu '
            f'(dividend yield do mês × patrimônio, informe mensal). Acima de 100% por muitos trimestres, o fundo distribui mais do que gera '
            f'(usando reservas ou venda de imóveis). Fundos podem distribuir no semestre e não em cada trimestre.</p>'
            f'<div class="tw"><table class="tb"><thead><tr><th>Trimestre</th><th>Resultado</th><th>Distribuído</th><th>% distribuído</th></tr></thead><tbody>{linhas}</tbody></table></div></section>')


CAT_DOC = [("RENDIMENTO", "rd", ("Rendimentos",)), ("RELATÓRIO", "rl", ("Relatório",)), ("FATO RELEVANTE", "fr", ("Fato Relevante",)),
           ("ASSEMBLEIA", "as", ("Assembleia",))]


def bloco_docs(B, x) -> str:
    docs = B.fii_docs.get(x["cnpj"]) or []
    if not docs:
        return ""
    itens, n = "", 0
    for ent, cat, tipo, ref, did in docs[:30]:
        cls, tag = "cm", "COMUNICADO"
        txt = f"{cat} {tipo}"
        for nome, c, chaves in CAT_DOC:
            if any(k in txt for k in chaves):
                cls, tag = c, nome
                break
        tit = tipo or cat
        if ref and ref != ent:
            tit += f" ({ref})"
        oculto = " hidden" if n >= 5 else ""
        n += 1
        itens += (f'<li data-cat="{cls}"{oculto}><span class="dt">{esc(ent)}</span><span class="tag {cls}">{esc(tag)}</span>'
                  f'<a class="tit" href="https://fnet.bmfbovespa.com.br/fnet/publico/exibirDocumento?id={did}" rel="nofollow noopener">{esc(tit)}</a></li>')
    return (f'<section class="cd"><div class="cab"><div><h2>Documentos</h2><p class="sm">Do Fundos.NET (B3), do mais recente ao mais antigo</p></div>'
            f'<div class="seg" role="group" aria-label="Filtrar documentos"><button type="button" class="on" data-filtro="">Todos</button>'
            f'<button type="button" data-filtro="rd">Rendimentos</button><button type="button" data-filtro="rl">Relatórios</button>'
            f'<button type="button" data-filtro="fr">Fatos relevantes</button></div></div><ul class="docs">{itens}</ul>'
            f'<button type="button" class="btn on mais" data-mais{"" if n > 5 else " hidden"}>Ver mais</button></section>')


def bloco_rendimentos(B, x) -> str:
    rend = x["rend"]
    if not rend:
        return ""
    hoje = B.ult_pregao
    ano_fim = int(hoje[:4])
    ini = max(ano_fim - 10, int(min(rend)[:4]))
    anos_l = list(range(ini, ano_fim + 1))
    r4 = lambda v: nf(v, 2) if v >= 0.1 or v == 0 else nf(v, 3)
    por_ano = {}
    for k, (v, _) in rend.items():
        por_ano[int(k[:4])] = por_ano.get(int(k[:4]), 0.0) + v
    it_ano = [(f"{a % 100:02d}" if len(anos_l) > 8 else str(a), por_ano.get(a, 0.0),
               f"{a}{' (até agora)' if a == ano_fim else ''}: R$ {nf(por_ano.get(a, 0.0), 2)} por cota") for a in anos_l]
    it_mes = []
    for a in anos_l:
        for mm in range(1, 13):
            if a == ano_fim and mm > int(hoje[5:7]):
                break
            if f"{a}-{mm:02d}" < min(rend):
                continue
            v, _ = rend.get(f"{a}-{mm:02d}", (0.0, True))
            rot = (f"{a % 100:02d}" if mm == 1 and (len(anos_l) <= 6 or a % 2 == 0) else "")
            it_mes.append((rot, v, f"{MESES[mm - 1]}/{a}: R$ {nf(v, 4)} por cota"))
    g_ano = gs.svg_barras(it_ano, f"Rendimentos por cota de {x['tk']} por ano", rot_y=r4, rot_barra=r4, titulo_y="R$ por cota", titulo_x="Ano")
    g_mes = gs.svg_barras(it_mes, f"Rendimentos por cota de {x['tk']} por mês", rot_y=r4, titulo_y="R$ por cota", titulo_x="Mês")
    pv = [p for p in B.proventos(x["tk"])][:12]
    tab = "".join(f'<tr><td>{esc(gs.tipo_prov(p["tipo"]))}</td><td>{data_br(p["com"])}</td><td>{data_br(p["pag"]) or "–"}</td><td>{nf(p["valor"], 4)}</td>'
                  f'<td>{pct(p["valor"] / x["preco"] * 100, 2) if x["preco"] else "–"}</td></tr>' for p in pv)
    prim = min(rend, default=None)
    return (f'<section class="cd"><div class="cab"><h2>Rendimentos ao longo do tempo</h2><div class="seg" role="group" aria-label="Agrupar por">'
            f'<button type="button" class="on" data-per="ano">Ano</button><button type="button" data-per="mes">Mês</button></div></div>'
            f'<p class="sm">Em R$ por cota, pelo mês da data-com, ajustado por desdobramentos. Valores dos avisos de rendimento que o fundo entrega ao '
            f'Fundos.NET (B3){f", desde {mes_br(prim)}" if prim else ""}. Amortizações não entram.</p>'
            f'<div data-per-graf="ano">{g_ano}</div><div data-per-graf="mes" hidden>{g_mes}</div>'
            f'<p class="sm dica" data-dica>Toque numa barra para ver o valor.</p>'
            + (f'<h3>Últimos anúncios</h3><div class="tw"><table class="tb"><thead><tr><th>Tipo</th><th>Data-com</th><th>Pagamento</th><th>R$/cota</th><th>% do preço de hoje</th></tr></thead>'
               f'<tbody>{tab}</tbody></table></div>' if tab else "") + '</section>')


def calculadora(x) -> str:
    rend = [v for k, (v, _) in list(x["rend"].items())[-12:]]
    if not rend or not x["preco"]:
        return ""
    media = sum(rend) / 12
    if media <= 0:
        return ""
    alvo = 1000
    cotas = math.ceil(alvo / media)
    return (f'<section class="cd calc" id="calc-renda" data-rend="{media:.6f}" data-preco="{x["preco"]:.4f}"><h2>Quantas cotas para ter uma renda por mês?</h2>'
            f'<p class="sm">Conta com a média dos rendimentos dos últimos 12 meses (<strong>R$ {nf(media, 4)} por cota por mês</strong>) e o preço de hoje. '
            f'Rendimento passado não garante o futuro: muda com aluguel, vacância, juros e com o próprio fundo.</p>'
            f'<label>Renda mensal desejada (R$)<input id="renda-alvo" type="text" inputmode="decimal" value="{alvo}"></label>'
            f'<p class="calc-res">Cotas: <strong id="renda-cotas">{nf(cotas, 0)}</strong> · investimento: <strong id="renda-valor">{brl(cotas * x["preco"])}</strong></p>'
            '<script>(function(){var s=document.getElementById("calc-renda"),i=document.getElementById("renda-alvo");'
            'var r=+s.dataset.rend,p=+s.dataset.preco;function f(v,c){return v.toLocaleString("pt-BR",{minimumFractionDigits:c,maximumFractionDigits:c});}'
            'i.addEventListener("input",function(){var t=i.value.replace(/\\./g,"").replace(",",".");var a=parseFloat(t);if(!(a>0)){return;}'
            'var n=Math.ceil(a/r);document.getElementById("renda-cotas").textContent=f(n,0);document.getElementById("renda-valor").textContent="R$ "+f(n*p,2);});})();</script>'
            '</section>')


# ---------------------------------------------------------------- página do FII
def pg_fii(B, tk: str) -> str:
    x = resumo(B, tk)
    c = x["cnpj"]
    f = B.fii[c]
    cl = classe_de(B, c)
    K = CLASSES[cl]
    s = B.serie_ajustada(tk)
    hoje_var = (s[-1][1] / s[-2][1] - 1) * 100 if len(s) >= 2 and s[-2][1] else None
    ult = x["ult"]
    ifix = ""
    if x["ifix"]:
        ordem = sorted(B.ifix, key=lambda t: -B.ifix[t])
        ifix = (f'<p class="ibov-linha">Peso no IFIX: <strong>{pct(x["ifix"], 2)}</strong> ({ordem.index(tk) + 1}º de {len(B.ifix)}) · '
                f'<a href="/fiis/ifix/">ver a carteira do IFIX</a></p>')
    ultl = (f'<p class="ibov-linha">Último rendimento: <strong>R$ {nf(ult["valor"], 4)} por cota</strong> · data-com {data_br(ult["com"])}'
            f'{" · pagamento " + data_br(ult["pag"]) if ult.get("pag") else ""} · {pct(x["dym"], 2)} do preço de hoje</p>') if ult else ""
    hero = f"""<section class="cd hero"><div>
<p class="eyebrow">{K['sigla']}{' · ' + esc(x['tipo']) if cl == 'fii' else ''} · {esc(x['segmento'])}</p>
<h1>{esc(tk)} <span>{esc(x['nome'])}</span></h1>
<div class="preco"><strong>{brl(x['preco']) if x['preco'] else '–'}</strong>{f'<span class="{"up" if hoje_var > 0 else "dn"}">{"▲" if hoje_var > 0 else "▼"} {pct(abs(hoje_var), 1)} no dia</span>' if hoje_var else ''}</div>
<div class="chips">{chip(var_pct(s, 30), 'mês')}{chip(var_pct(s, 365), '12 meses')}<span class="chip">fechamento de {data_br(B.ult_pregao)}</span></div>
{ultl}{ifix}
</div><div class="acoes-btn"><button type="button" class="btn" data-carteira="{esc(tk)}">+ Minha carteira</button></div></section>"""

    if cl == "fii":
        ficha = [("Nome", esc(f["nome"])), ("CNPJ", esc(c)), ("Tipo", esc(x["tipo"]) + ' <span class="sm">(pela composição do ativo)</span>'),
                 ("Segmento", esc(x["segmento"])), ("Gestão", esc(f.get("gestao") or "–")), ("Administrador", esc((f.get("admin") or "–").title())),
                 ("Público-alvo", esc((f.get("publico") or "–").capitalize())), ("Início", data_br(f.get("inicio") or "")), ("Prazo", esc(f.get("prazo") or "–"))]
    else:
        ficha = [("Nome", esc(f["nome"])), ("CNPJ", esc(c)), ("Tipo", K["sigla"]), ("Segmento", esc(x["segmento"])),
                 ("Gestor", esc((f.get("gestor") or "–").title())), ("Administrador", esc((f.get("admin") or "–").title())),
                 ("Público-alvo", esc((f.get("publico") or "–").capitalize())), ("Início", data_br(f.get("inicio") or ""))]
        if f.get("indicador"):
            ficha.append(("Referência de desempenho", esc(f["indicador"])))
    if f.get("site"):
        site = f["site"] if f["site"].startswith("http") else "https://" + f["site"]
        ficha.append(("Site do administrador", f'<a href="{esc(site)}" rel="nofollow noopener">{esc(site.split("//")[-1].rstrip("/"))}</a>'))
    nota_sobre = {"fii": "Cadastro do informe mensal à CVM. Tipo: tijolo quando 60% ou mais do que o fundo investiu está em imóveis; papel, em CRI e LCI; "
                         "fundo de fundos, em cotas de outros FIIs; híbrido nos demais casos.",
                  "fiagro": "Cadastro do informe mensal do Fiagro à CVM. Segmento: terras agrícolas quando metade ou mais do investido está em imóveis rurais; "
                            "crédito do agro (CRA e outros títulos) nos demais casos.",
                  "infra": "Cadastro de fundos da CVM. FI-Infra (Lei 12.431) investe em debêntures incentivadas de projetos de infraestrutura; "
                           "o segmento diz se a carteira acompanha o CDI ou a inflação (IPCA)."}[cl]
    sobre = (f'<details class="cd sobre"><summary><h2>Sobre o fundo</h2><span class="sm">cadastro, gestão e administrador</span></summary>'
             f'<dl class="ficha">{"".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in ficha)}</dl>'
             f'<p class="sm">{nota_sobre}</p></details>')

    graf = (f'<section class="cd"><div class="cab"><h2>Cotação</h2>{gs.seletor_periodo()}</div>'
            f'<p class="sm">Fechamento na B3, ajustado por desdobramentos e grupamentos (rendimentos não).</p>'
            f'{gs.graficos_periodo(s, f"Cotação de {tk}", "Preço (R$ por cota)")}</section>') if s else ""
    it = [("DY 12 meses", pct(x["dy"])), ("P/VP", mult(x["pvp"], 2)), ("Valor patrimonial por cota", brl(x["vp"]) if x["vp"] else "–"),
          ("Rendimento nos últimos 12 meses", brl(x["tot12"], 2) if x["tot12"] else "–"), ("Patrimônio líquido", brl_abrev(x["pl"]) if x["pl"] else "–"),
          ("Cotistas", nf(x["cotistas"], 0) if x["cotistas"] else "–"), ("Liquidez diária", brl_abrev(x["liq"]) if x["liq"] else "–"),
          ("Taxa de administração (12m)" if cl == "fii" else "Taxas de administração e gestão (12m)", pct(x["txa"], 2) + " do PL" if x["txa"] else "–")]
    if cl == "infra":
        it = [i for i in it if not i[0].startswith("Taxa")]
    if x["tipo"] == "Tijolo" and x["vac"] is not None:
        it.append(("Vacância (ponderada pela receita)", pct(x["vac"], 1)))
    it.append(("Meses com rendimento (12m)", f'{x["meses_pagos"]} de 12'))
    tiles = "".join(f'<div class="ind"><p>{n}</p><strong>{v}</strong></div>' for n, v in it)
    hist = x["hist"]
    termos = (gs.termometro(x["pvp"], hist, "P/VP", fmt=lambda v: mult(v, 2), lo=0.05, hi=10, chave=1)
              + gs.termometro(x["dy"], [h for h in hist if h[2]], "Dividend yield (12m)", fmt=pct, lo=0, hi=40, alto_bom=True, chave=2))
    indic = (f'<section class="cd"><h2>Indicadores</h2><p class="sm">Preço de {data_br(B.ult_pregao)}; patrimônio e cotas do {K["fonte"]} de {mes_br(x["mes_vp"])}'
             f'{" (fim do mês)" if cl == "infra" else ""}; rendimentos da B3 (amortizações não entram no DY).'
             f'{" Taxa de administração: despesa com a taxa nos últimos 12 informes ÷ patrimônio." if cl != "infra" else ""}</p>'
             f'<div class="inds">{tiles}</div>'
             + (f'<h3 class="termo-tit">Termômetros: hoje contra a história do próprio fundo</h3><p class="sm">Cada barra vai do menor ao maior valor mensal '
                f'{"dos últimos 10 anos" if cl == "fii" else "desde o primeiro informe com dados"}; o traço é hoje. Não diz se o fundo está barato ou caro.</p>{termos}' if termos else "") + '</section>')

    hg = ""
    pts_pvp = [(h[0], h[1]) for h in hist if h[1]]
    pts_vp = [(h[0], h[3]) for h in hist if h[3]]
    if len(pts_pvp) >= 12:
        g1 = gs.svg_linha(pts_pvp, f"P/VP mensal de {tk}", cor="#1d4e89", rot_y=lambda v: nf(v, 2), media=True, titulo_y="P/VP (vezes)")
        g2 = gs.svg_linha(pts_vp, f"Valor patrimonial por cota de {tk}", rot_y=lambda v: nf(v, 0), titulo_y="R$ por cota")
        hg = (f'<div class="g2"><section class="cd"><h2>P/VP ao longo do tempo</h2><p class="sm">Último pregão de cada mês ÷ valor patrimonial por cota conhecido na data. '
              f'Tracejado: média do período.</p>{g1}</section><section class="cd"><h2>Valor patrimonial por cota</h2><p class="sm">Do informe mensal, ajustado por desdobramentos. '
              f'Subindo: o fundo criou valor (reavaliação, venda com lucro); caindo: perdeu valor ou emitiu cotas abaixo do patrimônio.</p>{g2}</section></div>')
    cot = [(f"{m}-28", d["cotistas"] / 1000) for m, d in mensal(B, c) if d.get("cotistas")]
    gcot = ""
    if len(cot) >= 12:
        gcot = (f'<section class="cd"><h2>Cotistas</h2><p class="sm">Número de cotistas informado à CVM todo mês.'
                f'{f" Em 12 meses: {pct(x["cot12"], 1, True)}." if x["cot12"] is not None else ""}</p>'
                f'{gs.svg_linha(cot, f"Cotistas de {tk}", cor="#1d4e89", rot_y=lambda v: nf(v, 0 if v >= 10 else 1), titulo_y="Cotistas (mil)")}</section>')
    papel = bloco_papel(B, x)
    meio = f'<div class="g2">{gcot}{papel}</div>' if gcot or papel else ""
    pares = pares_fii(B, x)
    corpo = (f'<p class="sm migalha"><a href="{K["base"]}">{K["plural"]}</a> › {esc(tk)}</p>{hero}{sobre}<div class="g2">{graf}{indic}</div>'
             f'{bloco_rendimentos(B, x)}{calculadora(x)}{hg}{bloco_alavancagem(B, x)}{meio}{bloco_resultado(B, x)}{bloco_imoveis(B, x)}{bloco_docs(B, x)}{pares}')
    if cl == "fii":
        desc = (f"{tk} ({x['nome']}): cotação, dividend yield, P/VP, rendimentos mês a mês, imóveis, cotistas e documentos. Dados da B3 e da CVM.")
        tit = f"{tk}: rendimentos, DY, P/VP e imóveis do {x['nome']}"
    else:
        desc = (f"{tk} ({x['nome']}), {K['sigla']}: cotação, dividend yield, P/VP, rendimentos mês a mês, patrimônio e cotistas. Dados da B3 e da CVM.")
        tit = f"{tk}: rendimentos, DY e P/VP do {K['sigla']} {x['nome']}"
    return gs.pagina(B, f"{K['base']}{tk.lower()}/", tit, desc, corpo, "/fiis/")


def svg_alavancagem(pts, tk, w=600, h=300):
    """Duas linhas no mesmo eixo (% do patrimônio, a partir de zero): passivo total e dívida (imóveis a prazo + CRI)."""
    PL, PR, PT, PB = 84, 14, 16, 58
    hi_v = max(max(t, d) for _, t, d in pts)
    lo, hi, marcas, casas = gs.escala_y(0, max(hi_v, 5), zero=True)
    n = len(pts)
    x = lambda i: PL + (w - PL - PR) * i / (n - 1)
    y = lambda v: PT + (h - PT - PB) * (1 - (v - lo) / (hi - lo))
    g = ""
    for v in marcas:
        g += f'<line x1="{PL}" y1="{y(v):.1f}" x2="{w - PR}" y2="{y(v):.1f}" stroke="#e3e9ef"/><text x="{PL - 8}" y="{y(v) + 5:.1f}" text-anchor="end">{nf(v, casas)}%</text>'
    ult = -99
    for i, rot in gs.marcas_x([d for d, _, _ in pts]):
        if x(i) - ult < 70 or x(i) > w - PR - 22:
            continue
        ult = x(i)
        g += f'<line x1="{x(i):.1f}" y1="{h - PB}" x2="{x(i):.1f}" y2="{h - PB + 5}" stroke="#c5d0da"/><text x="{x(i):.1f}" y="{h - PB + 25}" text-anchor="middle">{rot}</text>'
    g += gs.titulos_eixos(w, h, PL, PR, PT, PB, "% do patrimônio", "Mês")
    for k, cor, larg in ((1, "#8a99a8", 1.8), (2, "#b26b00", 2.4)):
        tr = "".join(("L" if i else "M") + f"{x(i):.1f} {y(p[k]):.1f}" for i, p in enumerate(pts))
        if k == 1:
            g += f'<path d="{tr}L{x(n - 1):.1f} {h - PB}L{PL} {h - PB}Z" fill="{cor}" opacity=".10"/>'
        g += f'<path d="{tr}" fill="none" stroke="{cor}" stroke-width="{larg}" stroke-linejoin="round"/><circle cx="{x(n - 1):.1f}" cy="{y(pts[-1][k]):.1f}" r="4" fill="{cor}"/>'
    return f'<svg class="graf" viewBox="0 0 {w} {h}" role="img" aria-label="Alavancagem de {esc(tk)}: passivo total e dívida em % do patrimônio, mês a mês">{g}</svg>'


def bloco_alavancagem(B, x) -> str:
    """Alavancagem mês a mês pelo informe mensal à CVM: passivo total e dívida (imóveis comprados a prazo + CRI emitido
    com os recebíveis do fundo), em % do patrimônio líquido."""
    if classe_de(B, x["cnpj"]) != "fii":
        return ""
    tk = x["tk"]
    ser = []
    for mes, d in mensal(B, x["cnpj"]):
        pl, pas = d.get("pl"), d.get("passivo")
        if pas is None or not pl or pl <= 0:
            continue
        div = (d.get("obr_imoveis") or 0) + (d.get("obr_securitizacao") or 0)
        t, dv = pas / pl * 100, div / pl * 100
        if t > 400 or dv > t + 0.5 or t < 0:   # informe com erro de preenchimento (unidade, sinal): fica fora
            continue
        ser.append((mes, t, dv, d))
    if len(ser) < 6:
        return ""
    mes, t, dv, d = ser[-1]
    pl = d["pl"]
    rend = d.get("rend_distribuir") or 0
    outros = max(d["passivo"] - (d.get("obr_imoveis") or 0) - (d.get("obr_securitizacao") or 0) - rend, 0)
    # há um ano: mediana dos 3 informes em volta (um mês com lançamento fora da linha não distorce a comparação)
    alvo = f"{int(mes[:4]) - 1}{mes[4:]}"
    i_ant = next((i for i in range(len(ser) - 1, -1, -1) if ser[i][0] <= alvo), None)
    viz = sorted(s[2] for s in ser[max(i_ant - 1, 0):i_ant + 2]) if i_ant is not None else []
    ant = (None, None, viz[len(viz) // 2]) if viz else None
    if max(s[1] for s in ser[-24:]) < 5:
        return (f'<section class="cd"><h2>Alavancagem</h2><p>{esc(tk)} praticamente não deve: em {mes_br(mes)}, tudo o que o fundo tinha a pagar '
                f'(rendimentos já anunciados, taxas e outras contas) somava {pct(t, 1)} do patrimônio, sem dívida para comprar imóveis nem CRI emitido.</p>'
                f'<p class="sm">Fonte: informe mensal à CVM (passivo do fundo).</p></section>')
    comp = ""
    if ant:
        delta = dv - ant[2]
        comp = (f' Há um ano, a dívida era {pct(ant[2], 1)} do patrimônio: '
                + ("subiu." if delta > 1 else "caiu." if delta < -1 else "ficou praticamente igual."))
    frase = (f'Em {mes_br(mes)}, {esc(tk)} devia <strong>{pct(t, 1)} do patrimônio</strong> ({brl_abrev(d["passivo"])}). '
             f'Desse total, a <strong>dívida</strong> (imóveis comprados a prazo e CRI emitidos com os aluguéis do fundo) era '
             f'<strong>{pct(dv, 1)} do patrimônio</strong> ({brl_abrev(dv / 100 * pl)}).{comp}')
    linhas = [("Imóveis comprados a prazo", d.get("obr_imoveis") or 0), ("CRI emitidos (securitização dos aluguéis)", d.get("obr_securitizacao") or 0),
              ("Rendimentos já anunciados, a pagar", rend), ("Outras obrigações (taxas, adiantamentos e outros valores a pagar)", outros)]
    tab = "".join(f'<tr><td>{n}</td><td>{brl_abrev(v) if v else "–"}</td><td>{pct(v / pl * 100, 1) if v else "–"}</td></tr>' for n, v in linhas)
    tab += f'<tr><td><strong>Passivo total</strong></td><td><strong>{brl_abrev(d["passivo"])}</strong></td><td><strong>{pct(t, 1)}</strong></td></tr>'
    leg = ('<p class="leg-alav"><span><span class="sw" style="background:#b26b00"></span>Dívida (imóveis a prazo + CRI)</span>'
           '<span><span class="sw" style="background:#8a99a8"></span>Passivo total</span></p>')
    alerta = ('<p class="sm"><strong>Atenção:</strong> as "outras obrigações" são grandes neste fundo. Alguns administradores lançam aí parcelas de compra de '
              'imóveis ou dívidas, em vez das linhas próprias; o relatório gerencial do fundo explica o que é.</p>') if outros / pl * 100 >= 10 else ""
    return (f'<section class="cd"><h2>Alavancagem: quanto o fundo deve</h2><p>{frase}</p>{leg}'
            f'<div class="graf-estreito">{svg_alavancagem([(m + "-28", a, b) for m, a, b, _ in ser], tk)}</div>'
            f'<h3>O que o fundo devia em {mes_br(mes)}</h3><div class="tw"><table class="tb"><thead><tr><th class="nm">Obrigação</th><th>Valor</th><th>% do PL</th></tr></thead>'
            f'<tbody>{tab.replace("<tr><td>", "<tr><td class=nm>")}</tbody></table></div>{alerta}'
            f'<p class="sm">Dívida alta aumenta o risco: as parcelas saem do aluguel antes do rendimento, e se a renda cai ou os juros sobem, sobra menos para o cotista. '
            f'Em compensação, permite comprar mais imóveis sem emitir cotas. Picos ou quedas de um mês só costumam ser lançamento do administrador '
            f'(rendimentos acumulados, ou a dívida informada em outra linha naquele mês), não mudança real. '
            f'PL = patrimônio líquido. Fonte: informe mensal à CVM, último dia de cada mês.</p></section>')


def pares_fii(B, x) -> str:
    seg = x["segmento"]
    cl = classe_de(B, x["cnpj"])
    outros = [resumo(B, t) for t in fiis_com_pagina(B, cl) if t != x["tk"] and resumo(B, t)["segmento"] == seg]
    outros = sorted(outros, key=lambda y: -(y["pl"] or 0))[:6]
    if not outros:
        return ""
    linhas = ""
    for y in [x] + outros:
        nome = f'<strong>{y["tk"]}</strong>' if y is x else f'<a href="{url_tk(B, y["tk"])}">{y["tk"]}</a>'
        linhas += (f'<tr{" class=hl" if y is x else ""}><td>{nome}<br><span class="sm">{esc(y["nome"][:28])}</span></td><td>{pct(y["dy"])}</td>'
                   f'<td>{mult(y["pvp"], 2)}</td><td>{brl_abrev(y["pl"]) if y["pl"] else "–"}</td><td>{brl_abrev(y["liq"]) if y["liq"] else "–"}</td></tr>')
    return (f'<section class="cd"><h2>Comparação com o segmento</h2><p class="sm">{esc(seg)} · os maiores fundos do mesmo segmento, por patrimônio</p>'
            f'<div class="tw"><table class="tb"><thead><tr><th class="nm">{CLASSES[cl]["sigla"]}</th><th>DY 12m</th><th>P/VP</th><th>Patrimônio</th><th>Liquidez</th></tr></thead>'
            f'<tbody>{linhas}</tbody></table></div></section>')


# ---------------------------------------------------------------- listas
CAB = "<th class=nm>FII</th><th>Preço</th><th>Dia</th><th>DY 12m</th><th>P/VP</th><th>Último rend.</th><th>Patrimônio</th><th>Liquidez</th>"


def linha(B, tk, pos=None):
    x = resumo(B, tk)
    s = B.serie(tk)
    dia = (s[-1][4] / s[-2][4] - 1) * 100 if len(s) >= 2 and s[-2][4] else None
    return (f'<tr>{f"<td>{pos}</td>" if pos else ""}<td class="nm"><a href="{url_tk(B, tk)}"><strong>{tk}</strong></a><br>'
            f'<span class="sm">{esc(x["nome"][:30])} · {esc(x["segmento"])}</span></td><td>{brl(x["preco"])}</td>'
            f'<td class="{"up" if (dia or 0) > 0 else "dn" if (dia or 0) < 0 else ""}">{pct(dia, 1, True)}</td><td>{pct(x["dy"])}</td><td>{mult(x["pvp"], 2)}</td>'
            f'<td>{"R$ " + nf(x["ult"]["valor"], 2) if x["ult"] else "–"}</td><td>{brl_abrev(x["pl"]) if x["pl"] else "–"}</td>'
            f'<td>{brl_abrev(x["liq"]) if x["liq"] else "–"}</td></tr>')


def pg_lista(B, fiis) -> str:
    """Página inicial dos FIIs, no mesmo formato da de ações: IFIX, busca, altas e baixas, os 20 maiores do IFIX."""
    ref = "XFIX11"   # a B3 não publica a série diária do IFIX em dados abertos; o XFIX11 (ETF que replica o índice) serve de régua
    sx = B.serie(ref)
    graf = ""
    if sx:
        sa = [(l[0], l[4]) for l in sx]
        dia = (sa[-1][1] / sa[-2][1] - 1) * 100 if len(sa) > 1 else None
        graf = (f'<section class="cd"><div class="cab"><div><p class="eyebrow">IFIX</p><h2>Como os fundos imobiliários andaram</h2></div>{gs.seletor_periodo()}</div>'
                f'<div class="chips">{chip(dia, "dia")}{chip(var_pct(sa, 30), "mês")}{chip(var_pct(sa, 365), "12 meses")}<span class="chip">fechamento de {data_br(sa[-1][0])}</span></div>'
                f'{gs.graficos_periodo(sa, "IFIX (XFIX11)", "XFIX11 (R$ por cota)")}'
                f'<p class="sm">Medido pelo XFIX11, o fundo de índice que replica o IFIX (em R$ por cota, desde o fim de 2020). '
                f'O IFIX considera os rendimentos reinvestidos.</p></section>')
    com_dia = []
    for tk in fiis:
        sr = B.serie(tk)
        if len(sr) >= 2 and sr[-2][4] and sr[-1][5] > 500_000:
            com_dia.append(((sr[-1][4] / sr[-2][4] - 1) * 100, tk))
    lista = lambda xs: "".join(f'<li><a href="/fiis/{t.lower()}/"><strong>{t}</strong></a><span class="sm">{esc(resumo(B, t)["nome"][:24])}</span>'
                               f'<span class="{"up" if v > 0 else "dn"}">{pct(v, 1, True)}</span></li>' for v, t in xs)
    altas, baixas = sorted(com_dia, reverse=True)[:6], sorted(com_dia)[:6]
    no_ifix = [t for t in fiis if t in B.ifix] or fiis
    top = sorted(no_ifix, key=lambda t: -(B.ifix.get(t) or 0) if B.ifix else -(resumo(B, t)["pl"] or 0))[:20]
    soma = sum(B.ifix.get(t, 0) for t in top)
    cab = CAB.replace("<th class=nm>FII</th>", "<th class=nm>FII</th><th>Peso no IFIX</th>", 1)
    linhas = ""
    for n, t in enumerate(top, 1):
        lin = linha(B, t, n)
        i = lin.index("</td>", lin.index('class="nm"')) + 5
        linhas += lin[:i] + f'<td>{pct(B.ifix.get(t), 1) if B.ifix.get(t) else "–"}</td>' + lin[i:]
    busca = ('<section class="cd busca-grande"><h2>Buscar um FII</h2><label class="sm" for="busca2">Digite o código (ex.: HGLG11) ou o nome do fundo</label>'
             '<div class="bg-in"><input id="busca2" type="search" placeholder="Ex.: MXRF11, HGLG11, KNRI11" autocomplete="off" data-indice="/busca.json" data-res="busca2-res" data-so-acoes></div>'
             '<ul id="busca2-res" class="busca-res fixo"></ul>'
             '<p class="sm"><a href="/fiis/agenda/">Agenda de rendimentos do mês</a> · <a href="/fiis/ifix/">Carteira do IFIX</a> · '
             '<a href="/fiis/filtro/">Filtro de FIIs</a> · <a href="/fiis/rankings/">Rankings de FIIs</a> · '
             '<a href="/fiagros/">Fiagros</a> · <a href="/fi-infra/">FI-Infra</a></p></section>')
    corpo = (f'{graf}{busca}'
             f'<div class="g2"><section class="cd"><h2>Maiores altas do dia</h2><ul class="mini">{lista(altas)}</ul></section>'
             f'<section class="cd"><h2>Maiores baixas do dia</h2><ul class="mini">{lista(baixas)}</ul></section></div>'
             f'<section class="cd"><h2>Os 20 maiores do IFIX</h2><p class="sm">Pelo peso na carteira do IFIX divulgada pela B3, no fechamento de {data_br(B.ult_pregao)}; '
             f'juntos, somam {pct(soma, 0)} do índice. DY: rendimentos dos últimos 12 meses ÷ preço. P/VP: preço ÷ valor patrimonial por cota do último informe mensal. '
             f'<a href="/fiis/ifix/">Ver todos os fundos do IFIX e seus pesos</a>. Só fundos com giro acima de R$ 500 mil entram nas altas e baixas.</p>'
             f'<div class="tw"><table class="tb"><thead><tr><th>#</th>{cab}</tr></thead><tbody>{linhas}</tbody></table></div>'
             f'<p><a class="btn on" href="/fiis/todos/">Ver todos os {len(fiis)} FIIs</a></p></section>'
             f'<section class="cd texto"><h2>O que é FII</h2><p>Fundo imobiliário (FII) é um fundo negociado na bolsa que investe em imóveis (shoppings, galpões, '
             f'escritórios, hospitais) ou em títulos ligados a imóveis, como CRI e LCI. A maior parte do resultado é distribuída aos cotistas, em geral todo mês, como rendimento.</p>'
             f'<p>Os números desta seção vêm dos informes que os administradores entregam à CVM (patrimônio, cotas, cotistas, imóveis, resultado) '
             f'e da B3 (cotação e rendimentos). Nada aqui é recomendação de investimento.</p></section>')
    return gs.pagina(B, "/fiis/", "FIIs: IFIX, maiores altas e baixas e os maiores fundos imobiliários",
                     "IFIX, maiores altas e baixas do dia e os 20 maiores fundos imobiliários do IFIX, com DY, P/VP, último rendimento e patrimônio.", corpo, "/fiis/")


def pg_todos(B, fiis) -> str:
    ordem = sorted(fiis, key=lambda t: -(resumo(B, t)["pl"] or 0))
    por_tipo = {}
    for t in fiis:
        por_tipo[resumo(B, t)["tipo"]] = por_tipo.get(resumo(B, t)["tipo"], 0) + 1
    tipos = " · ".join(f"{k}: {v}" for k, v in sorted(por_tipo.items(), key=lambda kv: -kv[1]))
    liq = "R$ " + nf(B.fii_liq / 1000, 0) + " mil"
    corpo = (f'<p class="sm migalha"><a href="/fiis/">FIIs</a> › Todos</p><section class="cd hero"><div><p class="eyebrow">FIIs</p><h1>Todos os fundos imobiliários</h1>'
             f'<p class="lede">{len(fiis)} fundos com pelo menos {liq} negociados por dia, do maior patrimônio para o menor. Fechamento de {data_br(B.ult_pregao)}.</p>'
             f'<p class="sm">{tipos}</p></div></section>'
             f'<section class="cd"><div class="tw"><table class="tb"><thead><tr>{CAB}</tr></thead><tbody>{"".join(linha(B, t) for t in ordem)}</tbody></table></div></section>')
    return gs.pagina(B, "/fiis/todos/", "Todos os FIIs: rendimentos, DY, P/VP e patrimônio",
                     "Lista de todos os fundos imobiliários da B3 com preço, DY, P/VP, último rendimento, patrimônio e liquidez.", corpo, "/fiis/")


def pg_agenda(B, fiis) -> str:
    hoje = dt.date.fromisoformat(B.ult_pregao)
    mes = hoje.strftime("%Y-%m")
    nome_mes = f"{MESES_L[hoje.month - 1]} de {hoje.year}"
    com, pag = [], []
    for tk in fiis:
        x = resumo(B, tk)
        for p in B.proventos(tk):
            if str(p.get("tipo", "")).upper().startswith("REST"):
                continue
            if p["com"][:7] == mes:
                com.append((p["com"], tk, p, x))
            if p.get("pag") and p["pag"][:7] == mes:
                pag.append((p["pag"], tk, p, x))
    def tab(itens, col):
        linhas = "".join(f'<tr><td>{data_br(d)}</td><td class="nm"><a href="/fiis/{tk.lower()}/"><strong>{tk}</strong></a><br><span class="sm">{esc(x["nome"][:28])}</span></td>'
                         f'<td>{esc(gs.tipo_prov(p["tipo"]))}</td><td>{nf(p["valor"], 4)}</td><td>{data_br(p["com"] if col == "pag" else p["pag"]) or "–"}</td>'
                         f'<td>{pct(p["valor"] / x["preco"] * 100, 2) if x["preco"] else "–"}</td></tr>' for d, tk, p, x in sorted(itens, key=lambda i: (i[0], i[1])))
        outra = "Data-com" if col == "pag" else "Pagamento"
        return (f'<div class="tw"><table class="tb"><thead><tr><th>{"Pagamento" if col == "pag" else "Data-com"}</th><th class="nm">FII</th><th>Tipo</th>'
                f'<th>R$/cota</th><th>{outra}</th><th>% do preço</th></tr></thead><tbody>{linhas}</tbody></table></div>')
    corpo = (f'<p class="sm migalha"><a href="/fiis/">FIIs</a> › Agenda</p><section class="cd hero"><div><p class="eyebrow">Agenda de rendimentos</p>'
             f'<h1>Agenda de rendimentos de FIIs: {nome_mes}</h1><p class="lede">Rendimentos e amortizações com data-com ou pagamento em {nome_mes}, '
             f'como os fundos informaram à B3. Atualizada a cada pregão ({data_br(B.ult_pregao)}).</p>'
             f'<p class="sm">Data-com: quem tem a cota no fim desse dia recebe o rendimento. "% do preço": valor ÷ cotação de hoje.</p></div></section>'
             f'<section class="cd"><h2>Data-com no mês ({len(com)})</h2>{tab(com, "com") if com else "<p>Nenhum anúncio ainda.</p>"}</section>'
             f'<section class="cd"><h2>Pagamentos no mês ({len(pag)})</h2>{tab(pag, "pag") if pag else "<p>Nenhum pagamento anunciado ainda.</p>"}</section>')
    return gs.pagina(B, "/fiis/agenda/", f"Agenda de rendimentos de FIIs: {nome_mes}",
                     f"Data-com e pagamento dos rendimentos dos fundos imobiliários em {nome_mes}, com valor por cota e % do preço.", corpo, "/fiis/")


MESES_L = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


def pg_ifix(B, fiis) -> str:
    if not B.ifix:
        return ""
    com = set(fiis)
    ordem = sorted(B.ifix.items(), key=lambda kv: -kv[1])
    data_c = B.ifix_data
    if re.match(r"^\d{2}/\d{2}/\d{2}$", data_c):
        data_c = f"{data_c[:6]}20{data_c[6:]}"
    linhas, acum, por_seg = "", 0.0, {}
    for i, (tk, peso) in enumerate(ordem, 1):
        acum += peso
        x = resumo(B, tk) if tk in com else None
        seg = x["segmento"] if x else "Outros"
        por_seg[seg] = por_seg.get(seg, 0) + peso
        lk = f'<a href="/fiis/{tk.lower()}/"><strong>{tk}</strong></a>' if x else f"<strong>{tk}</strong>"
        nome = x["nome"] if x else (B.ativos.get(tk) or {}).get("nome", "")
        linhas += (f'<tr><td>{i}</td><td class="nm">{lk}<br><span class="sm">{esc(nome[:30])}</span></td><td>{esc(seg)}</td>'
                   f'<td>{pct(peso, 2)}</td><td>{pct(acum, 1)}</td><td>{pct(x["dy"]) if x else "–"}</td><td>{mult(x["pvp"], 2) if x else "–"}</td></tr>')
    barras = "".join(f'<div class="barra-l"><span>{esc(k)}</span><i style="width:{max(v, 1):.0f}%"></i><b>{nf(v, 1)}%</b></div>'
                     for k, v in sorted(por_seg.items(), key=lambda kv: -kv[1]))
    corpo = (f'<p class="sm migalha"><a href="/fiis/">FIIs</a> › IFIX</p><section class="cd hero"><div><p class="eyebrow">Índice</p>'
             f'<h1>Composição do IFIX: os {len(ordem)} fundos e o peso de cada um</h1>'
             f'<p class="lede">Carteira do dia do IFIX, o índice de fundos imobiliários da B3, em {esc(data_c)}. Atualizada a cada pregão.</p></div></section>'
             f'<section class="cd"><h2>Peso por segmento</h2>{barras}<p class="sm">Segmento pelo informe à CVM ou, quando o informe é genérico, '
             f'pelos imóveis e pela composição do fundo.</p></section>'
             f'<section class="cd"><h2>Todos os fundos do IFIX</h2><div class="tw"><table class="tb"><thead><tr><th>#</th><th class="nm">FII</th><th>Segmento</th>'
             f'<th>Peso</th><th>Acumulado</th><th>DY 12m</th><th>P/VP</th></tr></thead><tbody>{linhas}</tbody></table></div></section>'
             f'<section class="cd texto"><h2>O que é o IFIX</h2><p>O IFIX (Índice de Fundos de Investimentos Imobiliários) mede o desempenho médio dos fundos '
             f'imobiliários mais negociados da B3. O peso de cada fundo segue o valor de mercado das cotas em circulação, com limite por fundo, e a carteira é '
             f'revista a cada quatro meses. Fundos com pouca negociação ficam de fora.</p></section>')
    return gs.pagina(B, "/fiis/ifix/", "Composição do IFIX: fundos e peso de cada um",
                     f"Carteira do IFIX em {data_c}: os fundos imobiliários do índice, o peso de cada um, o peso por segmento, DY e P/VP.", corpo, "/fiis/")


# ---------------------------------------------------------------- filtro e rankings
FILTRO = [("dy", "DY 12m", "%", 1, "Rendimentos dos últimos 12 meses ÷ preço (amortizações não entram)."),
          ("pvp", "P/VP", "x", 2, "Preço ÷ valor patrimonial por cota do último informe mensal."),
          ("dym", "DY do último rendimento", "%", 2, "Último rendimento ÷ preço de hoje."),
          ("vac", "Vacância", "%", 1, "Média da vacância dos imóveis ponderada pela receita (informe trimestral). Só tijolo."),
          ("txa", "Taxa de administração", "%", 2, "Despesa com taxa de administração nos últimos 12 meses ÷ patrimônio."),
          ("pl", "Patrimônio", "R$ bi", 2, "Patrimônio líquido do último informe mensal, em bilhões."),
          ("cot", "Cotistas", "mil", 0, "Número de cotistas, em milhares."),
          ("cot12", "Cotistas: variação 12m", "%", 1, "Crescimento do número de cotistas em 12 meses."),
          ("v12", "Variação 12m", "%", 1, "Variação do preço em 12 meses (rendimentos não entram)."),
          ("liq", "Liquidez diária", "R$ mi", 2, "Volume médio negociado por dia no último mês, em milhões."),
          ("pvp_p", "P/VP: percentil histórico", "0 a 100", 0, "Onde o P/VP de hoje fica entre os valores mensais dos últimos 10 anos do próprio fundo."),
          ("pvp_m", "P/VP: vs mediana histórica", "%", 0, "Quanto o P/VP de hoje está acima (+) ou abaixo (−) da mediana dos últimos 10 anos."),
          ("dy_p", "DY 12m: percentil histórico", "0 a 100", 0, "Onde o DY de hoje fica entre os valores mensais dos últimos 10 anos."),
          ("dy_m", "DY 12m: vs mediana histórica", "%", 0, "Quanto o DY de hoje está acima (+) ou abaixo (−) da mediana dos últimos 10 anos.")]


def dados_filtro(B, fiis) -> str:
    linhas = []
    for tk in fiis:
        x = resumo(B, tk)
        sa = B.serie_ajustada(tk)
        vals = {"dy": x["dy"], "pvp": x["pvp"], "dym": x["dym"], "vac": x["vac"] if x["tipo"] == "Tijolo" else None, "txa": x["txa"],
                "pl": x["pl"] / 1e9 if x["pl"] else None, "cot": x["cotistas"] / 1000 if x["cotistas"] else None, "cot12": x["cot12"],
                "v12": var_pct(sa, 365), "liq": x["liq"] / 1e6 if x["liq"] else None,
                "pvp_p": x["pvp_p"], "pvp_m": x["pvp_m"], "dy_p": x["dy_p"], "dy_m": x["dy_m"]}
        linhas.append([tk, x["nome"][:40], x["segmento"], 1 if tk in B.ifix else 0, r_(x["preco"], 2)] + [r_(vals[k]) for k, *_ in FILTRO] + [0])
    cols = ["tk", "nome", "setor", "ibov", "preco"] + [k for k, *_ in FILTRO] + ["prej"]
    return json.dumps({"data": B.ult_pregao, "cols": cols, "linhas": linhas}, ensure_ascii=False, separators=(",", ":"))


def pg_filtro(B, fiis, cl="fii") -> str:
    if cl != "fii":
        return pg_filtro_outros(B, fiis, cl)
    segs = sorted({resumo(B, t)["segmento"] for t in fiis})
    opcoes = ('<optgroup label="Indicadores de hoje">' + "".join(f'<option value="{k}">{r}</option>' for k, r, *_ in FILTRO if not k.endswith(("_p", "_m")))
              + '</optgroup><optgroup label="Comparado com a história do próprio fundo">'
              + "".join(f'<option value="{k}">{r}</option>' for k, r, *_ in FILTRO if k.endswith(("_p", "_m"))) + "</optgroup>")
    meta = json.dumps([{"k": k, "r": r, "u": u, "c": c, "a": a} for k, r, u, c, a in FILTRO], ensure_ascii=False)
    nomes = json.dumps({"ibov": " FIIs do IFIX", "todas": " FIIs com página", "item": "FII", "vazio": "Nenhum FII", "csv": "filtro-fiis"}, ensure_ascii=False)
    atalhos = [("DY acima de 10%", "dy=10~"), ("P/VP até 0,9", "pvp=0~0.9"), ("Vacância até 5%", "vac=~5"), ("Mais de 100 mil cotistas", "cot=100~"),
               ("Liquidez acima de R$ 1 mi/dia", "liq=1~"), ("Taxa de administração até 1%", "txa=~1"),
               ("P/VP 15% abaixo da própria mediana", "pvp_m=~-15"), ("DY acima da própria mediana", "dy_m=0~")]
    corpo = (f'<p class="sm migalha"><a href="/fiis/">FIIs</a> › Filtro</p><section class="cd hero"><div><p class="eyebrow">Filtro de FIIs</p>'
             f'<h1>Filtre os fundos imobiliários por indicador</h1><p class="lede">DY, P/VP, vacância, taxa de administração, cotistas, liquidez e a posição de hoje '
             f'contra a história do próprio fundo. Fechamento de {data_br(B.ult_pregao)}.</p></div></section>'
             f'<section class="cd filtro" id="filtro" data-meta=\'{esc(meta)}\' data-json="/dados/filtro-fii.json" data-base="/fiis/" data-nomes=\'{esc(nomes)}\' '
             f'data-cols="dy,pvp,dym,vac,pl,cot,liq" data-padrao="dy,pvp" data-ordem="pl">'
             f'<div class="f-lin"><label>FIIs<select id="f-univ"><option value="ibov">Só do IFIX</option><option value="todas">Todos com página</option></select></label>'
             f'<label>Segmento<select id="f-setor"><option value="">Todos</option>{"".join(f"<option>{esc(s)}</option>" for s in segs)}</select></label></div>'
             f'<div id="f-regras"></div>'
             f'<div class="f-lin"><label>Adicionar filtro<select id="f-add"><option value="">Escolha um indicador…</option>{opcoes}</select></label></div>'
             f'<p class="sm">Atalhos: ' + " ".join(f'<button type="button" class="chip f-at" data-q="{q}">{esc(r)}</button>' for r, q in atalhos) +
             ' <button type="button" class="chip f-at" data-q="">Limpar</button></p>'
             f'<p class="f-tot" id="f-tot" aria-live="polite"></p>'
             f'<div class="tw"><table class="tb tb-t" id="f-tab"><thead></thead><tbody></tbody></table></div>'
             f'<p class="sm"><button type="button" class="btn" id="f-csv">Baixar resultado (CSV)</button> '
             f'<button type="button" class="btn" id="f-link">Copiar link deste filtro</button> <span id="f-msg" class="sm"></span></p>'
             f'<p class="sm">Toque no título de uma coluna para ordenar. Dados da B3 (preço, rendimentos) e dos informes à CVM (patrimônio, cotistas, imóveis). '
             f'Sem recomendação de investimento.</p>'
             f'<noscript><p>O filtro precisa de JavaScript. A lista completa está em <a href="/fiis/">FIIs</a>.</p></noscript></section>'
             f'<script src="/filtro.js?v={gs.CSS_V}" defer></script>')
    return gs.pagina(B, "/fiis/filtro/", "Filtro de FIIs por DY, P/VP, vacância e cotistas",
                     "Filtre os fundos imobiliários da B3 por dividend yield, P/VP, vacância, taxa de administração, patrimônio, cotistas e liquidez.", corpo, "/fiis/")


FILTRO_OUTROS = ("dy", "pvp", "dym", "txa", "pl", "cot", "cot12", "v12", "liq")


def pg_filtro_outros(B, tks, cl) -> str:
    K = CLASSES[cl]
    segs = sorted({resumo(B, t)["segmento"] for t in tks})
    campos = [f for f in FILTRO if f[0] in FILTRO_OUTROS and not (cl == "infra" and f[0] == "txa")]
    opcoes = "".join(f'<option value="{k}">{r}</option>' for k, r, *_ in campos)
    meta = json.dumps([{"k": k, "r": r, "u": u, "c": c, "a": a} for k, r, u, c, a in FILTRO], ensure_ascii=False)
    slug = cl if cl != "infra" else "fi-infra"
    nomes = json.dumps({"ibov": f" {K['plural']}", "todas": f" {K['plural']} com página", "item": K["sigla"], "vazio": f"Nenhum {K['sigla']}",
                        "csv": f"filtro-{slug}"}, ensure_ascii=False)
    atalhos = [("DY acima de 12%", "dy=12~"), ("P/VP até 0,9", "pvp=0~0.9"), ("Mais de 10 mil cotistas", "cot=10~"), ("Liquidez acima de R$ 1 mi/dia", "liq=1~")]
    sobre = ("Fiagros (fundos das cadeias do agronegócio): crédito do agro (CRA) e terras agrícolas" if cl == "fiagro"
             else "FI-Infra: fundos de debêntures incentivadas de infraestrutura (Lei 12.431)")
    corpo = (f'<p class="sm migalha"><a href="{K["base"]}">{K["plural"]}</a> › Filtro</p><section class="cd hero"><div><p class="eyebrow">Filtro de {K["plural"]}</p>'
             f'<h1>Filtre os {K["plural"]} por indicador</h1><p class="lede">{sobre}. DY, P/VP, patrimônio, cotistas e liquidez. '
             f'Fechamento de {data_br(B.ult_pregao)}.</p></div></section>'
             f'<section class="cd filtro" id="filtro" data-meta=\'{esc(meta)}\' data-json="/dados/filtro-{slug}.json" data-base="{K["base"]}" data-nomes=\'{esc(nomes)}\' '
             f'data-cols="dy,pvp,dym,pl,cot,liq" data-padrao="dy,pvp" data-ordem="pl">'
             f'<div class="f-lin"><label>{K["plural"]}<select id="f-univ"><option value="todas">Todos com página</option></select></label>'
             f'<label>Segmento<select id="f-setor"><option value="">Todos</option>{"".join(f"<option>{esc(s)}</option>" for s in segs)}</select></label></div>'
             f'<div id="f-regras"></div>'
             f'<div class="f-lin"><label>Adicionar filtro<select id="f-add"><option value="">Escolha um indicador…</option>{opcoes}</select></label></div>'
             f'<p class="sm">Atalhos: ' + " ".join(f'<button type="button" class="chip f-at" data-q="{q}">{esc(r)}</button>' for r, q in atalhos) +
             ' <button type="button" class="chip f-at" data-q="">Limpar</button></p>'
             f'<p class="f-tot" id="f-tot" aria-live="polite"></p>'
             f'<div class="tw"><table class="tb tb-t" id="f-tab"><thead></thead><tbody></tbody></table></div>'
             f'<p class="sm"><button type="button" class="btn" id="f-csv">Baixar resultado (CSV)</button> '
             f'<button type="button" class="btn" id="f-link">Copiar link deste filtro</button> <span id="f-msg" class="sm"></span></p>'
             f'<p class="sm">Toque no título de uma coluna para ordenar. Dados da B3 (preço, rendimentos) e da CVM (patrimônio, cotistas). Sem recomendação de investimento.</p>'
             f'<noscript><p>O filtro precisa de JavaScript. A lista completa está em <a href="{K["base"]}">{K["plural"]}</a>.</p></noscript></section>'
             f'<script src="/filtro.js?v={gs.CSS_V}" defer></script>')
    return gs.pagina(B, f"{K['base']}filtro/", f"Filtro de {K['plural']} por DY, P/VP e cotistas",
                     f"Filtre os {K['plural']} da B3 por dividend yield, P/VP, patrimônio, cotistas e liquidez.", corpo, "/fiis/")


def pg_lista_outros(B, tks, cl) -> str:
    """Página inicial dos Fiagros ou dos FI-Infra: o que são, altas e baixas do dia e a lista completa por patrimônio."""
    K = CLASSES[cl]
    ordem = sorted(tks, key=lambda t: -(resumo(B, t)["pl"] or 0))
    com_dia = []
    for tk in tks:
        sr = B.serie(tk)
        if len(sr) >= 2 and sr[-2][4] and sr[-1][5] > 200_000:
            com_dia.append(((sr[-1][4] / sr[-2][4] - 1) * 100, tk))
    lista = lambda xs: "".join(f'<li><a href="{url_tk(B, t)}"><strong>{t}</strong></a><span class="sm">{esc(resumo(B, t)["nome"][:24])}</span>'
                               f'<span class="{"up" if v > 0 else "dn"}">{pct(v, 1, True)}</span></li>' for v, t in xs)
    altas, baixas = sorted(com_dia, reverse=True)[:6], sorted(com_dia)[:6]
    por_seg = {}
    for t in tks:
        por_seg[resumo(B, t)["segmento"]] = por_seg.get(resumo(B, t)["segmento"], 0) + 1
    segs = " · ".join(f"{k}: {v}" for k, v in sorted(por_seg.items(), key=lambda kv: -kv[1]))
    liq = "R$ " + nf(B.fii_liq / 1000, 0) + " mil"
    cab = CAB.replace("<th class=nm>FII</th>", f"<th class=nm>{K['sigla']}</th>")
    if cl == "fiagro":
        h1, lede = "Fiagros: rendimentos, DY e P/VP", "Fundos das cadeias do agronegócio negociados na B3"
        texto = ('<h2>O que é Fiagro</h2><p>Fiagro é o fundo de investimento nas cadeias produtivas agroindustriais. Os negociados na bolsa investem, '
                 'na maioria, em crédito do agro (CRA e outros títulos de produtores e empresas do setor) e, alguns, em terras agrícolas arrendadas. '
                 'Como os FIIs, distribuem a maior parte do resultado, em geral todo mês.</p>'
                 '<p>Para a pessoa física, os rendimentos são isentos de imposto de renda quando o fundo tem pelo menos 100 cotistas, é negociado em bolsa '
                 'e o investidor tem menos de 10% das cotas. Os números vêm do informe mensal que o Fiagro entrega à CVM (publicado desde maio de 2025) '
                 'e da B3 (cotação e rendimentos). Nada aqui é recomendação de investimento.</p>')
    else:
        h1, lede = "FI-Infra: rendimentos, DY e P/VP", "Fundos de debêntures incentivadas de infraestrutura negociados na B3"
        texto = ('<h2>O que é FI-Infra</h2><p>FI-Infra é o fundo que investe em debêntures incentivadas (Lei 12.431), títulos de dívida que financiam projetos de '
                 'infraestrutura: energia, saneamento, rodovias, portos. Os listados na bolsa distribuem rendimentos, em geral todo mês. Alguns acompanham o CDI; '
                 'outros, a inflação (IPCA) mais juros.</p>'
                 '<p>Para a pessoa física, os rendimentos e o ganho na venda das cotas são isentos de imposto de renda. O valor patrimonial da cota vem do '
                 'informe diário que o fundo entrega à CVM; cotação e rendimentos, da B3. Nada aqui é recomendação de investimento.</p>')
    corpo = (f'<section class="cd hero"><div><p class="eyebrow">{K["plural"]}</p><h1>{h1}</h1>'
             f'<p class="lede">{lede}: {len(tks)} fundos com pelo menos {liq} negociados por dia, do maior patrimônio para o menor. Fechamento de {data_br(B.ult_pregao)}.</p>'
             f'<p class="sm">{segs}</p><p class="sm"><a href="{K["base"]}filtro/">Filtrar {K["plural"]} por indicador</a> · <a href="/fiis/">FIIs</a> · '
             + (f'<a href="/fi-infra/">FI-Infra</a>' if cl == "fiagro" else f'<a href="/fiagros/">Fiagros</a>') + '</p></div></section>'
             + (f'<div class="g2"><section class="cd"><h2>Maiores altas do dia</h2><ul class="mini">{lista(altas)}</ul></section>'
                f'<section class="cd"><h2>Maiores baixas do dia</h2><ul class="mini">{lista(baixas)}</ul></section></div>' if com_dia else "")
             + f'<section class="cd"><h2>Todos os {K["plural"]}</h2><p class="sm">DY: rendimentos dos últimos 12 meses ÷ preço. P/VP: preço ÷ valor patrimonial por cota. '
             f'Só fundos com giro acima de R$ 200 mil entram nas altas e baixas.</p>'
             f'<div class="tw"><table class="tb"><thead><tr>{cab}</tr></thead><tbody>{"".join(linha(B, t) for t in ordem)}</tbody></table></div></section>'
             f'<section class="cd texto">{texto}</section>')
    desc = (f"Todos os {K['plural']} da B3 com preço, dividend yield, P/VP, último rendimento, patrimônio e liquidez, atualizados a cada pregão.")
    return gs.pagina(B, K["base"], f"{h1} de todos os fundos da B3", desc, corpo, "/fiis/")


RANKINGS = [
    {"slug": "pvp-abaixo-da-mediana", "titulo": "P/VP mais abaixo da própria mediana", "curto": "P/VP vs mediana",
     "desc": "FIIs com o P/VP de hoje mais abaixo da mediana dos últimos 10 anos do próprio fundo.",
     "chave": "pvp_m", "asc": True, "col": ("P/VP vs mediana", lambda x: pct(x["pvp_m"], 0, True)), "filtro": "pvp_m=~0",
     "metodo": "P/VP mensal (último pregão do mês ÷ valor patrimonial por cota conhecido na data) dos últimos 10 anos; compara o de hoje com a mediana. Precisa de 3 anos de histórico."},
    {"slug": "maior-dy-pagando-todo-mes", "titulo": "Maior DY entre os que pagaram todo mês", "curto": "Maior DY",
     "desc": "FIIs com o maior dividend yield de 12 meses entre os que pagaram rendimento nos 12 meses.",
     "chave": "dy", "asc": False, "col": ("DY 12m", lambda x: pct(x["dy"])), "filtro": "dy=8~",
     "metodo": "Rendimentos com data-com nos últimos 12 meses ÷ preço de hoje. Só fundos com rendimento em todos os 12 meses. DY muito alto pode vir de rendimento extraordinário ou de queda do preço."},
    {"slug": "mais-cotistas-novos", "titulo": "Mais cotistas novos em 12 meses", "curto": "Cotistas",
     "desc": "FIIs em que o número de cotistas mais cresceu em 12 meses, em %.",
     "chave": "cot12", "asc": False, "col": ("Cotistas em 12m", lambda x: pct(x["cot12"], 0, True)), "filtro": "cot12=20~",
     "metodo": "Cotistas do último informe mensal ÷ cotistas de 12 meses antes. Só fundos com pelo menos 10 mil cotistas."},
    {"slug": "valor-patrimonial-que-mais-cresceu", "titulo": "Valor patrimonial por cota que mais cresceu em 5 anos", "curto": "VP em 5 anos",
     "desc": "FIIs em que o valor patrimonial por cota mais cresceu em 5 anos, ajustado por desdobramentos.",
     "chave": "vp5", "asc": False, "col": ("VP por cota em 5 anos", lambda x: pct(x["vp5"], 0, True)), "filtro": "",
     "metodo": "Valor patrimonial por cota do último informe ÷ o de 5 anos antes. Mostra se o fundo criou valor além do que distribuiu (reavaliações, vendas com lucro, emissões acima do patrimônio)."},
]


def dados_rankings(B, fiis):
    out = []
    for tk in fiis:
        x = resumo(B, tk)
        if (x["liq"] or 0) < LIQ_RANKING_FII:
            continue
        if not x["pvp"] or not 0.3 <= x["pvp"] <= 3:   # valor patrimonial informado fora da realidade ou fundo em situação especial
            continue
        out.append(x)
    return out


def top(linhas, R):
    ok = [x for x in linhas if x.get(R["chave"]) is not None]
    if R["chave"] == "dy":
        ok = [x for x in ok if x["meses_pagos"] >= 12]
    if R["chave"] == "cot12":
        ok = [x for x in ok if (x["cotistas"] or 0) >= 10_000]
    return sorted(ok, key=lambda x: x[R["chave"]] if R["asc"] else -x[R["chave"]])[:6], len(ok)


def tabela(R, xs) -> str:
    nome_col, f = R["col"]
    corpo = "".join(f'<tr><td>{i}</td><td class="nm"><a href="/fiis/{x["tk"].lower()}/"><strong>{x["tk"]}</strong></a><br><span class="sm">{esc(x["nome"][:30])} · {esc(x["segmento"])}</span></td>'
                    f'<td>{f(x)}</td><td>{pct(x["dy"])}</td><td>{mult(x["pvp"], 2)}</td></tr>' for i, x in enumerate(xs, 1))
    return (f'<div class="tw"><table class="tb"><thead><tr><th>#</th><th class="nm">FII</th><th>{nome_col}</th><th>DY 12m</th><th>P/VP</th></tr></thead>'
            f'<tbody>{corpo}</tbody></table></div>')


AVISO = ("Listas automáticas, ordenadas por um número calculado com dados públicos da B3 e da CVM. <strong>Não são recomendação de investimento</strong>: "
         "um número bom pode ter motivo (inquilino saindo, imóvel à venda, rendimento extraordinário).")


def pg_rankings(B, linhas) -> str:
    cards = ""
    for R in RANKINGS:
        xs, _ = top(linhas, R)
        cards += (f'<section class="cd"><h2><a href="/fiis/rankings/{R["slug"]}/">{R["titulo"]}</a></h2><p class="sm">{R["desc"]}</p>{tabela(R, xs)}'
                  f'<p class="sm"><a href="/fiis/rankings/{R["slug"]}/">Como é calculado</a>'
                  + (f' · <a href="/fiis/filtro/#u=todas&liq=0.5~&{R["filtro"]}">Ver mais no filtro</a>' if R["filtro"] else "") + '</p></section>')
    corpo = (f'<p class="sm migalha"><a href="/fiis/">FIIs</a> › Rankings</p><section class="cd hero"><div><p class="eyebrow">Rankings de FIIs</p><h1>Rankings de fundos imobiliários</h1>'
             f'<p class="lede">Os 6 primeiros de cada lista, atualizados a cada pregão ({data_br(B.ult_pregao)}). Só fundos com pelo menos R$ 500 mil negociados por dia '
             f'e P/VP entre 0,3 e 3 (fora disso, em geral, o valor patrimonial informado não acompanhou a realidade).</p>'
             f'<p class="sm">{AVISO}</p></div></section><div class="g2 anual">{cards}</div>')
    return gs.pagina(B, "/fiis/rankings/", "Rankings de FIIs: P/VP abaixo da história, maior DY, cotistas e valor patrimonial",
                     "Rankings automáticos de fundos imobiliários: P/VP abaixo da mediana histórica, maior DY pagando todo mês, mais cotistas novos e valor patrimonial que mais cresceu.",
                     corpo, "/fiis/")


def pg_ranking(B, linhas, R) -> str:
    xs, tot = top(linhas, R)
    outros = " · ".join(f'<a href="/fiis/rankings/{x["slug"]}/">{x["curto"]}</a>' for x in RANKINGS if x is not R)
    corpo = (f'<p class="sm migalha"><a href="/fiis/">FIIs</a> › <a href="/fiis/rankings/">Rankings</a> › {esc(R["curto"])}</p>'
             f'<section class="cd hero"><div><p class="eyebrow">Ranking de FIIs</p><h1>{R["titulo"]}</h1><p class="lede">{R["desc"]}</p>'
             f'<p class="sm">Fechamento de {data_br(B.ult_pregao)}. {tot} fundos com dados e liquidez de pelo menos R$ 500 mil por dia; aqui estão os 6 primeiros.</p></div></section>'
             f'<section class="cd">{tabela(R, xs)}'
             + (f'<p><a class="btn on" href="/fiis/filtro/#u=todas&liq=0.5~&{R["filtro"]}">Ver a lista completa no filtro</a></p>' if R["filtro"] else "") + '</section>'
             f'<section class="cd"><h2>Como é calculado</h2><p>{R["metodo"]}</p><p class="sm">{AVISO}</p><p class="sm">Outros rankings: {outros}</p></section>')
    return gs.pagina(B, f"/fiis/rankings/{R['slug']}/", f"{R['titulo']}: ranking de FIIs", R["desc"] + f" Atualizado em {data_br(B.ult_pregao)}.", corpo, "/fiis/")


# ---------------------------------------------------------------- tudo
def gerar_fiis(B, saida, paginas: list, escrever) -> list:
    fiis = fiis_com_pagina(B)
    if not fiis:
        return []
    for caminho, html in (("/fiis/", pg_lista(B, fiis)), ("/fiis/todos/", pg_todos(B, fiis)), ("/fiis/agenda/", pg_agenda(B, fiis)), ("/fiis/ifix/", pg_ifix(B, fiis)),
                          ("/fiis/filtro/", pg_filtro(B, fiis))):
        if html:
            escrever(saida, caminho, html)
            paginas.append(caminho)
    escrever(saida, "/dados/filtro-fii.json", dados_filtro(B, fiis))
    lr = dados_rankings(B, fiis)
    escrever(saida, "/fiis/rankings/", pg_rankings(B, lr))
    paginas.append("/fiis/rankings/")
    for R in RANKINGS:
        escrever(saida, f"/fiis/rankings/{R['slug']}/", pg_ranking(B, lr, R))
        paginas.append(f"/fiis/rankings/{R['slug']}/")
    for tk in fiis:
        escrever(saida, f"/fiis/{tk.lower()}/", pg_fii(B, tk))
        paginas.append(f"/fiis/{tk.lower()}/")
    todos = list(fiis)
    for cl in ("fiagro", "infra"):   # Fiagros e FI-Infra: lista, filtro e uma página por fundo
        tks = fiis_com_pagina(B, cl)
        if not tks:
            continue
        K = CLASSES[cl]
        slug = cl if cl != "infra" else "fi-infra"
        escrever(saida, K["base"], pg_lista_outros(B, tks, cl))
        escrever(saida, f"{K['base']}filtro/", pg_filtro(B, tks, cl))
        escrever(saida, f"/dados/filtro-{slug}.json", dados_filtro(B, tks))
        paginas += [K["base"], f"{K['base']}filtro/"]
        for tk in tks:
            escrever(saida, url_tk(B, tk), pg_fii(B, tk))
            paginas.append(url_tk(B, tk))
        todos += tks
    return todos
