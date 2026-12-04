"""Notícias recentes de cada ação e FII, para a página Minha carteira.

Fonte: o RSS de busca do Google Notícias, procurando o código do papel entre aspas ("BBDC4") nos últimos 30 dias.
Guarda só título, veículo, data e link (a página leva o leitor para a notícia no site de origem).
Só fica notícia com o código ou o nome curto da empresa no título (a busca também acha páginas que só citam o código num
canto). O Google limita o número de buscas: cada rodada consulta até --max papéis, começando pelos consultados há mais
tempo, com pausa entre as buscas; se o Google recusar, espera e tenta de novo uma vez, e depois para (os demais ficam
com as notícias da rodada anterior e entram primeiro na próxima).

Uso: python scripts/noticias.py [--max 90]
"""
from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import json
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
ARQ = RAIZ / "data" / "noticias.json"
URL = "https://news.google.com/rss/search?q={q}&hl=pt-BR&gl=BR&ceid=BR:pt-419"
UA = {"User-Agent": "Mozilla/5.0 (compatible; InvestimentoEmNumeros/1.0; +https://investimentoemnumeros.com.br/sobre/)"}
POR_PAPEL = 5
PAUSA = 3.0
APELIDO = {"ITAUUNIBANCO": "ITAÚ", "ITAUSA": "ITAÚSA", "BRASIL": "BANCO DO BRASIL", "AMBEV S/A": "AMBEV", "P.ACUCAR-CBD": "PÃO DE AÇÚCAR",
           "MAGAZ LUIZA": "MAGAZINE LUIZA", "LOJAS RENNER": "RENNER", "SABESP": "SABESP", "COPEL": "COPEL"}
GENERICAS = {"BANCO", "BCO", "CIA", "COMPANHIA", "CONCESSIONARIA", "CENTRAIS", "EMPRESA", "FUNDO", "GRUPO", "SA", "S.A", "S.A.", "BRASIL",
             "BRASILEIRA", "NACIONAL", "INDUSTRIAS", "IND", "PARTICIPACOES", "PARTICIPAÇÕES", "FII", "DE", "DO", "DA"}


def nome_curto(nome: str) -> str:
    """Primeira palavra que identifica a empresa ("BANCO BRADESCO S.A." -> "BRADESCO")."""
    for p in (nome or "").replace(",", " ").split():
        p = p.strip(".()-").upper()
        if len(p) >= 4 and p not in GENERICAS and not p.isdigit():
            return p
    return ""


def relevante(tit: str, tk: str, curto: str) -> bool:
    import re
    t = tit.upper()
    return tk in t or bool(curto and re.search(r"\b" + re.escape(curto) + r"\b", t))


def ler_rss(xml: bytes, tk: str, curto: str = "") -> list:
    """Itens do RSS -> [[data ISO, veículo, título, link]], só os que citam o papel no título, mais novos primeiro."""
    raiz = ET.fromstring(xml)
    out, vistos = [], set()
    for it in raiz.iter("item"):
        tit = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        fonte = (it.findtext("source") or "").strip()
        if fonte and tit.endswith(" - " + fonte):   # o Google põe " - Veículo" no fim do título
            tit = tit[: -len(fonte) - 3].strip()
        try:
            data = email.utils.parsedate_to_datetime(it.findtext("pubDate") or "").date().isoformat()
        except (TypeError, ValueError):
            data = ""
        chave = tit.lower()
        if not tit or not link.startswith("https://") or chave in vistos or not relevante(tit, tk, curto):
            continue
        vistos.add(chave)
        out.append([data, fonte, tit, link])
    out.sort(key=lambda x: x[0], reverse=True)
    return out[:POR_PAPEL]


def tickers() -> dict:
    """{ticker: nome curto} das ações e FIIs com página no site (BDRs ficam de fora: as notícias saem com o código lá de fora)."""
    sys.path.insert(0, str(RAIZ / "scripts"))
    import gerar_site as gs
    import gerar_fii as gf
    B = gs.Base()
    lim = (dt.date.fromisoformat(B.ult_pregao) - dt.timedelta(days=30)).isoformat()
    acoes = [tk for tk in B.tk_emp if not B.tk_emp[tk].startswith("BDR:") and B.serie(tk) and B.serie(tk)[-1][0] >= lim]
    # nome de pregão da B3 ("BRADESCO", "SANEPAR", "TAESA"), que é como a imprensa chama a empresa
    out = {tk: APELIDO.get(n, n) for tk in acoes for n in [((B.ativos.get(tk) or {}).get("nome") or nome_curto(B.emp[B.tk_emp[tk]]["nome"])).strip().upper()]}
    for tk in gf.fiis_com_pagina(B):
        out[tk] = ""   # FII: só pelo código (os nomes são genéricos demais)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=90)
    a = ap.parse_args()
    antigo = json.loads(ARQ.read_text(encoding="utf-8")) if ARQ.exists() else {"tk": {}}
    novo = dict(antigo.get("tk") or {})
    consulta = dict(antigo.get("consulta") or {})
    todos = tickers()
    # quem foi consultado há mais tempo (ou nunca) vai primeiro
    lista = sorted(todos, key=lambda tk: (consulta.get(tk, ""), tk))[: a.max]
    ok, hoje_s = 0, dt.date.today().isoformat()
    s = requests.Session()
    for i, tk in enumerate(lista):
        q = urllib.parse.quote(f'"{tk}" when:30d')
        r = None
        for tentativa in range(2):
            try:
                r = s.get(URL.format(q=q), headers=UA, timeout=30)
            except requests.RequestException as e:
                print(f"{tk}: {e}", flush=True)
                r = None
                break
            if r.status_code not in (429, 503):
                break
            if tentativa == 0:
                print(f"Google recusou em {tk} ({r.status_code}); espera 90 s e tenta de novo.", flush=True)
                time.sleep(90)
        if r is not None and r.status_code in (429, 503):
            print(f"Google recusou de novo; para aqui ({len(lista) - i} ficam para a próxima rodada).", flush=True)
            break
        if r is not None and r.status_code == 200:
            try:
                novo[tk] = ler_rss(r.content, tk, todos[tk])
                consulta[tk] = hoje_s
                ok += 1
            except ET.ParseError:
                pass
        time.sleep(PAUSA)
    hoje = dt.date.today()
    limite = (hoje - dt.timedelta(days=45)).isoformat()   # nada velho fica, mesmo de papel que não foi consultado
    novo = {k: [n for n in v if n[0] >= limite] for k, v in novo.items()}
    novo = {k: v for k, v in novo.items() if v}
    # notícias antigas sem o papel no título (versão anterior do filtro) saem
    novo = {k: [n for n in v if relevante(n[2], k, todos.get(k, ""))] for k, v in novo.items()}
    novo = {k: v for k, v in novo.items() if v}
    consulta = {k: v for k, v in consulta.items() if k in todos}
    ARQ.write_text(json.dumps({"atualizado": hoje.isoformat(), "tk": novo, "consulta": consulta}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Notícias: {ok} de {len(lista)} papéis consultados; {len(novo)} com notícia.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
