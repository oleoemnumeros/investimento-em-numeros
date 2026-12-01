"""Dados operacionais mensais, dos outros sites da família, para a página das ações.

- Óleo em Números: produção operada por grupo (ANP), em mil boe/d  -> PETR, PRIO, BRAV, RECV
- Voo em Números: passageiros e ocupação dos voos domésticos regulares (ANAC) -> AZUL
- Comex em Números: exportação brasileira do produto (todo o setor, não só a empresa) -> SUZB, KLBN, VALE...

Grava data/operacional.json: {"atualizado": data, "itens": {ticker: [bloco, ...]}}
bloco = {fonte, titulo, unidade, casas, serie: [[AAAA-MM, valor], ...], link, nota, setor}
"""
import datetime as dt
import json
import sys

from comum import DADOS, baixa, grava_json, log

OLEO = "https://oleoemnumeros.com.br"
VOO = "https://vooemnumeros.com.br"
COMEX = "https://comexemnumeros.com.br"
RAW = "https://raw.githubusercontent.com/oleoemnumeros"

# grupo operador no Óleo (slugs aceitos) -> tickers
OLEO_MAPA = {
    ("petrobras", "petroleo-brasileiro-s-a", "petroleo-brasileiro"): ["PETR3", "PETR4"],
    ("prio", "petro-rio"): ["PRIO3"],
    ("brava-energia",): ["BRAV3"],
    ("petroreconcavo", "petro-reconcavo", "petroreconcavo-s-a"): ["RECV3"],
}

# companhias na ANAC (somadas) -> tickers
VOO_MAPA = [(("AZU", "ACN"), "Azul (inclui Azul Conecta)", "azul", ["AZUL3", "AZUL4"])]

# produto SH4 no Comex -> (nome curto, usar toneladas ou US$, tickers)
COMEX_MAPA = [
    ("4703", "celulose", "t", ["SUZB3", "KLBN11"]),
    ("2601", "minério de ferro", "t", ["VALE3", "BRAP3", "BRAP4"]),
    ("0202", "carne bovina congelada", "t", ["BEEF3", "JBSS3"]),
    ("0207", "carne de frango", "t", ["JBSS3"]),
    ("1701", "açúcar", "t", ["SMTO3", "JALL3"]),
    ("2207", "etanol", "t", ["SMTO3", "JALL3"]),
    ("1201", "soja em grão", "t", ["SLCE3", "TTEN3", "AGRO3"]),
    ("5201", "algodão", "t", ["SLCE3"]),
    ("7601", "alumínio bruto", "t", ["CBAV3"]),
    ("7202", "ferroligas", "t", ["FESA3", "FESA4"]),
    ("8802", "aviões", "us$", ["EMBJ3"]),
]


def _json(url):
    return json.loads(baixa(url).decode("utf-8"))


def oleo(itens):
    d = _json(f"{OLEO}/dados/operadoras.json")
    por_slug = {o["slug"]: o for o in d["operadoras"]}
    for slugs, tickers in OLEO_MAPA.items():
        o = next((por_slug[s] for s in slugs if s in por_slug), None)
        if not o:
            log(f"  Óleo: nenhuma operadora com slug {slugs}")
            continue
        serie = [[p[:7], v] for p, v in zip(o["periodo"], o["boe"]) if v is not None]
        bloco = {"fonte": "Óleo em Números (ANP)", "titulo": "Produção operada de petróleo e gás",
                 "unidade": "mil boe/d", "casas": 1, "serie": serie,
                 "link": f"{OLEO}/operadoras/{o['slug']}/", "site": "Óleo em Números",
                 "nota": "Produção operada: inclui 100% dos campos que a empresa opera, também a parte dos sócios, "
                         "e não inclui campos em que ela é só sócia. Por isso não é igual à produção que a empresa "
                         "reporta. A ANP divulga com cerca de dois meses de atraso."}
        for t in tickers:
            itens.setdefault(t, []).append(bloco)
        log(f"  Óleo: {o['nome']} -> {', '.join(tickers)} ({len(serie)} meses, até {serie[-1][0] if serie else '-'})")


def voo(itens):
    d = _json(f"{RAW}/Voo-em-numeros/main/data/demanda.json")
    campos = d["campos"]   # passageiros, ask, rpk, decolagens, assentos
    ip, iask, irpk = campos.index("passageiros"), campos.index("ask"), campos.index("rpk")
    for cias, nome, slug_voo, tickers in VOO_MAPA:
        pax, ocup = [], []
        for mes in sorted(d["linhas"]):
            soma = [0] * len(campos)
            for linha in d["linhas"][mes]:
                if linha[0] in cias:
                    for k, v in enumerate(linha[3:]):
                        soma[k] += v or 0
            if soma[ip]:
                pax.append([mes, soma[ip] / 1e6])
                ocup.append([mes, soma[irpk] / soma[iask] * 100 if soma[iask] else None])
        base = {"fonte": "Voo em Números (ANAC)", "link": f"{VOO}/companhias/{slug_voo}/", "site": "Voo em Números",
                "nota": f"Voos domésticos regulares de {nome}. A ANAC divulga cerca de um mês depois."}
        blocos = [dict(base, titulo="Passageiros transportados (mercado doméstico)", unidade="milhões", casas=2, serie=pax),
                  dict(base, titulo="Taxa de ocupação dos voos (mercado doméstico)", unidade="%", casas=1,
                       serie=[x for x in ocup if x[1] is not None])]
        for t in tickers:
            itens.setdefault(t, []).extend(blocos)
        log(f"  Voo: {nome} -> {', '.join(tickers)} ({len(pax)} meses, até {pax[-1][0] if pax else '-'})")


def comex(itens):
    ano_fim = dt.date.today().year
    por_sh4 = {}
    for ano in range(2015, ano_fim + 1):
        try:
            d = _json(f"{RAW}/comex-em-numeros/main/data/serie/produtos_export_{ano}.json")
        except FileNotFoundError:
            continue
        ate = d.get("ate") or f"{ano}-12"
        for sh4, *_ in COMEX_MAPA:
            it = d["itens"].get(sh4)
            if not it:
                continue
            for m in range(12):
                mes = f"{ano}-{m + 1:02d}"
                if mes > ate:
                    break
                v = it["v"][m] if m < len(it["v"]) else 0
                k = it["k"][m] if m < len(it.get("k", [])) else 0
                por_sh4.setdefault(sh4, {"nome": it.get("n", sh4), "meses": []})["meses"].append([mes, v or 0, k or 0])
    for sh4, curto, medida, tickers in COMEX_MAPA:
        p = por_sh4.get(sh4)
        if not p:
            log(f"  Comex: produto {sh4} não encontrado")
            continue
        if medida == "t":
            serie = [[m, k / 1e6] for m, v, k in p["meses"]]
            unidade, titulo = "mil toneladas", f"Exportação brasileira de {curto}"
        else:
            serie = [[m, v / 1e6] for m, v, k in p["meses"]]
            unidade, titulo = "US$ milhões", f"Exportação brasileira de {curto}"
        bloco = {"fonte": "Comex em Números (Secex)", "titulo": titulo, "unidade": unidade, "casas": 1, "serie": serie,
                 "link": f"{COMEX}/produto/{sh4}/", "site": "Comex em Números", "setor": True,
                 "nota": f"Total exportado pelo Brasil ({p['nome']}), por todas as empresas do setor, não só por esta. "
                         "Serve para ver a tendência do mercado antes do balanço. A Secex divulga no começo do mês seguinte."}
        for t in tickers:
            itens.setdefault(t, []).append(bloco)
        log(f"  Comex: {sh4} {curto} -> {', '.join(tickers)} ({len(serie)} meses, até {serie[-1][0] if serie else '-'})")


def main():
    itens, erros = {}, 0
    for nome, f in (("Óleo", oleo), ("Voo", voo), ("Comex", comex)):
        try:
            f(itens)
        except Exception as e:   # uma fonte fora do ar não derruba as outras
            erros += 1
            log(f"  {nome}: falhou ({e})")
    if not itens:
        log("nenhum dado operacional; mantendo o arquivo anterior")
        sys.exit(1)
    grava_json(DADOS / "operacional.json", {"atualizado": dt.date.today().isoformat(), "itens": itens})
    log(f"dados operacionais: {len(itens)} ações; {erros} fonte(s) com erro")
    if erros:
        sys.exit(1)


if __name__ == "__main__":
    main()
