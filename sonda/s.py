import base64, json, os, io, zipfile, urllib.request, gzip, csv, re
os.makedirs("out", exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) investimento-em-numeros", "Accept-Encoding": "gzip"}
def get(u, h=UA, t=180):
    r = urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=t); b = r.read()
    return gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b
def b64(d): return base64.b64encode(json.dumps(d, separators=(",", ":")).encode()).decode()
def tenta(n, f):
    try: v = f(); print("OK", n, (v[:400] if isinstance(v, str) else "")); return v
    except Exception as e: print("ERRO", n, repr(e)[:300])
ALVO = ("11.728.688/0001-47", "97.521.225/0001-25", "12.005.956/0001-65")
def cvm(tipo, ano):
    z = zipfile.ZipFile(io.BytesIO(get(f"https://dados.cvm.gov.br/dados/FII/DOC/{tipo}/DADOS/{tipo.lower()}_fii_{ano}.zip")))
    rel = []
    for n in z.namelist():
        t = z.open(n).read().decode("latin-1").splitlines()
        rel.append(f"== {n} ({len(t)} linhas)\n{t[0]}")
        rel += [l for l in t[1:] if any(a in l for a in ALVO)][:12]
    open(f"out/{tipo}_{ano}.txt", "w").write("\n".join(rel))
    return "\n".join(rel)[:300]
tenta("mensal", lambda: cvm("INF_MENSAL", 2026))
tenta("trimestral", lambda: cvm("INF_TRIMESTRAL", 2026))
tenta("anual", lambda: cvm("INF_ANUAL", 2025))
F = "https://sistemaswebb3-listados.b3.com.br/fundsProxy/fundsCall/"
for ep, q in [("GetListedFundsSIG", {"language": "pt-br", "typeFund": 7, "pageNumber": 1, "pageSize": 20}),
              ("GetDetailFundSIG", {"language": "pt-br", "typeFund": 7, "identifierFund": "HGLG"}),
              ("GetListedSupplementFunds", {"cnpj": "0", "identifierFund": "HGLG", "typeFund": 7})]:
    v = tenta(ep, lambda: get(F + ep + "/" + b64(q)).decode())
    if v: open(f"out/{ep}.json", "w").write(v)
I = "https://sistemaswebb3-listados.b3.com.br/indexProxy/indexCall/GetPortfolioDay/"
v = tenta("ifix", lambda: get(I + b64({"language": "pt-br", "pageNumber": 1, "pageSize": 20, "index": "IFIX", "segment": "1"})).decode())
if v: open("out/ifix.json", "w").write(v)
v = tenta("fnet", lambda: get("https://fnet.bmfbovespa.com.br/fnet/publico/pesquisarGerenciadorDocumentosDados?d=0&s=0&l=15&o%5B0%5D%5BdataEntrega%5D=desc&cnpjFundo=11728688000147", {**UA, "X-Requested-With": "XMLHttpRequest"}).decode())
if v: open("out/fnet.json", "w").write(v)
