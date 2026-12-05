"""Sonda temporária Tesouro: recursos do CKAN e o CSV de preços e taxas. Apagar depois."""
import csv, io, json, sys, collections
sys.path.insert(0, "scripts")
from comum import baixa
d = json.loads(baixa("https://www.tesourotransparente.gov.br/ckan/api/3/action/package_show?id=df56aa42-484a-4a59-8184-7676580c81e3", timeout=120))
for r in d["result"]["resources"]:
    print("REC", r.get("name"), r.get("format"), r.get("url"))
url = next(r["url"] for r in d["result"]["resources"] if (r.get("format") or "").upper() == "CSV")
c = baixa(url, timeout=600)
print("tamanho", len(c))
t = c.decode("latin-1")
linhas = t.splitlines()
print("\n".join(linhas[:4]))
rd = list(csv.DictReader(io.StringIO(t), delimiter=";"))
print(len(rd), rd[0].keys())
tipos = collections.Counter(r[list(r.keys())[0]] for r in rd)
print(tipos)
def iso(x): return x[6:10] + "-" + x[3:5] + "-" + x[0:2]
ult = max(iso(r["Data Base"]) for r in rd)
print("ultima data", ult)
for r in rd:
    if iso(r["Data Base"]) == ult:
        print(r)
for s in (432, 4389, 13522, 1178, 226):
    try:
        print("sgs", s, baixa(f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{s}/dados/ultimos/2?formato=json", timeout=60)[:200])
    except Exception as e:
        print("sgs", s, e)
