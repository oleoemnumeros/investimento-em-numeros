"""Sonda temporária: opções no COTAHIST."""
import collections, io, os, zipfile, requests
os.makedirs("out", exist_ok=True)
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0"
U = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_{}.ZIP"
r = S.get(U.format("D04122026"), timeout=120)
print("diario", r.status_code, len(r.content))
open("out/COTAHIST_D04122026.ZIP", "wb").write(r.content)
z = zipfile.ZipFile(io.BytesIO(r.content))
linhas = z.read(z.namelist()[0]).decode("latin-1").splitlines()
print("linhas", len(linhas))
c = collections.Counter((l[24:27], l[10:12]) for l in linhas if l[:2] == "01")
print(sorted(c.items()))
esp = collections.Counter((l[24:27], l[39:49].strip()) for l in linhas if l[:2] == "01" and l[24:27] in ("070", "080"))
print("especi opcoes", esp.most_common(40))
for raiz in ("PETR", "VALE", "BOVA", "ITUB", "IBOV", "BBAS", "PRIO", "AAPL", "SMAL", "BOVV"):
    ls = [l for l in linhas if l[12:16] == raiz]
    print("==", raiz, len(ls))
    for l in ls[:4] + [x for x in ls if x[24:27] in ("070", "080")][:6] + [x for x in ls if "W" in x[12:24]][:4]:
        print("   ", repr(l[:245]))
# nomes com W (semanais)
w = [l[12:24].strip() for l in linhas if l[24:27] in ("070", "080") and "W" in l[16:24]]
print("semanais", len(w), w[:20])
# vencimentos distintos
print("vencimentos", sorted(collections.Counter(l[202:210] for l in linhas if l[24:27] in ("070", "080")).items())[:30])
for ano in ("A2025", "A2026"):
    h = S.head(U.format(ano), timeout=60, allow_redirects=True)
    print(ano, h.status_code, h.headers.get("content-length"))
