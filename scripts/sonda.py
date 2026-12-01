"""Sonda temporária: histórico de proventos e do Ibovespa na B3."""
import base64, json, requests
UA = {"User-Agent": "InvestimentoEmNumeros/1.0"}
def b64(d): return base64.b64encode(json.dumps(d, separators=(",", ":")).encode()).decode()
def get(nome, url):
    try:
        r = requests.get(url, headers=UA, timeout=60)
        print("==", nome, r.status_code, r.text[:900].replace("\n", " "), flush=True)
        return r
    except Exception as e:
        print("==", nome, "ERRO", e, flush=True)
L = "https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/CompanyCall"
r = get("supplement", f"{L}/GetListedSupplementCompany/{b64({'issuingCompany':'VALE','language':'pt-br'})}")
for tn in ("VALE", "VALE S.A.", "Vale"):
    get(f"cash {tn}", f"{L}/GetListedCashDividends/{b64({'language':'pt-br','pageNumber':1,'pageSize':20,'tradingName':tn})}")
get("initial", f"{L}/GetInitialCompanies/{b64({'language':'pt-br','pageNumber':1,'pageSize':5,'company':'VALE'})}")
get("detail", f"{L}/GetDetail/{b64({'codeCVM':'4170','language':'pt-br'})}")
I = "https://sistemaswebb3-listados.b3.com.br/indexStatisticsProxy/IndexCall"
get("ibov anual", f"{I}/GetYearlyStatistics/{b64({'index':'IBOV','language':'pt-br','year':2026})}")
get("ibov portfolio", f"https://sistemaswebb3-listados.b3.com.br/indexProxy/indexCall/GetPortfolioDay/{b64({'language':'pt-br','pageNumber':1,'pageSize':5,'index':'IBOV','segment':'1'})}")
