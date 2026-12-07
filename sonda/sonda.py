"""Sonda temporária: amostra crua da lista de documentos do RAD (IPE, últimos dias), em base64 no log."""
import base64, datetime as dt, gzip, json, requests
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
B = "https://www.rad.cvm.gov.br/ENET/"
hoje = dt.date.today()
f = lambda d: d.strftime("%d/%m/%Y")
H = {"Content-Type": "application/json; charset=utf-8", "X-Requested-With": "XMLHttpRequest", "Referer": B + "frmConsultaExternaCVM.aspx"}
S.get(B + "frmConsultaExternaCVM.aspx", timeout=60)
p = {"dataDe": f(hoje - dt.timedelta(days=4)), "dataAte": f(hoje), "empresa": "", "setorAtividade": "-1", "categoriaEmissor": "-1",
     "situacaoEmissor": "-1", "tipoParticipante": "-1", "dataReferencia": "", "categoria": "IPE_-1_-1_-1", "periodo": "2",
     "horaIni": "", "horaFim": "", "palavraChave": "", "ultimaDtRef": "false", "tipoEmpresa": "0", "token": "", "versaoCaptcha": ""}
r = S.post(B + "frmConsultaExternaCVM.aspx/ListarDocumentos", data=json.dumps(p), headers=H, timeout=120)
print("status", r.status_code, len(r.text))
b = base64.b64encode(gzip.compress(r.content)).decode()
for i in range(0, len(b), 8000):
    print(f"RAW{i // 8000:04d}:{b[i:i + 8000]}")
print("FIM")
# um dia só, sem sessão (para ver se precisa do cookie)
p2 = dict(p, dataDe=f(hoje), dataAte=f(hoje))
r2 = requests.post(B + "frmConsultaExternaCVM.aspx/ListarDocumentos", data=json.dumps(p2), headers=dict(H, **{"User-Agent": S.headers["User-Agent"]}), timeout=120)
print("sem sessao", r2.status_code, len(r2.text), r2.text[:300])
