import base64, json, re, os, sys, urllib.request, gzip, io, datetime as dt
UA = {"User-Agent": "InvestimentoEmNumeros oleoemnumeros@gmail.com", "Accept-Encoding": "gzip"}
os.makedirs("out", exist_ok=True)
def get(u, h=UA):
    r = urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=90)
    b = r.read()
    if r.headers.get("Content-Encoding") == "gzip": b = gzip.decompress(b)
    return b
def b64(d): return base64.b64encode(json.dumps(d, separators=(",", ":")).encode()).decode()
def tenta(nome, f):
    try:
        v = f(); print("OK", nome, (v[:300] if isinstance(v, str) else "")); return v
    except Exception as e:
        print("ERRO", nome, repr(e)[:200])
# 1 JS do site da B3
def js():
    base = "https://sistemaswebb3-listados.b3.com.br/listedCompaniesPage/"
    h = get(base + "?language=pt-br").decode("utf-8", "ignore")
    srcs = re.findall(r'src="([^"]+\.js)"', h)
    nomes = set()
    for s in srcs:
        t = get(base + s).decode("utf-8", "ignore")
        nomes |= set(re.findall(r"(?:CompanyCall|BDRCall|[A-Za-z]+Call)/[A-Za-z]+", t))
        for m in re.finditer(r"[Bb][Dd][Rr][A-Za-z]*", t): nomes.add(m.group(0))
    open("out/b3_js.txt", "w").write("\n".join(sorted(nomes)) + "\n" + "\n".join(srcs))
    return "\n".join(sorted(nomes))[:3000]
tenta("js", js)
P = "https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/CompanyCall/"
for ep, q in [("GetCompaniesBDR", {"language": "pt-br", "pageNumber": 1, "pageSize": 20}),
              ("GetInitialCompanies", {"language": "pt-br", "pageNumber": 1, "pageSize": 20, "type": 2}),
              ("GetInitialCompanies", {"language": "pt-br", "pageNumber": 1, "pageSize": 20, "type": "BDR"}),
              ("GetListedSupplementCompany", {"issuingCompany": "AAPL", "language": "pt-br"}),
              ("GetListedSupplementCompany", {"issuingCompany": "NVDC", "language": "pt-br"}),
              ("GetDetail", {"codeCVM": "", "language": "pt-br", "issuingCompany": "AAPL"}),
              ("GetListedCashDividends", {"language": "pt-br", "pageNumber": 1, "pageSize": 20, "tradingName": "APPLE"})]:
    v = tenta(ep + json.dumps(q), lambda: get(P + ep + "/" + b64(q)).decode("utf-8", "ignore"))
    if v: open(f"out/{ep}_{len(json.dumps(q))}.json", "w").write(v)
# SEC
v = tenta("sec tickers", lambda: get("https://www.sec.gov/files/company_tickers.json").decode())
if v: open("out/sec_tickers.json", "w").write(v)
v = tenta("sec aapl", lambda: get("https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json").decode())
if v: open("out/sec_aapl.json", "w").write(v)
v = tenta("sec tsm", lambda: get("https://data.sec.gov/api/xbrl/companyfacts/CIK0001046179.json").decode())
if v: open("out/sec_tsm.json", "w").write(v)
# B3 cadastro de instrumentos
def instr():
    d = (dt.date.today() - dt.timedelta(days=1))
    for i in range(6):
        dd = (d - dt.timedelta(days=i)).isoformat()
        try:
            tok = json.loads(get(f"https://arquivos.b3.com.br/api/download/requestname?fileName=InstrumentsConsolidatedFile&date={dd}"))
            b = get("https://arquivos.b3.com.br/api/download/?token=" + tok["token"])
            t = b.decode("latin-1")
            ls = t.splitlines()
            keep = ls[:3] + [l for l in ls if re.search(r";[A-Z0-9]{4}3[2459];", l) or "BDR" in l.upper()][:4000]
            open("out/instr.csv", "w").write("\n".join(keep))
            return dd + " " + str(len(ls))
        except Exception as e:
            print("instr", dd, repr(e)[:150])
tenta("instr", instr)
