"""Sonda temporária: fontes de debêntures. Salva amostras em out/ (vão para o branch sonda-dados)."""
import os, re, requests
os.makedirs("out", exist_ok=True)
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 (investimentoemnumeros.com.br)"
SND = "https://www.debentures.com.br/exploreosnd/consultaadados/"
URLS = {
 "anb_db1104.txt": "https://www.anbima.com.br/informacoes/merc-sec-debentures/arqs/db261104.txt",
 "anb_db0602.txt": "https://www.anbima.com.br/informacoes/merc-sec-debentures/arqs/db260602.txt",
 "anb_db251204.txt": "https://www.anbima.com.br/informacoes/merc-sec-debentures/arqs/db251204.txt",
 "anb_db230601.txt": "https://www.anbima.com.br/informacoes/merc-sec-debentures/arqs/db230601.txt",
 "snd_neg_dez.txt": SND + "mercadosecundario/precosdenegociacao_e.asp?op_exc=False&emissor=&isin=&ativo=&dt_ini=12/01/2026&dt_fim=12/04/2026",
 "snd_neg_petr.txt": SND + "mercadosecundario/precosdenegociacao_e.asp?op_exc=False&emissor=&isin=&ativo=PETR16&dt_ini=01/01/2026&dt_fim=12/04/2026",
}
for nome, u in URLS.items():
    try:
        r = S.get(u, timeout=60)
        b = r.content
        open("out/" + nome, "wb").write(b[:8_000_000])
        print(f"{nome}: {r.status_code} {len(b)} bytes {r.headers.get('content-type')}")
        t = b[:600].decode("latin-1", "replace").replace("\n", " | ")
        print("   ", t[:400])
        if nome.endswith(".html"):
            links = sorted(set(re.findall(r'(?:href|src|action)=["\']([^"\']+)', b.decode("latin-1", "replace"))))
            print("    links:", [l for l in links if re.search(r"asp|txt|xls|csv|api|json", l, re.I)][:80])
    except Exception as e:
        print(nome, "ERRO", e)
