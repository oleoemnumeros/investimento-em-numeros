import io, zipfile, urllib.request, csv, sys
u = "https://dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_2026.zip"
b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=300).read()
z = zipfile.ZipFile(io.BytesIO(b))
for n in z.namelist():
    print("ARQ", n)
    if "ativo_passivo" in n or "complemento" in n:
        t = z.read(n).decode("latin-1").splitlines()
        print("CAB", t[0])
        r = list(csv.DictReader(t, delimiter=";"))
        alvo = [x for x in r if x.get("Data_Referencia", "").startswith("2026-09") and any(k in (x.get("CNPJ_Fundo_Classe") or "") for k in ("28.548.288", "11.728.688", "26.502.794"))]
        for x in alvo[:3]:
            print("LIN", {k: v for k, v in x.items() if v not in ("", "0", "0.00", "0.0")})
