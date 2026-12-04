"""Sonda temporária 2: ticker -> CNPJ de FI-Infra e colunas do Fiagro. Apagar depois."""
import base64, io, json, re, zipfile, time
import requests
UA = {"User-Agent": "Mozilla/5.0 (investimentoemnumeros.com.br)"}
def b64(d): return base64.b64encode(json.dumps(d).encode()).decode()
def get(u, **kw):
    try:
        r = requests.get(u, headers={**UA, **kw.pop("headers", {})}, timeout=120, **kw); return r.status_code, r.content
    except Exception as e: return 0, str(e).encode()
F = "https://sistemaswebb3-listados.b3.com.br/fundsProxy/fundsCall/"
print("=== A. Supplement JURO completo (sem a lista de proventos)")
s, c = get(F + "GetListedSupplementFunds/" + b64({"cnpj": "0", "identifierFund": "JURO", "typeFund": 7}))
d = json.loads(c); print({k: (v if not isinstance(v, list) else f"[{len(v)}]") for k, v in d.items()})
print("=== B. Detail variações")
for cod in ["JURO", "KNCA"]:
    for n in [7, 27, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 13, 14, 20, 21, 22, 23, 24, 25, 26, 28, 29, 30, 31, 32, 33]:
        for path in ["GetDetailFundSIG", "GetListedFundsDetails", "GetDetailFund"]:
            s, c = get(F + path + "/" + b64({"typeFund": n, "identifierFund": cod, "cnpj": "0", "language": "pt-br"}))
            if s == 200 and len(c) > 20:
                print(path, cod, n, c[:700]); break
        time.sleep(0.1)
print("=== C. Lista por tipo, variações")
for n in [7, 27, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55]:
    for path in ["GetListedFundsSIG", "GetListFundDownload", "GetListedFunds"]:
        s, c = get(F + path + "/" + b64({"language": "pt-br", "typeFund": n, "pageNumber": 1, "pageSize": 200, "keyword": ""}))
        if s == 200 and len(c) > 40:
            print(path, n, s, len(c), c[:500]); break
    time.sleep(0.1)
print("=== D. Página pública de fundos (para ver qual API ela usa)")
s, c = get("https://sistemaswebb3-listados.b3.com.br/fundsPage/main/7/FII/")
print(s, re.findall(rb'fundsCall/[A-Za-z]+', c)[:20], c[:300])
print("=== E. Fiagro: cabeçalho completo + KNCA")
s, c = get("https://dados.cvm.gov.br/dados/FIAGRO/DOC/INF_MENSAL/DADOS/inf_mensal_fiagro_202610.zip")
print(s)
if s == 200:
    z = zipfile.ZipFile(io.BytesIO(c))
    for nm in z.namelist():
        t = z.read(nm).decode("latin-1").splitlines()
        print("--", nm, len(t)); print(t[0])
        for l in t:
            if "BRKNCACTF" in l or "41745701" in l: print("  >>", l); break
for ano in ["2025"]:
    s, c = get(f"https://dados.cvm.gov.br/dados/FIAGRO/DOC/INF_MENSAL/DADOS/inf_mensal_fiagro_{ano}05.zip"); print("2025-05", s, len(c))
print("=== F. FII informe mensal 2026: Fiagros e FI-Infra aparecem?")
s, c = get("https://dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_2026.zip")
if s == 200:
    z = zipfile.ZipFile(io.BytesIO(c))
    for nm in z.namelist():
        t = z.read(nm).decode("latin-1")
        for isin in ["BRKNCACTF006", "BRRURACTF004", "BRJUROCTF002", "BRCDIICTF012", "BRSNAGCTF", "BRBTRACTF000"]:
            print(nm, isin, isin in t)
print("=== G. Fundos.NET documentos por CNPJ do JURO11 (SPARTA INFRA 42730834000100)")
s, c = get("https://fnet.bmfbovespa.com.br/fnet/publico/pesquisarGerenciadorDocumentosDados?d=0&s=0&l=10&o%5B0%5D%5BdataEntrega%5D=desc&cnpjFundo=42730834000100", headers={"X-Requested-With": "XMLHttpRequest"})
print(s, c[:1200])
s, c = get("https://fnet.bmfbovespa.com.br/fnet/publico/pesquisarGerenciadorDocumentosDados?d=0&s=0&l=5&o%5B0%5D%5BdataEntrega%5D=desc&cnpjFundo=42730834000100&idCategoriaDocumento=14&idTipoDocumento=41", headers={"X-Requested-With": "XMLHttpRequest"})
print("avisos", s, c[:600])
