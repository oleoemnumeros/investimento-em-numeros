import base64, json, os, urllib.request, gzip
os.makedirs("out", exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) investimento-em-numeros", "Accept-Encoding": "gzip"}
def get(u, h=UA, t=180):
    r = urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=t); b = r.read()
    return gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b
def b64(d): return base64.b64encode(json.dumps(d, separators=(",", ":")).encode()).decode()
def tenta(n, f):
    try: v = f(); print("OK", n, (v[:300] if isinstance(v, str) else "")); return v
    except Exception as e: print("ERRO", n, repr(e)[:300])
C = "https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/CompanyCall/"
F = "https://sistemaswebb3-listados.b3.com.br/fundsProxy/fundsCall/"
for nome, u in [("hist_pregao", C + "GetListedCashDividends/" + b64({"language": "pt-br", "pageNumber": 1, "pageSize": 50, "tradingName": "FII HGLG PAX"})),
                ("hist_hglg", C + "GetListedCashDividends/" + b64({"language": "pt-br", "pageNumber": 1, "pageSize": 50, "tradingName": "HGLG"})),
                ("fund_hist", F + "GetListedCashDividends/" + b64({"language": "pt-br", "pageNumber": 1, "pageSize": 50, "identifierFund": "HGLG", "typeFund": 7})),
                ("fund_list", F + "GetListFundDownload/" + b64({"language": "pt-br", "typeFund": 7, "pageNumber": 1, "pageSize": 20})),
                ("fund_list2", F + "GetListedFundsSIG/" + b64({"language": "pt-br", "typeFund": "7", "pageNumber": 1, "pageSize": 20})),
                ("detail", F + "GetDetailFundSIG/" + b64({"language": "pt-br", "typeFund": 7, "identifierFund": "HGLG", "cnpj": "11728688000147"}))]:
    v = tenta(nome, lambda: get(u).decode("utf-8", "ignore"))
    if v: open(f"out/{nome}.json", "w").write(v)
v = tenta("ibge", lambda: get("https://servicodados.ibge.gov.br/api/v3/malhas/paises/BR?formato=application/vnd.geo+json&qualidade=minima&intrarregiao=UF").decode())
if v: open("out/ufs.json", "w").write(v)
v = tenta("ibge_nomes", lambda: get("https://servicodados.ibge.gov.br/api/v1/localidades/estados").decode())
if v: open("out/ufs_nomes.json", "w").write(v)
