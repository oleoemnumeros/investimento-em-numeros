"""Sonda temporária: fontes de debêntures. Salva amostras em out/ (vão para o branch sonda-dados)."""
import os, re, requests
os.makedirs("out", exist_ok=True)
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 (investimentoemnumeros.com.br)"
SND = "https://www.debentures.com.br/exploreosnd/consultaadados/"
URLS = {
 "anb_db1204.txt": "https://www.anbima.com.br/informacoes/merc-sec-debentures/arqs/db261204.txt",
 "anb_db1203.txt": "https://www.anbima.com.br/informacoes/merc-sec-debentures/arqs/db261203.txt",
 "anb_page.html": "https://www.anbima.com.br/informacoes/merc-sec-debentures/default.asp",
 "anb_page2.html": "https://www.anbima.com.br/informacoes/merc-sec-debentures/",
 "snd_home.html": "https://www.debentures.com.br/exploreosnd/exploreosnd.asp",
 "snd_carac_e.txt": SND + "emissoesdedebentures/caracteristicas_e.asp?tip_deb=publicas&op_exc=Nada",
 "snd_carac_r.html": SND + "emissoesdedebentures/caracteristicas_r.asp?tip_deb=publicas&op_exc=Nada",
 "snd_carac_f.html": SND + "emissoesdedebentures/caracteristicas_f.asp?tip_deb=publicas",
 "snd_neg_e.txt": SND + "mercadosecundario/precosdenegociacao_e.asp?op_exc=False&emissor=&isin=&ativo=&dt_ini=01/12/2026&dt_fim=04/12/2026",
 "snd_neg_f.html": SND + "mercadosecundario/precosdenegociacao_f.asp",
 "snd_pu_e.txt": SND + "sndemumclique/puhistorico_e.asp?op_exc=False&ativo=PETR16&dt_ini=01/11/2026&dt_fim=04/12/2026&Submit.x=&Submit.y=",
 "snd_pu_f.html": SND + "sndemumclique/puhistorico_f.asp",
 "snd_agenda_f.html": SND + "eventosfinanceiros/agenda_f.asp",
 "snd_agenda_e.txt": SND + "eventosfinanceiros/agenda_e.asp?op_exc=False&emissor=&ativo=&evento=&dt_ini=05/12/2026&dt_fim=31/12/2026",
 "snd_eventos_f.html": SND + "eventosfinanceiros/eventosfinanceiros_f.asp",
 "snd_umclique.html": SND + "sndemumclique/",
 "anbdata.html": "https://data.anbima.com.br/debentures",
 "anbdata_api.json": "https://data.anbima.com.br/web-bff/v1/debentures?page=0&size=20",
}
for nome, u in URLS.items():
    try:
        r = S.get(u, timeout=60)
        b = r.content
        open("out/" + nome, "wb").write(b[:3_000_000])
        print(f"{nome}: {r.status_code} {len(b)} bytes {r.headers.get('content-type')}")
        t = b[:600].decode("latin-1", "replace").replace("\n", " | ")
        print("   ", t[:400])
        if nome.endswith(".html"):
            links = sorted(set(re.findall(r'(?:href|src|action)=["\']([^"\']+)', b.decode("latin-1", "replace"))))
            print("    links:", [l for l in links if re.search(r"asp|txt|xls|csv|api|json", l, re.I)][:80])
    except Exception as e:
        print(nome, "ERRO", e)
