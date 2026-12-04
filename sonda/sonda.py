"""Sonda temporária: descobre as fontes de dados de FI-Infra e Fiagro. Apagar depois."""
import base64, io, json, re, zipfile, csv, sys, time
import requests
UA = {"User-Agent": "Mozilla/5.0 (investimentoemnumeros.com.br)"}
def b64(d): return base64.b64encode(json.dumps(d).encode()).decode()
def get(u, **kw):
    try:
        r = requests.get(u, headers={**UA, **kw.pop("headers", {})}, timeout=120, **kw); return r.status_code, r.content
    except Exception as e: return 0, str(e).encode()
F = "https://sistemaswebb3-listados.b3.com.br/fundsProxy/fundsCall/"
print("=== 1. tipos de fundo B3 (GetListedFundsSIG)")
for n in range(1, 41):
    s, c = get(F + "GetListedFundsSIG/" + b64({"language": "pt-br", "typeFund": n, "pageNumber": 1, "pageSize": 120}))
    try:
        d = json.loads(c); r = d.get("results") or []
        if r: print(n, (d.get("page") or {}).get("totalRecords"), json.dumps(r[:3], ensure_ascii=False)[:600])
    except Exception: pass
    time.sleep(0.3)
print("=== 2. detalhe e proventos de JURO, KNCA, CDII, BRZP, BOVA por typeFund")
for cod in ["JURO", "KNCA", "CDII", "BRZP", "BTRA"]:
    for n in range(1, 41):
        s, c = get(F + "GetDetailFundSIG/" + b64({"typeFund": n, "identifierFund": cod}))
        if s == 200 and len(c) > 50 and b'"' in c:
            try:
                d = json.loads(c)
                if d and (d.get("detailFund") or d.get("fundName") or d.get("tradingName")):
                    print("DETALHE", cod, n, json.dumps(d, ensure_ascii=False)[:1500]); break
            except Exception: pass
        time.sleep(0.15)
    for n in range(1, 41):
        s, c = get(F + "GetListedSupplementFunds/" + b64({"cnpj": "0", "identifierFund": cod, "typeFund": n}))
        try:
            d = json.loads(c)
            if d and (d.get("cashDividends") or d.get("fund")):
                print("PROV", cod, n, len(d.get("cashDividends") or []), json.dumps((d.get("cashDividends") or [])[:2], ensure_ascii=False)[:500]); break
        except Exception: pass
        time.sleep(0.15)
print("=== 3. Fiagro informe mensal")
s, c = get("https://dados.cvm.gov.br/dados/FIAGRO/DOC/INF_MENSAL/DADOS/inf_mensal_fiagro_202609.zip")
print("status", s, len(c))
if s == 200:
    z = zipfile.ZipFile(io.BytesIO(c))
    for nm in z.namelist():
        t = z.read(nm).decode("latin-1").splitlines()
        print("--", nm, len(t)); print("\n".join(t[:3])[:1500])
        for l in t:
            if re.search(r"KNCA|Kinea|RURA|BRKNCA", l, re.I): print("  >>", l[:700]); break
print("=== 4. Informe diário FI (FI-Infra)")
for arq in ["inf_diario_fi_202611.zip", "inf_diario_fi_202610.zip"]:
    s, c = get("https://dados.cvm.gov.br/dados/FI/DOC/INF_DIARIO/DADOS/" + arq)
    print(arq, s, len(c))
    if s == 200:
        z = zipfile.ZipFile(io.BytesIO(c))
        for nm in z.namelist():
            t = z.read(nm).decode("latin-1").splitlines(); print("--", nm, len(t)); print("\n".join(t[:3]))
        break
print("=== 5. cadastro de fundos (registro classe) — achar JURO11 / CDII11 / KNCA11")
s, c = get("https://dados.cvm.gov.br/dados/FI/CAD/DADOS/registro_fundo_classe.zip")
print("registro", s, len(c))
if s == 200:
    z = zipfile.ZipFile(io.BytesIO(c))
    for nm in z.namelist():
        t = z.read(nm).decode("latin-1").splitlines(); print("--", nm, len(t)); print(t[0][:1500])
        n = 0
        for l in t:
            if re.search(r"SPARTA INFRA|KINEA INFRA|CDII|SPARTA.*DEB", l, re.I) and n < 6: print("  >>", l[:900]); n += 1
print("=== 6. Fundos.NET: busca por nome")
for q in ["SPARTA", "KINEA INFRA"]:
    s, c = get("https://fnet.bmfbovespa.com.br/fnet/publico/listarFundos?term=" + q, headers={"X-Requested-With": "XMLHttpRequest"})
    print(q, s, c[:800])
