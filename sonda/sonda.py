"""Sonda temporária: a página de visualização de documentos da CVM."""
import re, requests
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1"
B = "https://www.rad.cvm.gov.br/ENET/"
r = S.get(B + "frmExibirArquivoIPEExterno.aspx?NumeroProtocoloEntrega=1597197", timeout=60)
t = r.text
t = re.sub(r"<link[^>]+>", "", t)
print(t[:6000])
for u in re.findall(r'(?:src|href|action)="([^"]+)"', r.text):
    if "App_Themes" not in u:
        print("URL:", u)
