"""Sonda temporária: como a CVM entrega os documentos do IPE (BBDC4)."""
import requests
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1"
B = "https://www.rad.cvm.gov.br/ENET/"
for prot, seq in (("1597197", "1121903"), ("1594285", "1118991"), ("1579526", "1104232")):
    for u in (f"{B}frmDownloadDocumento.aspx?Tela=ext&descTipo=IPE&CodigoInstituicao=1&numProtocolo={prot}&numSequencia={seq}&numVersao=1",
              f"{B}frmExibirArquivoIPEExterno.aspx?NumeroProtocoloEntrega={prot}"):
        try:
            r = S.get(u, timeout=60, allow_redirects=True)
            print("==", u[:110]); print("   status", r.status_code, "final", r.url[:110])
            for h in ("content-type", "content-disposition", "content-length"):
                print("  ", h, r.headers.get(h))
            print("   início:", repr(r.content[:160]))
            if b"base64" in r.content[:2000] or r.content[:4] not in (b"%PDF",):
                txt = r.content[:3000].decode("latin-1", "replace")
                import re
                print("   iframes/links:", re.findall(r'(?:src|href)="([^"]+)"', txt)[:10])
        except Exception as e:
            print(u, e)
