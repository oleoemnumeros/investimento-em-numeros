"""Sonda temporária ETF 2: ETFs no informe diário (nome com ÍNDICE/ETF e cota ≈ preço) e na CDA. Apagar depois."""
import csv, io, json, re, sys, zipfile, collections
sys.path.insert(0, "scripts")
import fiagro_infra as fi
from comum import DADOS, baixa, grava_json, le_json
ativos = le_json(DADOS / "precos" / "ativos.json", {})
precos = {}
for ano in (fi.HOJE.year - 1, fi.HOJE.year):
    for tk, ls in (le_json(DADOS / "precos" / f"{ano}.json.gz", {}) or {}).items():
        a = ativos.get(tk) or {}
        if a.get("bdi") == "14" and (a.get("especie") or "").startswith("CI"):
            precos.setdefault(tk, []).extend(ls)
datas = sorted({l[0] for v in precos.values() for l in v[-80:]})[-60:]
cands = {}
for tk, ls in precos.items():
    n = ativos[tk].get("nome") or ""
    if fi.classe_pelo_nome(n) or n.upper().startswith(("FII ", "FIP")):
        continue
    v = sorted(l[5] for l in ls if l[0] >= datas[0])
    if v and v[len(v) // 2] >= 20000:
        cands[tk] = {"nome": n, "serie": {l[0]: l[4] for l in ls[-40:]}}
cad = fi.cadastro()
tipos = collections.Counter()
etf_c = {}
for c, x in cad.items():
    n = fi.sem_acento(x.get("nome") or "")
    if re.search(r"\bINDICE\b|\bETF\b|INDEX", n) and x.get("situacao") == "Em Funcionamento Normal":
        etf_c[c] = x
print("cadastro com INDICE/ETF:", len(etf_c))
d = None
z = zipfile.ZipFile(io.BytesIO(baixa(fi.DIARIO.format(am="202612"), timeout=300)))
ult = {}
with z.open(z.namelist()[0]) as fb:
    for r in csv.DictReader(io.TextIOWrapper(fb, encoding="latin-1"), delimiter=";"):
        c = fi.so_num(r.get("CNPJ_FUNDO_CLASSE"))
        if c in etf_c:
            tipos[r.get("TP_FUNDO_CLASSE")] += 1
            ult.setdefault(c, {})[r["DT_COMPTC"]] = (float(r["VL_QUOTA"] or 0), float(r["VL_PATRIM_LIQ"] or 0), r["NR_COTST"])
print("no informe diário:", len(ult), tipos)
mapa = {}
for tk, x in sorted(cands.items()):
    res = []
    for c, dias in ult.items():
        comuns = [dd for dd in dias if dd in x["serie"] and dias[dd][0]]
        if not comuns:
            continue
        dd = max(comuns)
        r = x["serie"][dd] / dias[dd][0]
        if abs(r - 1) < 0.03:
            res.append((abs(r - 1), c, round(r, 4), dias[dd][2], dias[dd][1], etf_c[c]["nome"][:60], etf_c[c].get("indicador")))
    res.sort()
    print(tk, x["nome"], "->", res[:3])
    if res:
        mapa[tk] = [r[1] for r in res[:3]]
# CDA: onde estão os ETFs
zc = zipfile.ZipFile(io.BytesIO(baixa("https://dados.cvm.gov.br/dados/FI/DOC/CDA/DADOS/cda_fi_202610.zip", timeout=600)))
print([n for n in zc.namelist()])
alvo = {}
for t in ("BOVA11", "IVVB11", "HASH11", "GOLD11", "SMAL11", "NASD11", "DIVO11", "ISNT11", "B5P211", "IMAB11", "FIXA11", "WRLD11"):
    if t in mapa:
        alvo[fi.fmt_cnpj(mapa[t][0])] = t
for nm in zc.namelist():
    cont = 0
    with zc.open(nm) as fb:
        rd = csv.DictReader(io.TextIOWrapper(fb, encoding="latin-1"), delimiter=";")
        for r in rd:
            c = r.get("CNPJ_FUNDO_CLASSE") or r.get("CNPJ_FUNDO")
            if c in alvo:
                cont += 1
                if cont <= 4:
                    print(nm, alvo[c], {k: v for k, v in r.items() if v and k not in ("DENOM_SOCIAL",)})
    print("==", nm, cont)
grava_json(DADOS / "fii" / "sonda_etf.json", {"mapa": mapa})
