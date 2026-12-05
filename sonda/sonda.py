"""Sonda temporária ETF: CNPJ pela quantidade de cotas, CDA (cda_fiim), carteiras de índices da B3. Apagar depois."""
import base64, csv, io, json, re, sys, time, zipfile
sys.path.insert(0, "scripts")
import fiagro_infra as fi
from comum import DADOS, baixa, grava_json, le_json
out = {}
manual = {}
# 1. candidatos: BDI 14, cota, sem classe de Fiagro/FI-Infra/FII/FIP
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
        cands[tk] = {"nome": n, "vol": v[len(v) // 2], "preco": ls[-1][4], "isin": ativos[tk].get("isin")}
print("candidatos", len(cands))
# 2. CNPJ pela quantidade
ult = None
for am in ["202612", "202611"]:
    try:
        ult = fi.diario(am); print("diario", am); break
    except Exception as e:
        print("diario", am, e)
cad = fi.cadastro()
cotas = {c: v[2] / v[1] for c, v in ult.items() if v[1] and v[2] and v[1] > 0}
mapa = {}
for tk in sorted(cands):
    time.sleep(0.2)
    q = fi.quantidade_b3(tk[:4])
    p = cands[tk]["preco"]
    cs = sorted(((abs(n / q - 1), c) for c, n in cotas.items() if q and abs(n / q - 1) < 0.03 and 0.7 <= p / ult[c][1] <= 1.4))[:3] if q else []
    print(tk, cands[tk]["nome"], "q", q, "->", [(f"{d*100:.2f}%", c, round(p / ult[c][1], 3), ult[c][3], (cad.get(c) or {}).get("nome", "")[:55], (cad.get(c) or {}).get("indicador"), (cad.get(c) or {}).get("anbima")) for d, c in cs])
    if cs:
        mapa[tk] = cs[0][1]
out["mapa"] = mapa
out["cands"] = cands
# 3. CDA
for am in ["202610", "202609"]:
    try:
        z = zipfile.ZipFile(io.BytesIO(baixa(f"https://dados.cvm.gov.br/dados/FI/DOC/CDA/DADOS/cda_fi_{am}.zip", timeout=600)))
    except Exception as e:
        print("cda", am, e); continue
    print("CDA", am, [(n, z.getinfo(n).file_size) for n in z.namelist()])
    for nm in z.namelist():
        if "fiim" not in nm.lower():
            continue
        rows = list(csv.DictReader(io.StringIO(z.read(nm).decode("latin-1")), delimiter=";"))
        print("--", nm, len(rows), list(rows[0].keys()) if rows else None)
        alvo = {fi.fmt_cnpj(mapa[t]): t for t in ("BOVA11", "IVVB11", "HASH11", "GOLD11", "IMAB11", "DIVO11", "SMAL11", "NASD11", "B5P211", "FIXA11") if t in mapa}
        por = {}
        for r in rows:
            c = r.get("CNPJ_FUNDO_CLASSE") or r.get("CNPJ_FUNDO")
            if c in alvo:
                por.setdefault(alvo[c], []).append(r)
        for t, rs in por.items():
            rs.sort(key=lambda r: -float(r.get("VL_MERC_POS_FINAL") or 0))
            print("  ", t, len(rs))
            for r in rs[:6]:
                print("     ", {k: v for k, v in r.items() if v and k not in ("TP_FUNDO_CLASSE", "CNPJ_FUNDO_CLASSE", "DENOM_SOCIAL")})
        out.setdefault("cda", {})[nm] = {t: rs for t, rs in por.items()}
    break
# 4. índices B3
IX = "https://sistemaswebb3-listados.b3.com.br/indexProxy/indexCall/GetPortfolioDay/{}"
for ix in ["SMLL", "IDIV", "IFNC", "IMAT", "UTIL", "IBXX", "IBXL", "ICON", "IEEX", "IGCT", "ISEE", "MLCX", "IVBX", "INDX", "IMOB", "IDVR", "IBHB", "IBLV", "IBEP", "IBEE", "IFIL", "IAGRO"]:
    try:
        q = base64.b64encode(json.dumps({"language": "pt-br", "pageNumber": 1, "pageSize": 120, "index": ix, "segment": "1"}).encode()).decode()
        d = json.loads(baixa(IX.format(q), tentativas=2, timeout=60))
        print("indice", ix, (d.get("page") or {}).get("totalRecords"), (d.get("header") or {}).get("date"), [x["cod"] for x in (d.get("results") or [])[:5]])
    except Exception as e:
        print("indice", ix, e)
    time.sleep(0.3)
# 5. proventos de ETFs
import fiis
for cod in ["DIVD", "NDIV", "NSDV", "DIVO", "BOVA", "ISNT", "IMAB", "FIXA", "GOLD"]:
    try:
        r = fiis.proventos_fundo(cod); print("prov", cod, len(r["dinheiro"]), r["dinheiro"][:2], r.get("acoes_totais"))
    except Exception as e:
        print("prov", cod, e)
grava_json(DADOS / "fii" / "sonda_etf.json", out)
