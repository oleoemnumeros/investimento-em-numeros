"""Sonda temporária: consulta de documentos do RAD da CVM (lista do dia) e alternativas."""
import base64, datetime as dt, json, re, requests
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
B = "https://www.rad.cvm.gov.br/ENET/"
hoje = dt.date.today(); ont = hoje - dt.timedelta(days=3)
f = lambda d: d.strftime("%d/%m/%Y")
r = S.get(B + "frmConsultaExternaCVM.aspx", timeout=60)
print("PAGINA", r.status_code, len(r.text), "captcha" in r.text.lower(), "recaptcha" in r.text.lower())
for m in re.finditer(r"(captcha|ListarDocumentos|periodo|categoria)", r.text, re.I):
    pass
for u in re.findall(r'<script[^>]+src="([^"]+)"', r.text):
    print("JS:", u)
    if "jquery" in u.lower() or "bootstrap" in u.lower():
        continue
    try:
        js = S.get(requests.compat.urljoin(B + "frmConsultaExternaCVM.aspx", u), timeout=60).text
        for m in re.finditer(r"ListarDocumentos|versaoCaptcha|grecaptcha|PopulaCombo", js):
            print("  ...", js[max(0, m.start() - 700): m.start() + 900].replace("\n", " ")[:1600])
            break
    except Exception as e:
        print("  erro", e)
# scripts inline
for s in re.findall(r"<script[^>]*>(.*?)</script>", r.text, re.S):
    if re.search(r"ListarDocumentos|captcha|categoria", s, re.I):
        print("INLINE:", s[:2500].replace("\n", " "))
for sel in re.findall(r'<select[^>]+id="([^"]+)"', r.text):
    print("SELECT", sel)
m = re.search(r'id="cboCategorias".*?</select>', r.text, re.S)
if m: print("CATEG:", re.sub(r"\s+", " ", m[0])[:3000])
H = {"Content-Type": "application/json; charset=utf-8", "X-Requested-With": "XMLHttpRequest", "Referer": B + "frmConsultaExternaCVM.aspx"}
base = {"dataDe": f(ont), "dataAte": f(hoje), "empresa": "", "setorAtividade": "-1", "categoriaEmissor": "-1",
        "situacaoEmissor": "-1", "tipoParticipante": "-1", "dataReferencia": "", "categoria": "EST_-1", "periodo": "2",
        "horaIni": "", "horaFim": "", "palavraChave": "", "ultimaDtRef": "false", "tipoEmpresa": "0", "token": "", "versaoCaptcha": ""}
for extra in ({}, {"categoria": "IPE_-1_-1_-1"}, {"categoria": "-1"}, {"tipoParticipante": "1"}, {"periodo": "0"}):
    p = dict(base, **extra)
    try:
        r2 = S.post(B + "frmConsultaExternaCVM.aspx/ListarDocumentos", data=json.dumps(p), headers=H, timeout=90)
        print("POST", extra, r2.status_code, len(r2.text))
        print("   ", r2.text[:1800].replace("\n", " "))
    except Exception as e:
        print("POST", extra, "erro", e)
r3 = S.head("https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_2026.zip", timeout=60)
print("IPE ZIP", r3.status_code, r3.headers.get("last-modified"))
for ag in ("18", "1", ""):
    q = base64.b64encode(json.dumps({"agency": ag, "dateInitial": (hoje - dt.timedelta(days=1)).isoformat(), "dateFinal": hoje.isoformat()}).encode()).decode()
    u = "https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/CompanyCall/GetListedHeadLines/" + q
    try:
        r4 = S.get(u, timeout=60); print("B3 headlines", ag, r4.status_code, r4.text[:600])
    except Exception as e:
        print("B3", e)
