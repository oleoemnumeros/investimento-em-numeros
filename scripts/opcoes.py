"""Opções sobre ações, ETFs e BDRs negociadas na B3, a partir do arquivo oficial de cotações (COTAHIST).

O COTAHIST traz, para cada série negociada no dia: código, tipo (compra 070 / venda 080), estilo (o nome resumido termina
em E nas europeias), preço de exercício já ajustado por proventos, vencimento, preços do dia, melhores ofertas de compra e
venda no fechamento, negócios, quantidade e volume. O ISIN da linha da opção é o do ativo-objeto.

Saídas em data/opcoes/:
- dias/AAAA-MM-DD.json.gz: as séries do pregão por ativo-objeto, {ativo: {"S": fechamento, "s": [[código, C/P, A/E, strike,
  vencimento, último, melhor oferta de compra, melhor oferta de venda, negócios, volume R$, formador de mercado]]}}
  (os últimos 12 pregões ficam; mais antigos são apagados);
- hist/AAAA-MM.json.gz: por mês, ativo-objeto e pregão, a volatilidade implícita "no dinheiro" de ~1 mês e o volume de calls e
  puts. Um arquivo por mês: só o mês corrente é reescrito, o que mantém o git leve. Na primeira vez, monta o histórico desde
  janeiro de 2025 com os arquivos anuais.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import zipfile

import opcoes_calc as oc
from comum import DADOS, baixa, grava_json, le_json, log

URL = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_{}.ZIP"
CDI = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.4389/dados?formato=json&dataInicial={}&dataFinal={}"
PASTA = DADOS / "opcoes"
BDI_VISTA = {"02", "14", "34"}   # ações, ETFs, BDRs (lote padrão)
DIAS_GUARDA = 12
DESDE = 2025


def _p(raw, a, b, fat=1):
    v = raw[a:b].strip()
    return round(int(v) / 100 / fat, 4) if v else 0.0


def linhas(conteudo: bytes):
    z = zipfile.ZipFile(io.BytesIO(conteudo))
    with z.open(z.namelist()[0]) as f:
        for raw in io.TextIOWrapper(f, encoding="latin-1"):
            if raw[:2] == "01":
                yield raw


def vista(raw):
    """(data, isin, ticker, fechamento) de uma linha do mercado à vista, ou None."""
    if raw[24:27] != "010" or raw[10:12] not in BDI_VISTA:
        return None
    fat = int(raw[210:217] or 1) or 1
    return f"{raw[2:6]}-{raw[6:8]}-{raw[8:10]}", raw[230:242], raw[12:24].strip(), _p(raw, 108, 121, fat)


def opcao(raw):
    """Linha de opção sobre ação/ETF/BDR (sem índice e sem as linhas de exercício)."""
    tp = raw[24:27]
    if tp not in ("070", "080") or raw[10:12] in ("74", "75"):
        return None
    fat = int(raw[210:217] or 1) or 1
    nom = raw[27:39].split()
    return {"d": f"{raw[2:6]}-{raw[6:8]}-{raw[8:10]}", "isin": raw[230:242], "cod": raw[12:24].strip(), "t": "C" if tp == "070" else "P",
            "e": "E" if nom and nom[0].endswith("E") and len(nom[0]) == 5 else "A", "fm": 1 if "FM" in raw[27:39] else 0,
            "k": _p(raw, 188, 201, fat), "v": f"{raw[202:206]}-{raw[206:208]}-{raw[208:210]}",
            "abe": _p(raw, 56, 69, fat), "max": _p(raw, 69, 82, fat), "min": _p(raw, 82, 95, fat), "ult": _p(raw, 108, 121, fat),
            "bid": _p(raw, 121, 134, fat), "ask": _p(raw, 134, 147, fat), "neg": int(raw[147:152] or 0),
            "q": int(raw[152:170] or 0), "vol": round(int(raw[170:188] or 0) / 100, 2)}


def cdi_hist(d0: str, d1: str) -> dict:
    a = dt.date.fromisoformat(d0)
    b = dt.date.fromisoformat(d1)
    try:
        js = json.loads(baixa(CDI.format(f"{a:%d/%m/%Y}", f"{b:%d/%m/%Y}"), timeout=120))
        return {f"{x['data'][6:]}-{x['data'][3:5]}-{x['data'][:2]}": float(x["valor"]) for x in js}
    except Exception as e:  # noqa: BLE001
        log(f"CDI (BCB): {e}; usando 14% ao ano")
        return {}


def taxa_do_dia(cdi: dict, d: str) -> float:
    ks = [k for k in cdi if k <= d]
    return cdi[max(ks)] if ks else (list(cdi.values())[-1] if cdi else 14.0)


class Agregador:
    """Acumula, por (pregão, ativo-objeto), o volume de calls e puts e as séries perto do dinheiro de ~1 mês."""

    def __init__(self):
        self.agg = {}

    def add(self, o, S):
        if not S:
            return
        a = self.agg.setdefault((o["d"], o["und"]), {"vc": 0.0, "vp": 0.0, "neg": 0, "cand": [], "S": S})
        a["vc" if o["t"] == "C" else "vp"] += o["vol"]
        a["neg"] += o["neg"]
        if o["neg"] >= 2 and 0.9 <= o["k"] / S <= 1.1 and o["v"] > o["d"]:
            du = oc.dias_uteis(dt.date.fromisoformat(o["d"]), dt.date.fromisoformat(o["v"]))
            if 5 <= du <= 70:
                p = oc.preco_ref(o["ult"], o["bid"], o["ask"], o["neg"])
                if p:
                    a["cand"].append((o["t"], o["k"], du, p))

    def metricas(self, cdi: dict) -> dict:
        """{ativo: {pregão: [vi_atm (% a.a.) ou None, volume calls, volume puts, negócios]}}"""
        out = {}
        for (d, und), a in self.agg.items():
            S, vi = a["S"], None
            if a["cand"]:
                r = oc.r_continuo(taxa_do_dia(cdi, d))
                dus = sorted({c[2] for c in a["cand"]}, key=lambda x: abs(x - 21))
                for du in dus[:2]:
                    ivs = []
                    for t in ("C", "P"):
                        cs = [c for c in a["cand"] if c[2] == du and c[0] == t]
                        if cs:
                            c = min(cs, key=lambda c: abs(c[1] - S))
                            v = oc.vol_implicita(t, c[3], S, c[1], du / 252, r)
                            if v:
                                ivs.append(v)
                    if ivs:
                        vi = round(sum(ivs) / len(ivs) * 100, 2)
                        break
            out.setdefault(und, {})[d] = [vi, round(a["vc"]), round(a["vp"]), a["neg"]]
        return out


def processa(conteudo: bytes, ag: Agregador, guardar_dia: dict | None = None):
    """Duas passadas: preços à vista (por ISIN) e depois as opções."""
    spot, tk = {}, {}
    for raw in linhas(conteudo):
        x = vista(raw)
        if x:
            spot[(x[0], x[1])] = x[3]
            tk[(x[0], x[1])] = x[2]
    for raw in linhas(conteudo):
        o = opcao(raw)
        if not o:
            continue
        k = (o["d"], o["isin"])
        if k not in tk:
            continue
        o["und"] = tk[k]
        ag.add(o, spot[k])
        if guardar_dia is not None:
            dia = guardar_dia.setdefault(o["d"], {})
            u = dia.setdefault(o["und"], {"S": spot[k], "s": []})
            u["s"].append([o["cod"], o["t"], o["e"], o["k"], o["v"], o["ult"], o["bid"], o["ask"], o["neg"], round(o["vol"]), o["fm"]])


def main() -> int:
    PASTA.mkdir(parents=True, exist_ok=True)
    (PASTA / "dias").mkdir(exist_ok=True)
    hist_dir = PASTA / "hist"
    hist_dir.mkdir(exist_ok=True)
    antigo = PASTA / "historico.json.gz"
    hist, tocados = None, set()
    if any(hist_dir.glob("*.json.gz")):
        hist = {}
        for f in sorted(hist_dir.glob("*.json.gz")):
            for und, dias in (le_json(f, {}) or {}).items():
                hist.setdefault(und, {}).update(dias)
    elif antigo.exists():   # migração do arquivo único
        hist = le_json(antigo, {})
        tocados = {d[:7] for v in hist.values() for d in v}
    hoje = dt.date.today()
    cdi = cdi_hist(f"{DESDE}-01-01", hoje.isoformat())
    if hist is None:   # primeira vez: histórico desde DESDE com os arquivos anuais
        hist = {}
        for ano in range(DESDE, hoje.year + 1):
            ag = Agregador()
            try:
                log(f"histórico {ano}: baixando o arquivo anual")
                processa(baixa(URL.format(f"A{ano}"), timeout=900), ag)
            except Exception as e:  # noqa: BLE001
                log(f"  anual {ano}: {e}")
                continue
            for und, dias in ag.metricas(cdi).items():
                hist.setdefault(und, {}).update(dias)
                tocados |= {d[:7] for d in dias}
            log(f"  {ano}: {len(ag.agg)} pares pregão/ativo")
    # pregões recentes, um arquivo diário por pregão
    novos = 0
    d = hoje - dt.timedelta(days=21)
    while d <= hoje:
        arq = PASTA / "dias" / f"{d.isoformat()}.json.gz"
        if oc.pregao(d) and not arq.exists():
            try:
                cont = baixa(URL.format(f"D{d:%d%m%Y}"), tentativas=2)
                ag, dia = Agregador(), {}
                processa(cont, ag, dia)
                if dia:
                    grava_json(arq, dia.get(d.isoformat(), {}), gz=True)
                    for und, dias in ag.metricas(cdi).items():
                        hist.setdefault(und, {}).update(dias)
                        tocados |= {d[:7] for d in dias}
                    novos += 1
                    log(f"  pregão {d}: {sum(len(u['s']) for u in dia.get(d.isoformat(), {}).values())} séries")
            except FileNotFoundError:
                pass
        d += dt.timedelta(days=1)
    dias = sorted((PASTA / "dias").glob("*.json.gz"))
    for f in dias[:-DIAS_GUARDA]:
        f.unlink()
    for mes in sorted(tocados):
        parte = {u: {d: x for d, x in sorted(v.items()) if d[:7] == mes} for u, v in sorted(hist.items())}
        grava_json(hist_dir / f"{mes}.json.gz", {u: v for u, v in parte.items() if v}, gz=True)
    if antigo.exists() and tocados:
        antigo.unlink()
    ult = max((max(v) for v in hist.values() if v), default="")
    log(f"Opções: {novos} pregão(ões) novo(s); histórico de {len(hist)} ativos até {ult}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
