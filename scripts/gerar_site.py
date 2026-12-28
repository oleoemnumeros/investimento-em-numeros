"""Gera o site estático do Investimento em Números a partir de data/.

Uso: python scripts/gerar_site.py [--saida docs]
"""
from __future__ import annotations

import argparse
import os
import bisect
import datetime as dt
import html
import json
import math
from decimal import ROUND_HALF_UP, Decimal
import re
import shutil
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "data"
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from comum import le_json  # noqa: E402

BASE = os.environ.get("SITE_BASE", "https://investimentoemnumeros.com.br").rstrip("/")
# Enquanto o site estiver em oleoemnumeros.github.io/investimento-em-numeros/, os links internos precisam desse prefixo.
PREFIXO = os.environ.get("SITE_PREFIXO", "").rstrip("/")
# Hora em que o site foi gerado, no horário de Brasília
try:
    from zoneinfo import ZoneInfo
    _agora = dt.datetime.now(ZoneInfo("America/Sao_Paulo"))
except Exception:   # sem base de fusos: UTC−3
    _agora = dt.datetime.utcnow() - dt.timedelta(hours=3)
GERADO_EM = _agora.strftime("%d/%m/%Y às %Hh%M")
# Contador de visitas (GoatCounter: sem cookies, não precisa de aviso de LGPD)
GOAT = '<script data-goatcounter="https://investimentoemnumeros.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>'
NOME = "Investimento em Números"
ANOS_PRECO = 10
DISPONIVEL_DIAS = 45   # um balanço trimestral é considerado conhecido 45 dias depois do fim do trimestre
# Família em Números (mesmo rodapé dos outros portais): nome, tema, endereço e cor de cada portal
FAMILIA = (("Óleo em Números", "Petróleo e gás", "https://oleoemnumeros.com.br/", "#17758C"),
           ("Comex em Números", "Exportações e importações", "https://comexemnumeros.com.br/", "#1F85D0"),
           ("Voo em Números", "Pontualidade aérea", "https://vooemnumeros.com.br/", "#4FB8EE"),
           ("Economia em Números", "Macroeconomia", "https://economiaemnumeros.com.br/", "#D9A514"),
           ("Imóveis em Números", "Preço real dos imóveis", "https://imoveisemnumeros.com.br/", "#7A52C7"),
           ("Investimento em Números", "Ações e dividendos", "https://investimentoemnumeros.com.br/", "#3FB37F"))


def familia_html() -> str:
    itens = []
    for nome, tema, url, cor in FAMILIA:
        miolo = f'<span class="ponto" style="background:{cor}"></span><span><b>{nome}</b> {tema}</span>'
        itens.append(f'<li>{miolo} <em>você está aqui</em></li>' if nome == NOME else f'<li><a href="{url}">{miolo}</a></li>')
    return ('<div class="familia"><p><b>Família em Números</b> · portais independentes que organizam dados públicos do Brasil · '
            '<a href="https://x.com/familianumeros" rel="noopener" target="_blank">Siga no X</a> · '
            'Instagram: <a href="https://www.instagram.com/familiaemnumeros/" rel="noopener" target="_blank"><b>@familiaemnumeros</b></a> · '
            '<a href="https://www.linkedin.com/company/familiaemnumeros/" rel="noopener" target="_blank">Siga no LinkedIn</a> · <a href="https://apoia.se/familiaemnumeros" rel="noopener" target="_blank" data-goatcounter-click="apoio/rodape-investimento"><b>Apoie a Família em Números</b></a></p>'
            f'<ul>{"".join(itens)}</ul></div>')
NAO_ACIONISTA = re.compile(r"^(outros|a[çc][õo]es em tesouraria|tesouraria|demais|free float)", re.I)
MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")


# ---------------------------------------------------------------- formatação
def esc(t) -> str:
    return html.escape(str(t), quote=True)


def nf(v: float, casas: int = 1) -> str:
    s = f"{v:,.{casas}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def brl(v: float, casas: int = 2) -> str:
    return f"R$ {nf(v, casas)}"


def brl_abrev(v: float) -> str:
    a, s = abs(v), "−" if v < 0 else ""
    for lim, nome in ((1e12, "tri"), (1e9, "bi"), (1e6, "mi"), (1e3, "mil")):
        if a >= lim:
            return f"{s}R$ {nf(a / lim, 1)} {nome}"
    return f"{s}R$ {nf(a, 0)}"


TIPO_PROV = {"JRS CAP PROPRIO": "JCP", "JRS CAP PRÓPRIO": "JCP", "DIVIDENDO": "Dividendo", "RENDIMENTO": "Rendimento", "RESTITUICAO CAPITAL": "Restituição de capital"}


def tipo_prov(t: str) -> str:
    return TIPO_PROV.get((t or "").upper(), (t or "").title())


def pct(v: float | None, casas: int = 1, sinal: bool = False) -> str:
    if v is None:
        return "–"
    return (("+" if v > 0 else "−" if v < 0 else "") if sinal else ("−" if v < 0 else "")) + nf(abs(v), casas) + "%"


def mult(v: float | None, casas: int = 1) -> str:
    return "–" if v is None else nf(v, casas)


def data_br(d: str) -> str:
    if d and d.startswith("9999"):   # a B3 usa 31/12/9999 para pagamento ainda sem data
        return "a definir"
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if d and len(d) >= 10 else (d or "")


def br_iso(d: str) -> str:
    """dd/mm/aaaa -> aaaa-mm-dd (vazio se não der)."""
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", d or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else ""


def num_br(t) -> float | None:
    try:
        return float(str(t).replace(".", "").replace(",", "."))
    except (TypeError, ValueError):
        return None


def slugify(t: str) -> str:
    t = unicodedata.normalize("NFD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:80]


def trimestre_rot(fim: str) -> str:
    m = int(fim[5:7])
    return f"{(m - 1) // 3 + 1}º tri/{fim[2:4]}"


# ---------------------------------------------------------------- dados
def _dias(a, b):
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def link_doc_cvm(link: str) -> str:
    """O download da CVM (frmDownloadDocumento.aspx) manda o PDF como text/html e com o mesmo nome de arquivo para todos os
    documentos da empresa: no celular, aparece como texto ilegível ou abre o arquivo errado. A página de visualização da própria
    CVM abre o PDF num leitor dentro do navegador."""
    m = re.search(r"numProtocolo=(\d+)", link or "")
    return f"https://www.rad.cvm.gov.br/ENET/frmExibirArquivoIPEExterno.aspx?NumeroProtocoloEntrega={m[1]}" if m and "frmDownloadDocumento" in link else link


# documento da CVM que anuncia provento em dinheiro (e o que, apesar das palavras, não anuncia)
PROV_DOC = re.compile(r"capital pr[oó]prio|\bjcp\b|dividend|provento", re.I)   # "juros sob capital próprio" também acontece
PROV_DOC_FORA = re.compile(r"convoca|assembl|pol[ií]tica|reorganiza|incorpora|retifica|prorroga|atualiza", re.I)


def pendentes_html(pend: list, compacto: bool = False) -> str:
    """Linha de aviso: provento anunciado à CVM que ainda não está nos dados da B3."""
    if not pend:
        return ""
    itens = "".join(f'<li><span class="dt">{data_br(x["data"])}</span> <a href="{esc(x["link"])}" rel="nofollow noopener">{esc(x["titulo"])}</a></li>'
                    for x in pend[:3])
    return (f'<div class="pendente"><p><strong>Anunciado pela empresa, aguardando registro na B3.</strong> '
            f'{"" if compacto else "A empresa já publicou na CVM o aviso abaixo; valor, data-com e pagamento entram nesta tabela quando a B3 registrar o provento, em geral em poucos dias úteis."}</p>'
            f'<ul>{itens}</ul></div>')


class Base:
    def __init__(self):
        self.emp = le_json(DADOS / "empresas.json", {})
        self.bal = le_json(DADOS / "balancos.json.gz", {})
        self.docs = le_json(DADOS / "documentos.json.gz", {})
        for _lst in self.docs.values():   # links de download da CVM -> página de visualização (ver link_doc_cvm)
            for _d in _lst:
                _d[-1] = link_doc_cvm(_d[-1])
        self._junta_docs_rad()
        self.acion = le_json(DADOS / "acionistas.json", {})
        self.resumos = {k: v for k, v in (le_json(DADOS / "manuais" / "resumos.json", {}) or {}).items() if not k.startswith("_")}
        self.prov = le_json(DADOS / "proventos.json", {})
        self.ativos = le_json(DADOS / "precos" / "ativos.json", {})
        _ib = le_json(DADOS / "ibovespa.json", {}) or {}
        self.ibov = _ib.get("ativos", {})
        self.ibov_data = _ib.get("data", "")   # data da carteira na B3 (dd/mm/aa)
        self.oper = (le_json(DADOS / "operacional.json", {}) or {}).get("itens", {})
        self._prov_cache = {}
        hoje = dt.date.today()
        self.precos = {}
        for ano in range(hoje.year - ANOS_PRECO, hoje.year + 1):
            for tk, linhas in (le_json(DADOS / "precos" / f"{ano}.json.gz", {}) or {}).items():
                self.precos.setdefault(tk, []).extend(linhas)
        # BDRs: cotação da B3 (arquivo próprio, [data, fechamento, volume]); substitui o que houver nos arquivos de ações (até 2022)
        bd = le_json(DADOS / "bdr" / "bdrs.json", {}) or {}
        self.bdr = bd.get("bdrs", {})
        self.bdr_liq = bd.get("liq_min", 200_000)
        self.ptax = le_json(DADOS / "bdr" / "ptax.json", {}) or {}
        self._ptax_d = sorted(self.ptax)
        for c, p in (le_json(DADOS / "bdr" / "proventos.json", {}) or {}).items():
            self.prov.setdefault(c, p)
        _bx = le_json(DADOS / "bdr" / "bdrx.json", {}) or {}
        self.bdrx, self.bdrx_data = _bx.get("ativos", {}), _bx.get("data", "")
        bdr_tks = {t for v in self.bdr.values() for t in v.get("tickers", [])}
        novos = {}
        for ano in range(hoje.year - ANOS_PRECO, hoje.year + 1):
            for tk, linhas in (le_json(DADOS / "precos" / f"bdr_{ano}.json.gz", {}) or {}).items():
                if tk in bdr_tks:
                    novos.setdefault(tk, []).extend([d, c, c, c, c, v] for d, c, v in linhas)
        self.precos.update(novos)
        for tk in self.precos:
            self.precos[tk].sort(key=lambda l: l[0])
        datas = sorted({l[0] for tk in ("PETR4", "VALE3", "ITUB4", "BBAS3") for l in self.precos.get(tk, [])})
        self.ult_pregao = datas[-1] if datas else ""
        # ticker -> empresa
        self.tk_emp = {}
        for cnpj, e in self.emp.items():
            for t in e["tickers"]:
                self.tk_emp[t["ticker"]] = cnpj
        self.ajustes = {tk: self._fatores_ajuste(tk) for tk in self.tk_emp}
        self._carrega_bdrs()
        self._carrega_fiis()
        self._carrega_etfs()

    def _junta_docs_rad(self):
        """Documentos dos últimos dias pela consulta do RAD (scripts/documentos_rad.py, de hora em hora): a base aberta da CVM
        é semanal, então entra o que ainda não está nela, sem repetir (pelo número de protocolo)."""
        prot = lambda link: (re.search(r"(?:numProtocolo|NumeroProtocoloEntrega)=(\d+)", link or "") or [None, link])[1]
        vistos = {}
        for arq in sorted((DADOS / "documentos" / "dias").glob("*.json")):
            for c, novos in (le_json(arq, {}) or {}).items():
                if c not in vistos:
                    vistos[c] = {prot(x[-1]) for x in self.docs.get(c, [])}
                for x in novos:
                    if prot(x[-1]) not in vistos[c]:
                        vistos[c].add(prot(x[-1]))
                        self.docs.setdefault(c, []).append(x)
        for c in vistos:
            if c in self.docs:
                self.docs[c].sort(key=lambda x: x[0], reverse=True)

    def _carrega_bdrs(self):
        """Cada BDR com página vira uma "empresa" BDR:<código>. Os indicadores usam um papel sintético $<código>:
        preço da BDR ajustado × proporção ÷ dólar PTAX do dia = preço de 1 ação lá fora em US$, e o balanço da SEC em US$."""
        sec = le_json(DADOS / "bdr" / "sec.json.gz", {}) or {}
        for cod, v in self.bdr.items():
            tks = [t for t in v.get("tickers", []) if self.precos.get(t)]
            if not tks:
                continue
            chave = f"BDR:{cod}"
            nome = v.get("nome_sec") or v.get("nome") or cod
            nome = re.sub(r"\s*/[A-Za-z]{2,3}/?\s*$", "", nome).strip()   # "QUALCOMM INC/DE" (estado americano no nome da SEC)
            if nome.isupper():
                nome = re.sub(r"\b(Inc|Corp|Co|Ltd|Plc|Llc|Nv|Sa|Ag|Se)\b", lambda m: m.group(1).upper() if m.group(1) in ("Nv", "Sa", "Ag", "Se", "Llc", "Plc") else m.group(1),
                              nome.title().replace("'S", "'s"))
            sint = "$" + cod
            sv = sec.get(chave) or {}
            cad = sv.get("cadastro") or {}
            info = dict(v, razao=sv.get("razao") or v.get("razao_manual"), razao_como=sv.get("razao_como"), moeda=sv.get("moeda") or "USD",
                        setor_sec=cad.get("setor") or "", sic_desc=cad.get("sic_desc") or "", site=cad.get("site") or "")
            setor = cad.get("setor") or (v.get("subsetor") if "Classific" not in (v.get("subsetor") or "Classific") else "")
            self.emp[chave] = {"nome": nome, "setor": setor or "", "bdr": cod,
                               "tickers": [{"ticker": sint, "classe": "ON", "segmento": ""}], "info": info}
            for t in tks:
                self.tk_emp[t] = chave
                self.ajustes[t] = self._fatores_ajuste(t)
            self.tk_emp[sint] = chave
            self.ajustes[sint] = []
            r = info["razao"]
            if not r or chave not in sec or not self.ptax:
                continue
            self.bal[chave] = sec[chave]
            ref = max(tks, key=lambda t: sum(l[5] for l in self.precos[t][-60:]))
            vol = {l[0]: l[5] for l in self.precos[ref]}
            serie = []
            em_reais = info["moeda"] == "BRL"   # balanço em reais (empresa brasileira listada lá fora): sem conversão
            # Desdobramento lá fora sem desdobramento da BDR: a B3 muda a proporção em vez de desdobrar a BDR.
            # Antes dele, cada BDR valia k vezes menos ações de hoje: a proporção da época era r ÷ k.
            ev = self.ajustes.get(ref) or []
            mudou = []
            for d0, k, d1 in sv.get("desdobramentos") or []:
                if not any(d0 <= d <= d1 and abs(f * k - 1) < 0.1 for d, f in ev):
                    mudou.append((d1, k))
            for d, p in self.serie_ajustada(ref):
                fx = 1.0 if em_reais else self.dolar(d)
                if fx:
                    rr = r
                    for d1, k in mudou:
                        if d < d1:
                            rr /= k
                    x = p * rr / fx
                    serie.append([d, x, x, x, x, vol.get(d, 0.0)])
            self.precos[sint] = serie

    def _carrega_fiis(self):
        """FIIs: cadastro e informes da CVM por CNPJ; cotação e proventos da B3 pelo ticker."""
        fz = le_json(DADOS / "fii" / "fiis.json.gz", {}) or {}
        self.fii = fz.get("fundos", {})
        self.fii_liq = fz.get("liq_min", 20_000)
        self.fii_cols = next(iter(self.fii.values()), {}).get("colunas", [])
        self.fii_tk = {}
        for c, f in self.fii.items():
            for t in f.get("tickers", []):
                if self.precos.get(t):
                    self.fii_tk[t] = c
                    self.ajustes[t] = self._fatores_ajuste(t)
        for cod, p in (le_json(DADOS / "fii" / "proventos.json", {}) or {}).items():
            self.prov.setdefault(cod, p)
        self.fii_docs = le_json(DADOS / "fii" / "docs.json", {}) or {}
        self.fii_rend = le_json(DADOS / "fii" / "rendimentos.json.gz", {}) or {}
        _ix = le_json(DADOS / "fii" / "ifix.json", {}) or {}
        self.ifix, self.ifix_data = _ix.get("ativos", {}), _ix.get("data", "")
        self.fii_corr = {k: v for k, v in (le_json(DADOS / "manuais" / "fii_correcoes.json", {}) or {}).items() if not k.startswith("_")}

    def _carrega_etfs(self):
        """ETFs: grupo, índice e proventos da B3; carteiras dos índices para a composição."""
        ez = le_json(DADOS / "etf" / "etfs.json", {}) or {}
        self.etf = {t: e for t, e in (ez.get("etfs") or {}).items() if self.precos.get(t)}
        for t in self.etf:
            self.ajustes[t] = self._fatores_ajuste(t)
        for cod, p in (le_json(DADOS / "etf" / "proventos.json", {}) or {}).items():
            self.prov.setdefault(cod, p)
        self.etf_ix = le_json(DADOS / "etf" / "indices.json", {}) or {}
        if "IBOV" not in self.etf_ix and self.ibov:
            self.etf_ix["IBOV"] = {"data": getattr(self, "ibov_data", ""), "ativos": self.ibov}
        if "IFIX" not in self.etf_ix and getattr(self, "ifix", None):
            self.etf_ix["IFIX"] = {"data": self.ifix_data, "ativos": self.ifix}

    def dolar(self, d):
        """PTAX de venda do dia (ou do último dia útil antes)."""
        i = bisect.bisect_right(self._ptax_d, d) - 1
        return self.ptax[self._ptax_d[i]] if i >= 0 else None

    def eh_bdr(self, tk):
        return self.tk_emp.get(tk, "").startswith("BDR:")

    # -------- preços
    def serie(self, tk):
        return self.precos.get(tk, [])

    def preco_em(self, tk, d):
        s = self.serie(tk)
        i = bisect.bisect_right(s, [d, math.inf]) - 1
        return s[i][4] if i >= 0 else None

    def ultimo(self, tk):
        s = self.serie(tk)
        return s[-1] if s else None

    def _eventos_acoes(self, tk):
        isin = (self.ativos.get(tk) or {}).get("isin")
        p = self.prov.get(tk[:4]) or {}
        return [e for e in p.get("acoes", []) if e.get("isin") == isin and br_iso(e.get("com") or "")]

    def _fatores_ajuste(self, tk):
        """[(data-com, multiplicador de preço para datas até a data-com)] para desdobramentos, grupamentos e bonificações.
        A B3 informa o fator em %: desdobramento/bonificação de 100% = 1 ação nova para cada 1 (preço ÷ 2);
        grupamento informa o fator de conversão (ex.: 10 ações viram 1 → fator 0,1)."""
        out = []
        for e in self._eventos_acoes(tk):
            f = num_br(e.get("fator"))
            if not f or f <= 0:
                continue
            tipo = (e.get("tipo") or "").upper()
            if tipo not in ("DESDOBRAMENTO", "BONIFICACAO", "GRUPAMENTO"):
                continue
            if tipo == "GRUPAMENTO":
                mult_preco = 1 / f          # ex.: fator 0,1 (10 viram 1) → preços antigos × 10
            else:
                mult_preco = 1 / (1 + f / 100)
            out.append((br_iso(e["com"]), mult_preco))
        out += [x for x in self._saltos_inferidos(tk) if all(abs(_dias(x[0], d)) > 10 for d, _ in out)]
        return sorted(out)

    RAZOES = (2, 3, 4, 5, 6, 8, 10, 20, 25, 50, 100)

    def _saltos_inferidos(self, tk):
        """Desdobramentos e grupamentos que faltam na lista da B3, inferidos da cotação: salto de um pregão para o outro
        perto de uma razão exata (2, 3, 4, 5, 8, 10…), mantido nos 5 pregões seguintes, em ação com volume mediano de
        pelo menos R$ 500 mil por dia e num dia em que o mercado (BOVA11) não variou mais de 5%. Devolve [(último pregão antes do evento, multiplicador para os preços até ele)]."""
        s = self.serie(tk)
        out = []
        for i in range(5, len(s) - 5):
            v0, v1 = s[i - 1][4], s[i][4]
            if not v0 or not v1 or _dias(s[i - 1][0], s[i][0]) > 10:
                continue
            r = v1 / v0
            if 0.62 < r < 1.6:
                continue
            antes = sorted(l[4] for l in s[i - 5:i])[2]
            depois = sorted(l[4] for l in s[i:i + 5])[2]
            if not antes:
                continue
            rm = depois / antes
            perto = lambda x, alvo, tol: abs(x / alvo - 1) < tol
            k = next((k for k in self.RAZOES
                      if (perto(r, 1 / k, 0.06 if k <= 3 else 0.08) and perto(rm, 1 / k, 0.2))
                      or (perto(r, k, 0.06 if k <= 3 else 0.08) and perto(rm, k, 0.2))), None)
            if not k:
                continue
            if sorted(l[5] for l in s[max(0, i - 20):i])[len(s[max(0, i - 20):i]) // 2] < 500_000:
                continue   # pouco negociada: salto não prova evento
            m0, m1 = self.preco_em("BOVA11", s[i - 1][0]), self.preco_em("BOVA11", s[i][0])
            if m0 and m1 and abs(m1 / m0 - 1) > 0.05:
                continue
            out.append((s[i - 1][0], 1 / k if r < 1 else k))
        return out

    def serie_ajustada(self, tk):
        """Fechamentos ajustados por desdobramentos, grupamentos e bonificações (proventos em dinheiro não)."""
        s = self.serie(tk)
        fat = self.ajustes.get(tk) or []
        out = []
        for l in s:
            m = 1.0
            for d, f in fat:
                if l[0] <= d:
                    m *= f
            out.append((l[0], l[4] * m))
        return out

    # -------- proventos
    def classe_b3(self, tk):
        """Classe do ativo como a B3 escreve no histórico de proventos (ON, PN, PNA, PNB, UNT)."""
        suf = re.sub(r"^[A-Z]{4}", "", tk)
        return {"3": "ON", "4": "PN", "5": "PNA", "6": "PNB", "7": "PNC", "8": "PND", "11": "UNT"}.get(suf, "")

    def anuncios_pendentes(self, cnpj, hoje=None, janela=15):
        """Avisos e fatos relevantes de dividendos/JCP que a empresa já entregou à CVM, mas que ainda não aparecem nos
        proventos da B3. A B3 leva alguns dias para registrar o provento (em dezembro de 2026, perto de uma semana); a CVM
        publica no mesmo dia. Não lemos valor nem datas do documento: só avisamos que existe e apontamos para ele.
        Considera coberto quando a B3 já tem um provento aprovado até 7 dias antes do documento (o aviso costuma sair junto
        com a aprovação, ou logo depois). Depois de 15 dias o aviso some: a essa altura a B3 já registrou o que havia, e o
        que sobra costuma ser aviso sobre provento antigo (data de pagamento, por exemplo)."""
        hoje = hoje or self.ult_pregao
        lim = (dt.date.fromisoformat(hoje) - dt.timedelta(days=janela)).isoformat()
        prefixos = {t["ticker"][:4] for t in (self.emp.get(cnpj) or {}).get("tickers", [])}
        aprov = ""
        for c in prefixos:
            p = self.prov.get(c) or {}
            for x in p.get("dinheiro", []) + p.get("historico", []):
                aprov = max(aprov, br_iso(x.get("aprovado") or ""))
        out, vistos = [], set()
        for d in self.docs.get(cnpj) or []:
            d_ent, cat, tipo, esp, assunto, link = d
            if d_ent[:10] < lim or cat not in ("Aviso aos Acionistas", "Fato Relevante", "Comunicado ao Mercado"):
                continue
            txt = f"{tipo} {esp} {assunto}"
            if not PROV_DOC.search(txt) or PROV_DOC_FORA.search(txt):
                continue
            if aprov and aprov >= (dt.date.fromisoformat(d_ent[:10]) - dt.timedelta(days=7)).isoformat():
                continue
            if (d_ent[:10], assunto) in vistos:
                continue
            vistos.add((d_ent[:10], assunto))
            out.append({"data": d_ent[:10], "cat": cat, "titulo": assunto or tipo or cat, "link": link})
        return sorted(out, key=lambda x: x["data"], reverse=True)

    def proventos(self, tk):
        """Proventos em dinheiro da ação: os recentes (com data de pagamento) e o histórico desde a listagem."""
        if tk in self._prov_cache:
            return self._prov_cache[tk]
        isin = (self.ativos.get(tk) or {}).get("isin")
        p = self.prov.get(tk[:4]) or {}
        out, vistos = [], set()
        for x in p.get("dinheiro", []):
            if x.get("isin") != isin:
                continue
            v = num_br(x.get("valor"))
            com = br_iso(x.get("com") or "")
            if v is None or not com:
                continue
            out.append({"tipo": x.get("tipo") or "", "com": com, "pag": br_iso(x.get("pagamento") or ""), "valor": v})
            vistos.add((com, round(v, 6)))
        cl = self.classe_b3(tk)
        for x in p.get("historico", []):
            c = (x.get("classe") or "").upper()
            if not cl or not (c == cl or (cl == "UNT" and c.startswith("UNT"))):
                continue
            v = num_br(x.get("valor"))
            com = br_iso(x.get("com") or "")
            cotas = num_br(x.get("cotas")) or 1
            if v is None or not com:
                continue
            v = v / cotas
            if (com, round(v, 6)) in vistos:
                continue
            vistos.add((com, round(v, 6)))
            out.append({"tipo": x.get("tipo") or "", "com": com, "pag": "", "valor": v})
        out.sort(key=lambda x: x["com"], reverse=True)
        self._prov_cache[tk] = out
        return out

    def dy12(self, tk, d=None):
        d = d or self.ult_pregao
        ini = (dt.date.fromisoformat(d) - dt.timedelta(days=365)).isoformat()
        # restituição de capital devolve parte do capital: não entra no dividend yield
        tot = sum(x["valor"] for x in self.proventos(tk) if ini < x["com"] <= d and not str(x.get("tipo", "")).startswith(("REST", "AMORT")))
        p = self.preco_em(tk, d)
        return (tot, tot / p * 100) if p else (tot, None)


# ---------------------------------------------------------------- indicadores
def quartos(q: dict):
    """Trimestres em ordem, como lista de (fim, valores)."""
    return sorted(q.items())


def ltm(q: dict, ate: str):
    """Soma dos 4 trimestres que terminam no último trimestre <= ate, se forem consecutivos."""
    lst = [x for x in quartos(q) if x[0] <= ate]
    if len(lst) < 4:
        return None, None
    ult = lst[-4:]
    ds = [dt.date.fromisoformat(f) for f, _ in ult]
    for a, b in zip(ds, ds[1:]):
        if not 80 <= (b - a).days <= 115:   # 115: algumas empresas americanas têm um trimestre de 16 semanas
            return None, None
    soma = {}
    for _, v in ult:
        for k, x in v.items():
            soma[k] = soma.get(k, 0) + x
    return ult[-1][0], soma


def ultimo_ate(d: dict, ate: str):
    ks = [k for k in d if k <= ate]
    return (max(ks), d[max(ks)]) if ks else (None, None)


def escala_acoes(B: Base, cnpj: str, ac: dict | None):
    """Algumas empresas informam a quantidade de ações em milhares no ITR; a B3 dá o total em unidades e serve de régua."""
    if not ac:
        return ac
    tot = ac.get("on", 0) + ac.get("pn", 0)
    b3 = None
    for t in B.emp[cnpj]["tickers"]:
        b3 = num_br((B.prov.get(t["ticker"][:4]) or {}).get("acoes_totais"))
        if b3:
            break
    if tot and b3 and 300 < b3 / tot < 3000:
        return {k: v * 1000 for k, v in ac.items()}
    return ac


EVENTOS_ACOES = {"BONIFICACAO": "Bonificação em ações", "DESDOBRAMENTO": "Desdobramento", "GRUPAMENTO": "Grupamento"}


def serie_acoes(B: Base, cnpj: str) -> list:
    """[(fim do trimestre, total de ações, ações em tesouraria)] dos ITR/DFP, em unidades. Cada trimestre é corrigido
    à parte quando veio em milhares (régua: total da B3 hoje, ou o último trimestre se a B3 não tiver o dado)."""
    ac = (B.bal.get(cnpj) or {}).get("acoes") or {}
    pts = [(d, x.get("on", 0) + x.get("pn", 0), x.get("on_tes", 0) + x.get("pn_tes", 0)) for d, x in sorted(ac.items())]
    pts = [p for p in pts if p[1] > 0]
    if len(pts) < 2:
        return []
    ref = None
    for t in B.emp[cnpj]["tickers"]:
        ref = num_br((B.prov.get(t["ticker"][:4]) or {}).get("acoes_totais"))
        if ref:
            break
    ref = ref or pts[-1][1]
    out = []
    for d, tot, tes in pts:
        m = 1000 if 300 < ref / tot < 3000 else 1
        out.append((d, tot * m, tes * m))
    if not (1 / 300 < ref / out[-1][1] < 300) or any(not (1 / 300 < out[i][1] / out[i - 1][1] < 300) for i in range(1, len(out))):
        return []   # escala que a régua não resolve: melhor não mostrar do que mostrar um degrau falso
    return out


def eventos_acoes(B: Base, cnpj: str) -> list:
    """Bonificações, desdobramentos e grupamentos da B3: [(data-com ISO, tipo)]."""
    out = set()
    for t in B.emp[cnpj]["tickers"]:
        for x in (B.prov.get(t["ticker"][:4]) or {}).get("acoes") or []:
            tipo = EVENTOS_ACOES.get((x.get("tipo") or "").upper())
            if tipo and x.get("com") and "/" in x["com"]:
                d, mm, a = x["com"].split("/")
                out.add((f"{a}-{mm}-{d}", tipo))
    return sorted(out)


def qtd_acoes(v: float, de: bool = False) -> str:
    """'12,89 bilhões', '155,8 milhões', '295.669'; com de=True: '... de ações' ou '70 ações'."""
    if v >= 1e9:
        t = f"{nf(v / 1e9, 2)} {'bilhão' if v < 2e9 else 'bilhões'}"
    elif v >= 1e6:
        t = f"{nf(v / 1e6, 1)} {'milhão' if v < 2e6 else 'milhões'}"
    else:
        return nf(v, 0) + (" ações" if de else "")
    return t + (" de ações" if de else "")


COR_CIRC, COR_TES = "#1F4E79", "#e07b00"


def svg_acoes_tesouraria(sr, tk, escala, w=640, h=320):
    """Barras empilhadas por trimestre (em circulação + em tesouraria = total), as duas na mesma unidade e no mesmo eixo,
    que começa em zero; a % em tesouraria vai numa linha com eixo próprio, à direita."""
    unid = "bilhões" if escala == 1e9 else "milhões"
    tem_tes = any(t for _, _, t in sr)
    n = len(sr)
    lo, hi, marcas, casas = escala_y(0, max(t for _, t, _ in sr) / escala, n=4, zero=True)
    pcts = [s / t * 100 for _, t, s in sr]
    PL, PR, PT, PB = 84, 76 if tem_tes else 12, 26, 58
    larg = (w - PL - PR) / n
    y = lambda v: PT + (h - PT - PB) * (1 - (v - lo) / (hi - lo))
    g = ""
    for v in marcas:
        g += (f'<line x1="{PL}" y1="{y(v):.1f}" x2="{w - PR}" y2="{y(v):.1f}" stroke="#e3e9ef"/>'
              f'<text x="{PL - 8}" y="{y(v) + 5:.1f}" text-anchor="end">{nf(v, casas) if v else "0"}</text>')
    if tem_tes:
        # eixo da % com marcas redondas, alinhadas com as linhas de grade do eixo da esquerda
        K = len(marcas) - 1
        ppasso = next(p for p in (0.05, 0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 5, 10, 20, 25, 50) if p * K >= max(pcts) * 1.03)
        phi = ppasso * K
        pmarcas = [ppasso * k for k in range(K + 1)]
        pcasas = 0 if ppasso >= 1 else (1 if ppasso in (0.1, 0.2, 0.5) else 2)
        yp = lambda v: PT + (h - PT - PB) * (1 - v / phi)
        for m in pmarcas:
            g += f'<text x="{w - PR + 8}" y="{yp(m) + 5:.1f}" text-anchor="start" style="fill:{COR_TES}">{nf(m, pcasas)}%</text>'
    esp = max(larg * 0.22, 0.6)
    datas = [(dt.date.fromisoformat(d) + dt.timedelta(days=1)).isoformat() for d, _, _ in sr]
    for i, (d, t, s) in enumerate(sr):
        x0 = PL + i * larg + esp / 2
        lw = max(larg - esp, 0.8)
        dica = (f"{data_br(d)}: {qtd_acoes(t, True)} no total; {qtd_acoes(s) if s else 'nenhuma'} em tesouraria"
                + (f" ({pct(s / t * 100, 2)} do total)" if s else ""))
        g += f'<g><title>{esc(dica)}</title>'
        g += f'<rect x="{x0:.1f}" y="{y((t - s) / escala):.1f}" width="{lw:.1f}" height="{max(y(0) - y((t - s) / escala), 0.8):.1f}" fill="{COR_CIRC}"/>'
        if s:
            g += f'<rect x="{x0:.1f}" y="{y(t / escala):.1f}" width="{lw:.1f}" height="{max(y((t - s) / escala) - y(t / escala), 1.5):.1f}" fill="{COR_TES}"/>'
        g += '</g>'
    ult = -99
    for i, rot in marcas_x(datas):
        cx = PL + i * larg + larg / 2
        if cx - ult < 60 or cx > w - PR - 16:
            continue
        ult = cx
        g += f'<line x1="{cx:.1f}" y1="{h - PB}" x2="{cx:.1f}" y2="{h - PB + 5}" stroke="#c5d0da"/><text x="{cx:.1f}" y="{h - PB + 25}" text-anchor="middle">{rot}</text>'
    if tem_tes:
        cxs = [PL + i * larg + larg / 2 for i in range(n)]
        tr = "".join(("L" if i else "M") + f"{cxs[i]:.1f} {yp(p):.1f}" for i, p in enumerate(pcts))
        g += (f'<path d="{tr}" fill="none" stroke="#fff" stroke-width="5" stroke-linejoin="round" opacity=".85"/>'
              f'<path d="{tr}" fill="none" stroke="{COR_TES}" stroke-width="2.2" stroke-linejoin="round" stroke-dasharray="5 3"/>'
              f'<circle cx="{cxs[-1]:.1f}" cy="{yp(pcts[-1]):.1f}" r="4" fill="{COR_TES}" stroke="#fff" stroke-width="1.5"/>'
              f'<text x="{cxs[-1]:.1f}" y="{yp(pcts[-1]) - 10:.1f}" text-anchor="end" style="fill:{COR_TES};font-weight:700;paint-order:stroke;stroke:#fff;stroke-width:5px;stroke-linejoin:round">{pct(pcts[-1], 2)}</text>')
        cy = PT + (h - PT - PB) / 2
        g += f'<text class="tit-eixo" x="{w - 10}" y="{cy:.1f}" text-anchor="middle" transform="rotate(90 {w - 10} {cy:.1f})" style="fill:{COR_TES}">% em tesouraria</text>'
    g += titulos_eixos(w, h, PL, PR, PT, PB, f"Ações ({unid})", "Fim do trimestre")
    leg = (f'<p class="leg-graf"><span><i style="background:{COR_CIRC};height:10px;width:10px"></i>Em circulação</span>'
           + (f'<span><i style="background:{COR_TES};height:10px;width:10px"></i>Em tesouraria</span>'
              f'<span><i style="background:{COR_TES}"></i>% do total em tesouraria (eixo da direita)</span>' if tem_tes else "") + '</p>')
    return (leg + f'<svg class="graf" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(f"Ações de {tk} trimestre a trimestre, em {unid} de ações: total, em tesouraria e % em tesouraria")}">{g}</svg>')


def secao_acoes_tesouraria(B: Base, tk: str, cnpj: str) -> str:
    """Quantidade total de ações e ações em tesouraria trimestre a trimestre: recompra, cancelamento, emissão, bonificação."""
    sr = serie_acoes(B, cnpj)
    if not sr:
        return ""
    ev = eventos_acoes(B, cnpj)
    tem_tes = any(t for _, _, t in sr)
    escala = 1e9 if max(t for _, t, _ in sr) >= 1e9 else 1e6
    graf = svg_acoes_tesouraria(sr, tk, escala)
    linhas = []
    for (d0, t0, s0), (d1, t1, s1) in zip(sr, sr[1:]):
        dT, dS = t1 - t0, s1 - s0
        ruido = t0 * 1e-5   # diferenças de arredondamento entre um formulário e outro
        dT, dS = (0 if abs(dT) < ruido else dT), (0 if abs(dS) < ruido else dS)
        if not dT and not dS:
            continue
        cancel_da_tes = dT < 0 and dS < 0 and abs(dS - dT) <= 0.05 * abs(dT)
        o = []
        evq = [tp for de, tp in ev if d0 < de <= d1]
        if evq and dT and s0:
            # desdobramento, grupamento e bonificação também mexem nas ações em tesouraria, na mesma proporção: isso não é recompra
            dS = s1 - s0 * t1 / t0
            dS = 0 if abs(dS) < ruido else dS
        if evq and dT:
            o.append(f'{" e ".join(sorted(set(evq)))}: {"+" if dT > 0 else "−"}{qtd_acoes(abs(dT), True)}')
        elif dT < 0:
            o.append(f"Cancelamento de {qtd_acoes(-dT, True)}" + (" que estavam em tesouraria" if cancel_da_tes else ""))
        elif dT > 0:
            o.append(f"Mais {qtd_acoes(dT, True)} (emissão ou bonificação)")
        if dS > 0:
            o.append(f"Tesouraria +{qtd_acoes(dS)} (recompra)")
        elif dS < 0 and not cancel_da_tes:
            o.append(f"Tesouraria −{qtd_acoes(-dS)} (cancelamento, venda ou entrega a executivos)")
        linhas.append(f'<tr><td>{data_br(d1)}</td><td class="nm">{"; ".join(o)}</td><td>{qtd_acoes(t1)}</td><td>{qtd_acoes(s1) if s1 else "0"}</td></tr>')
    tab = ""
    if linhas:
        lin = list(reversed(linhas))
        vis, resto = lin[:8], lin[8:]
        cabt = '<thead><tr><th>Trimestre</th><th class="nm">O que mudou</th><th>Total</th><th>Tesouraria</th></tr></thead>'
        tab = f'<h3>O que mudou, trimestre a trimestre</h3><div class="tw"><table class="tb">{cabt}<tbody>{"".join(vis)}</tbody></table></div>'
        if resto:
            tab += f'<details><summary>Ver os {len(resto)} trimestres anteriores</summary><div class="tw"><table class="tb">{cabt}<tbody>{"".join(resto)}</tbody></table></div></details>'
    d_ini, t_ini, _ = sr[0]
    d_fim, t_fim, s_fim = sr[-1]
    var = (t_fim / t_ini - 1) * 100
    resumo = (f'Em {data_br(d_fim)}, a empresa tinha <strong>{qtd_acoes(t_fim, True)}</strong>'
              + (f', das quais {qtd_acoes(s_fim)} em tesouraria ({pct(s_fim / t_fim * 100, 2)} do total)' if s_fim else ", nenhuma em tesouraria")
              + f'. Desde {data_br(d_ini)}, o total {"caiu" if var < -0.05 else "subiu" if var > 0.05 else "ficou estável"}'
              + (f' {nf(abs(var), 1)}%' if abs(var) > 0.05 else "") + ".")
    return (f'<section class="cd"><h2>Quantidade de ações e ações em tesouraria</h2><p>{resumo}</p>'
            f'<p class="sm">Ações em tesouraria são as que a própria empresa recomprou e guarda: sobem com a recompra e caem quando ela cancela, vende ou entrega as ações '
            f'a executivos. O cancelamento reduz o total de ações, e cada acionista passa a ter uma fatia maior da empresa. Emissões e bonificações aumentam o total. '
            f'Ações ON e PN somadas, no fim de cada trimestre. Cada barra é o total de ações; a parte laranja, no topo, é a que está em tesouraria. '
            f'A linha mostra quanto do total está em tesouraria, em %, no eixo da direita. Passe o dedo ou o mouse numa barra para ver os números.</p>'
            f'{graf}{tab}'
            f'<p class="sm">Fonte: composição do capital nos formulários trimestrais (ITR) e anuais (DFP) entregues à CVM; bonificações, desdobramentos e grupamentos: B3.</p></section>')


def valor_mercado(B: Base, cnpj: str, data: str, acoes: dict):
    """Soma por classe: preço da classe × ações em circulação da classe."""
    e = B.emp[cnpj]
    por_classe = {}
    tks = [(t["ticker"], t["classe"]) for t in e["tickers"] if t["classe"] != "UNIT"]
    if not tks:   # só a unit consta no cadastro: usa as ações ON e PN negociadas com o mesmo código (ex.: KLBN3 e KLBN4)
        raiz = e["tickers"][0]["ticker"][:4]
        tks = [(raiz + "3", "ON"), (raiz + "4", "PN")]
    for tk, classe in tks:
        t = {"ticker": tk, "classe": classe}
        s = B.serie(t["ticker"])
        if not s:
            continue
        p = B.preco_em(t["ticker"], data)
        if p is None:
            continue
        vol = sum(l[5] for l in s[-60:])
        if t["classe"] not in por_classe or vol > por_classe[t["classe"]][1]:
            por_classe[t["classe"]] = (p, vol)
    if not por_classe or not acoes:
        return None
    on = max(acoes.get("on", 0) - acoes.get("on_tes", 0), 0)
    pn = max(acoes.get("pn", 0) - acoes.get("pn_tes", 0), 0)
    p_on = (por_classe.get("ON") or por_classe.get("PN"))[0]
    p_pn = (por_classe.get("PN") or por_classe.get("ON"))[0]
    v = on * p_on + pn * p_pn
    return v if v > 0 else None


def indicadores(B: Base, cnpj: str, data: str, disponivel: bool = True):
    """Indicadores na data, com o último balanço conhecido nela (fim do trimestre + 45 dias, se disponivel=True)."""
    b = B.bal.get(cnpj) or {}
    corte = (dt.date.fromisoformat(data) - dt.timedelta(days=DISPONIVEL_DIAS)).isoformat() if disponivel else data
    fim, s = ltm(b.get("q") or {}, corte)
    if not fim:
        return None
    _, bal = ultimo_ate(b.get("bal") or {}, fim)
    _, ac = ultimo_ate(b.get("acoes") or {}, data)
    if not ac:
        _, ac = ultimo_ate(b.get("acoes") or {}, "9999")
    ac = escala_acoes(B, cnpj, ac)
    vm = valor_mercado(B, cnpj, data, ac)
    if not vm or not bal:
        return None
    fin = b.get("fin")
    luc = s.get("lucro_ctrl", s.get("lucro"))
    pl = bal.get("pl_ctrl", bal.get("pl"))
    out = {"fim": fim, "vm": vm, "lucro": luc, "receita": s.get("receita"), "pl": pl, "fin": fin,
           "pl_x": vm / luc if luc and luc > 0 else None,
           "pvp": vm / pl if pl and pl > 0 else None,
           "roe": luc / pl * 100 if luc is not None and pl and pl > 0 else None,
           "ml": luc / s["receita"] * 100 if luc is not None and s.get("receita") else None}
    if not fin:
        ebitda = s.get("ebit", 0) + s.get("da", 0) if "ebit" in s else None
        dl = bal.get("divida", 0) - bal.get("caixa", 0)
        out.update({"ebitda": ebitda, "dl": dl,
                    "ev_ebitda": (vm + dl) / ebitda if ebitda and ebitda > 0 else None,
                    "dl_ebitda": dl / ebitda if ebitda and ebitda > 0 else None,
                    "mebitda": ebitda / s["receita"] * 100 if ebitda is not None and s.get("receita") else None})
    return out


_CACHE_HIST = {}


def historico_pl(B: Base, cnpj: str, anos: int = 5):
    """P/L, P/VP, EV/EBITDA e Dív. líq./EBITDA no último pregão de cada mês."""
    if (cnpj, anos) not in _CACHE_HIST:
        _CACHE_HIST[(cnpj, anos)] = _historico_pl(B, cnpj, anos)
    return _CACHE_HIST[(cnpj, anos)]


def _historico_pl(B: Base, cnpj: str, anos: int = 5):
    tk = principal(B, cnpj)
    s = B.serie(tk)
    if not s:
        return []
    fins = {}
    for l in s:
        fins[l[0][:7]] = l[0]
    lim = (dt.date.fromisoformat(B.ult_pregao) - dt.timedelta(days=365 * anos)).isoformat()
    for a, b in zip(s, s[1:]):   # mais de 6 meses sem negócio: o que veio antes pode ser outra empresa com o mesmo código
        if (dt.date.fromisoformat(b[0]) - dt.date.fromisoformat(a[0])).days > 180 and b[0] > lim:
            lim = b[0]
    out = []
    for m, d in sorted(fins.items()):
        if d < lim:
            continue
        i = indicadores(B, cnpj, d)
        if i:
            out.append((d, i["pl_x"], i["pvp"], i.get("ev_ebitda"), i.get("dl_ebitda")))
    return out


def principal(B: Base, cnpj: str) -> str:
    """Ticker mais negociado da empresa nos últimos 60 pregões."""
    tks = [t["ticker"] for t in B.emp[cnpj]["tickers"] if B.serie(t["ticker"])]
    if not tks:
        return B.emp[cnpj]["tickers"][0]["ticker"]
    return max(tks, key=lambda t: sum(l[5] for l in B.serie(t)[-60:]))


# ---------------------------------------------------------------- html
CSS_V = "40"


# Abas Ações · FIIs · BDRs no topo dos rankings e dos filtros: troca o tipo de investimento sem voltar ao menu.
ABAS_TIPO = {"rankings": (("Ações", "/rankings/"), ("FIIs", "/fiis/rankings/"), ("BDRs", "/bdrs/rankings/"), ("ETFs", "/etfs/rankings/")),
             "filtro": (("Ações", "/filtro/"), ("FIIs", "/fiis/filtro/"), ("Fiagros", "/fiagros/filtro/"), ("FI-Infra", "/fi-infra/filtro/"), ("BDRs", "/bdrs/filtro/"), ("ETFs", "/etfs/filtro/"), ("Debêntures", "/debentures/filtro/"))}
FUNDOS_BASES = ("/fiis/", "/fiagros/", "/fi-infra/", "/bdrs/", "/etfs/", "/debentures/")
ABAS_FUNDOS = (("FIIs", "/fiis/"), ("Fiagros", "/fiagros/"), ("FI-Infra", "/fi-infra/"))


def abas_tipo(caminho: str) -> str:
    if caminho in ("/fiis/", "/fiagros/", "/fi-infra/"):   # páginas iniciais dos fundos: troca FII, Fiagro e FI-Infra
        itens = "".join(f'<a href="{u}"{" aria-current=\"page\"" if u == caminho else ""}>{n}</a>' for n, u in ABAS_FUNDOS)
        return f'<nav class="abas-tipo" aria-label="FIIs, Fiagros ou FI-Infra">{itens}</nav>'
    secao = "filtro" if caminho.endswith("/filtro/") else "rankings" if "/rankings/" in caminho else None
    if not secao:
        return ""
    atual = next((b for b in FUNDOS_BASES if caminho.startswith(b)), "/")
    itens = []
    for nome, url in ABAS_TIPO[secao]:
        on = (url.startswith(atual) if atual != "/" else not url.startswith(FUNDOS_BASES))
        itens.append(f'<a href="{url}"{" aria-current=\"page\"" if on else ""}>{nome}</a>')
    rot = "Rankings de" if secao == "rankings" else "Filtrar"
    return f'<nav class="abas-tipo" aria-label="{rot} ações, FIIs ou BDRs">{"".join(itens)}</nav>'


def fora_do_google(caminho: str) -> bool:
    """Páginas de cada debênture e das opções de cada ativo: ficam no site, mas com noindex e fora do sitemap (11/12/2026).
    Eram ~1.300 páginas do mesmo molde, com zero clique; o Comex caiu na atualização de spam do Google de 8-9/12/2026 por
    conteúdo em escala. Os índices (/debentures/, /debentures/isentas/, /opcoes/, simulador...) continuam no Google.
    Endereço individual = tem dígito no código (aegpa0, petr4); os índices são palavras."""
    return bool(re.fullmatch(r"/(debentures|opcoes)/[a-z0-9-]*\d[a-z0-9-]*/", caminho))


def pagina(B, caminho, titulo, desc, corpo, ativo=""):
    abas = abas_tipo(caminho)
    if abas and caminho in ("/fiis/", "/fiagros/", "/fi-infra/"):
        corpo = abas + corpo
    elif abas:  # nos rankings e filtros, o menu marca a seção (o tipo fica nas abas)
        corpo = abas + corpo
        ativo = "/filtro/" if caminho.endswith("/filtro/") else "/rankings/"
    ativo = "/" if ativo in ("/acoes/", "/ibovespa/") else ativo   # a página inicial é a de ações
    try:   # links para os guias da área educativa no fim das páginas de dados
        import gerar_aprenda
        corpo += gerar_aprenda.rodape(caminho)
    except Exception:  # noqa: BLE001
        pass
    nav = "".join(f'<a href="{u}"{" aria-current=\"page\"" if ativo == u else ""}>{n}</a>' for u, n in
                  (("/", "Ações"), ("/bdrs/", "BDRs"), ("/fiis/", "Fundos"), ("/etfs/", "ETFs"), ("/tesouro/", "Tesouro"), ("/debentures/", "Debêntures"), ("/opcoes/", "Opções"), ("/proventos/", "Dividendos"), ("/filtro/", "Filtro"), ("/rankings/", "Rankings"), ("/carteira/", "Carteira"), ("/calculadoras/", "Calculadoras"), ("/aprenda/", "Aprenda"), ("/sobre/", "Sobre")))
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(titulo)} | {NOME}</title><meta name="description" content="{esc(desc)}">{'<meta name="robots" content="noindex, follow">' if fora_do_google(caminho) else ""}
<link rel="canonical" href="{BASE}{caminho}"><link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/estilo.css?v={CSS_V}"><script src="/app.js?v={CSS_V}" defer></script>{GOAT}</head>
<body><header class="topo"><div class="w topo-in">
<a class="marca" href="/"><svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true"><rect x="1" y="1" width="28" height="28" rx="7" fill="none" stroke="#3fb37f" stroke-width="2"/><rect x="8" y="15" width="3.5" height="8" fill="#3fb37f"/><rect x="13.3" y="9" width="3.5" height="14" fill="#fff"/><rect x="18.6" y="12" width="3.5" height="11" fill="#3fb37f"/></svg><span>Investimento <b>em Números</b></span></a>
<nav aria-label="Principal">{nav}</nav>
<label class="busca"><span class="sr">Buscar ticker ou empresa</span><input id="busca" type="search" placeholder="Buscar ticker ou empresa" autocomplete="off" data-indice="/busca.json"><ul id="busca-res" class="busca-res"></ul></label>
</div></header>
<div class="atualiz"><div class="w">Atualizado em {GERADO_EM} · cotações do fechamento de {data_br(B.ult_pregao)} (B3) · o site é atualizado todo dia depois do fechamento do pregão</div></div>
<main class="w">{corpo}</main>
<footer class="w rodape"><p>Dados públicos da B3 (cotações e proventos), da CVM (balanços, documentos e acionistas), da SEC (balanços das empresas das BDRs) e do Banco Central (dólar PTAX), e dos informes dos fundos imobiliários (CVM e Fundos.NET), organizados automaticamente. Último pregão: {data_br(B.ult_pregao)}. <strong>Sem recomendação de investimento.</strong></p>
{familia_html()}</footer></body></html>"""


def escala_y(lo, hi, n=4, zero=False):
    """Marcas redondas para o eixo Y (1, 2, 2,5 ou 5 × 10^k) e o nº de casas decimais para escrevê-las."""
    if hi <= lo:
        hi = lo + 1
    mag = 10 ** math.floor(math.log10((hi - lo) / n))
    opcoes = []
    for passo in (m * mag * f for f in (0.1, 1, 10) for m in (1, 2, 2.5, 5)):
        a = 0.0 if zero else math.floor(lo / passo + 1e-9) * passo
        b = math.ceil(hi / passo - 1e-9) * passo
        k = round((b - a) / passo) + 1
        if 4 <= k <= 7:   # pouco espaço sobrando, sem encher de linhas
            opcoes.append(((b - a) / (hi - lo) + 0.05 * k, passo, a, b))
    _, passo, a, b = min(opcoes)
    marcas = [a + passo * i for i in range(int(round((b - a) / passo)) + 1)]
    casas = 0
    while casas < 4 and abs(round(passo, casas) - passo) > passo * 1e-6:
        casas += 1
    return a, b, marcas, casas


def marcas_x(datas):
    """Índices e rótulos do eixo X em datas redondas: trimestres (até 14 meses), anos (até 6 anos) ou anos pares."""
    if not datas:
        return []
    meses = (int(datas[-1][:4]) - int(datas[0][:4])) * 12 + int(datas[-1][5:7]) - int(datas[0][5:7])
    out, visto = [], set()
    for i, d in enumerate(datas):
        a, m = int(d[:4]), int(d[5:7])
        if (a, m) in visto:
            continue
        visto.add((a, m))
        if i == 0:
            continue   # o primeiro mês costuma estar incompleto
        if meses <= 14:
            if m in (1, 4, 7, 10):
                out.append((i, f"{MESES[m - 1]}/{a % 100:02d}"))
        elif m == 1 and (meses <= 72 or a % 2 == 0):
            out.append((i, str(a)))
    return out


def titulos_eixos(w, h, PL, PR, PT, PB, titulo_y, titulo_x):
    """Títulos dos eixos: Y na vertical, à esquerda; X centralizado embaixo."""
    out = ""
    if titulo_y:
        cy = PT + (h - PT - PB) / 2
        out += f'<text class="tit-eixo" x="16" y="{cy:.1f}" text-anchor="middle" transform="rotate(-90 16 {cy:.1f})">{esc(titulo_y)}</text>'
    if titulo_x:
        out += f'<text class="tit-eixo" x="{PL + (w - PL - PR) / 2:.1f}" y="{h - 4}" text-anchor="middle">{esc(titulo_x)}</text>'
    return out


def svg_linha(pontos, aria, unidade="", cor="#0f6b42", w=600, h=300, rot_y=lambda v: nf(v, 2), teto=None, media=False, titulo_y="", titulo_x="Data"):
    """Gráfico de linha simples: pontos = [(data, valor)]."""
    pts = [(d, v) for d, v in pontos if v is not None and (teto is None or v <= teto)]
    if len(pts) < 2:
        return ""
    vs = [v for _, v in pts]
    lo, hi, marcas, casas = escala_y(min(vs), max(vs))
    PL, PR, PT, PB = 84, 14, 16, 58
    x = lambda i: PL + (w - PL - PR) * i / (len(pts) - 1)
    y = lambda v: PT + (h - PT - PB) * (1 - (v - lo) / (hi - lo))
    g = ""
    for v in marcas:
        g += f'<line x1="{PL}" y1="{y(v):.1f}" x2="{w - PR}" y2="{y(v):.1f}" stroke="#e3e9ef"/><text x="{PL - 8}" y="{y(v) + 5:.1f}" text-anchor="end">{nf(v, casas)}</text>'
    n = len(pts)
    ult = -99
    for i, rot in marcas_x([d for d, _ in pts]):
        if x(i) - ult < 70 or x(i) > w - PR - 22:
            continue
        ult = x(i)
        g += f'<line x1="{x(i):.1f}" y1="{h - PB}" x2="{x(i):.1f}" y2="{h - PB + 5}" stroke="#c5d0da"/><text x="{x(i):.1f}" y="{h - PB + 25}" text-anchor="middle">{rot}</text>'
    g += titulos_eixos(w, h, PL, PR, PT, PB, titulo_y, titulo_x)
    tr = "".join(("L" if i else "M") + f"{x(i):.1f} {y(v):.1f}" for i, (_, v) in enumerate(pts))
    g += f'<path d="{tr}L{x(n - 1):.1f} {h - PB}L{PL} {h - PB}Z" fill="{cor}" opacity=".09"/><path d="{tr}" fill="none" stroke="{cor}" stroke-width="2.2" stroke-linejoin="round"/>'
    if media:
        m = sum(vs_ok := [v for _, v in pts]) / len(vs_ok)
        g += (f'<line x1="{PL}" y1="{y(m):.1f}" x2="{w - PR}" y2="{y(m):.1f}" stroke="#566879" stroke-width="1.6" stroke-dasharray="6 5"/>'
              f'<text x="{w - PR}" y="{y(m) - 7:.1f}" text-anchor="end" style="fill:#0f1d2b;font-weight:600;paint-order:stroke;stroke:#fff;stroke-width:5px;stroke-linejoin:round">média {esc(rot_y(m))}</text>')
    g += f'<circle cx="{x(n - 1):.1f}" cy="{y(pts[-1][1]):.1f}" r="4" fill="{cor}"/>'
    return f'<svg class="graf" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(aria)}">{g}</svg>'


PERIODOS = (("1a", "12 meses", 365, 1), ("5a", "5 anos", 365 * 5, 5), ("10a", "10 anos", 365 * 10 + 3, 10))


def seletor_periodo():
    return ('<div class="seg" role="group" aria-label="Período">'
            + "".join(f'<button type="button"{" class=on" if i == 0 else ""} data-per="{k}">{r}</button>' for i, (k, r, _, _) in enumerate(PERIODOS))
            + "</div>")


def graficos_periodo(serie, nome, titulo_y="Preço (R$)"):
    """Um gráfico por período (12 meses, 5 e 10 anos); o botão escolhido mostra o seu."""
    out = ""
    for i, (k, r, dias, passo) in enumerate(PERIODOS):
        lim = (dt.date.fromisoformat(serie[-1][0]) - dt.timedelta(days=dias)).isoformat()
        pts = [p for p in serie if p[0] >= lim]
        pts = pts[::passo] + ([pts[-1]] if passo > 1 and (len(pts) - 1) % passo else [])
        out += f'<div data-per-graf="{k}"{" hidden" if i else ""}>{svg_linha(pts, f"{nome} em {r}", rot_y=lambda v: nf(v, 2), titulo_y=titulo_y)}</div>'
    return out


def svg_barras(itens, aria, rot_y=lambda v: nf(v, 2), rot_barra=None, cor="#0f6b42", w=600, h=300, titulo_y="", titulo_x="", cor_neg="#b42318"):
    """Barras na linha do tempo: itens = [(rótulo do eixo ou "", valor ou None, dica[, cor])]. Aceita valores negativos."""
    if not itens:
        return ""
    vals = [v for _, v, *_ in itens if v is not None]
    if not vals:
        return ""
    vmin, vmax = min(vals + [0]), max(vals + [0])
    if vmin < 0:
        lo, hi, marcas, casas = escala_y(vmin, vmax if vmax > 0 else 0, n=4)
    else:
        lo, hi, marcas, casas = escala_y(0, vmax or 1, n=3, zero=True)
    PL, PR, PT, PB = 84, 10, 24 if rot_barra else 14, 58
    folga = 20 if vmin < 0 and rot_barra else 0   # espaço para o rótulo embaixo da barra negativa
    n = len(itens)
    larg = (w - PL - PR) / n
    y = lambda v: PT + (h - PT - PB - folga) * (1 - (v - lo) / (hi - lo))
    g = ""
    for v in marcas:
        g += (f'<line x1="{PL}" y1="{y(v):.1f}" x2="{w - PR}" y2="{y(v):.1f}" stroke="{"#9fb0bf" if v == 0 and lo < 0 else "#e3e9ef"}"/>'
              f'<text x="{PL - 8}" y="{y(v) + 5:.1f}" text-anchor="end">{nf(v, casas) if v else "0"}</text>')
    esp = max(larg * 0.18, 0.6)
    for i, (rot, v, dica, *c) in enumerate(itens):
        x0 = PL + i * larg
        if v is not None and v != 0:
            cb = c[0] if c else (cor_neg if v < 0 else cor)
            topo, base = (y(v), y(0)) if v > 0 else (y(0), y(v))
            g += (f'<rect x="{x0 + esp / 2:.1f}" y="{topo:.1f}" width="{max(larg - esp, 0.8):.1f}" height="{max(base - topo, 0.8):.1f}" '
                  f'fill="{cb}" rx="{1.5 if larg > 6 else 0}"><title>{esc(dica)}</title></rect>')
            if rot_barra:
                ty = y(v) - 6 if v > 0 else y(v) + 16
                g += f'<text x="{x0 + larg / 2:.1f}" y="{ty:.1f}" text-anchor="middle" style="font-size:13px">{esc(rot_barra(v))}</text>'
        if rot:
            g += f'<text x="{x0 + larg / 2:.1f}" y="{h - PB + 25}" text-anchor="middle">{esc(rot)}</text>'
    g += titulos_eixos(w, h, PL, PR, PT, PB, titulo_y, titulo_x)
    return f'<svg class="graf" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(aria)}">{g}</svg>'


def historico_anual(B, cnpj, nome, anos=10, moeda="R$", trimestres=12):
    """Receita, lucro, EBITDA, margem EBITDA, ROE e dívida líquida/EBITDA por ano (4 trimestres do ano civil) e mais os últimos
    12 meses; e, no botão "Trimestral", os mesmos gráficos trimestre a trimestre (ROE e dívida/EBITDA nos 12 meses até cada trimestre)."""
    b = B.bal.get(cnpj) or {}
    q, bal = b.get("q") or {}, b.get("bal") or {}
    fin = b.get("fin")
    if len(q) < 8:
        return ""

    def soma_de(lista_q):
        soma = {}
        for _, v in lista_q:
            for k, x in v.items():
                soma[k] = soma.get(k, 0) + x
        return soma

    def valores(soma, soma12, saldo_ate):
        """soma: o período mostrado (ano ou trimestre); soma12: 12 meses, para ROE e dívida/EBITDA."""
        dref, sb = ultimo_ate(bal, saldo_ate)
        sb = sb or {}
        luc = soma.get("lucro_ctrl", soma.get("lucro"))
        ebitda = soma.get("ebit", 0) + soma.get("da", 0) if "ebit" in soma and not fin else None
        rec = soma.get("receita")
        luc12 = soma12.get("lucro_ctrl", soma12.get("lucro")) if soma12 else None
        eb12 = soma12.get("ebit", 0) + soma12.get("da", 0) if soma12 and "ebit" in soma12 else None
        pl = sb.get("pl_ctrl", sb.get("pl"))
        dl = sb.get("divida", 0) - sb.get("caixa", 0) if sb and not fin else None
        return {"receita": rec, "lucro": luc, "ebitda": ebitda,
                "mebitda": ebitda / rec * 100 if ebitda is not None and rec and rec > 0 else None,
                "roe": luc12 / pl * 100 if luc12 is not None and pl and pl > 0 else None,
                "dle": dl / eb12 if dl is not None and eb12 and eb12 > 0 else None}

    por_ano = {}
    for f, v in sorted(q.items()):
        por_ano.setdefault(int(f[:4]), []).append((f, v))
    ult_fim = max(q)
    linhas = []
    for a in sorted(por_ano):
        qs = por_ano[a]
        if len(qs) == 4 and a < int(ult_fim[:4]) + (1 if ult_fim[5:7] == "12" else 0):
            sm = soma_de(qs)
            linhas.append((str(a), valores(sm, sm, f"{a}-12-31"), False))
    linhas = linhas[-anos:]
    l12_fim, _ = ltm(q, ult_fim)
    if l12_fim and ult_fim[5:7] != "12":
        sm = soma_de(sorted(q.items())[-4:])
        linhas.append((f"12m", valores(sm, sm, ult_fim), True))
    if len(linhas) < 3:
        return ""
    # trimestre a trimestre
    tri = []
    for f, v in sorted(q.items())[-trimestres:]:
        _, s12 = ltm(q, f)
        tri.append((f"{(int(f[5:7]) - 1) // 3 + 1}T{f[2:4]}", valores(v, s12, f), False))
    rot12 = f"últimos 12 meses até o {trimestre_rot(ult_fim)}"
    cor12 = "#7fb89a"

    def escala_rs(chave, ls):
        m = max((abs(x[chave]) for _, x, _ in ls if x[chave] is not None), default=0)
        return (1e9, f"{moeda} bilhões") if m >= 1e9 else (1e6, f"{moeda} milhões")

    def r1(v):
        t = nf(v, 1 if abs(v) < 100 else 0)
        return t.lstrip("-") if t.lstrip("-").strip("0,.") == "" else t

    def grafico(ls, chave, titulo, unidade, fmt_barra, div=1.0, cor_neg="#b42318", eixo="Ano"):
        if not any(x[chave] is not None for _, x, _ in ls):
            return ""
        itens = []
        for rot, x, e12 in ls:
            v = x[chave] / div if x[chave] is not None else None
            dica = f"{rot12 if e12 else rot}: {fmt_barra(v) if v is not None else 'não se aplica'}"
            # no trimestral, o ano só aparece no 1º trimestre ("1T24", "2T", "3T", "4T"), para os rótulos caberem no celular
            curto = "12m" if e12 else (rot[-2:] if eixo == "Ano" else (rot if rot.startswith("1T") else rot[:2]))
            itens.append((curto, v, dica) + ((cor12,) if e12 and v is not None and v >= 0 else ()))
        return (f'<div class="oper"><h3>{titulo}</h3>'
                + svg_barras(itens, f"{titulo} por {eixo.lower()}, {nome}", rot_barra=fmt_barra, titulo_y=unidade, titulo_x=eixo, cor_neg=cor_neg) + "</div>")

    def conjunto(ls, eixo):
        dr, ur = escala_rs("receita", ls)
        dlc, ul = escala_rs("lucro", ls)
        de, ue = escala_rs("ebitda", ls)
        roe_t = "ROE" if eixo == "Ano" else "ROE (12 meses)"
        dle_t = "Dívida líquida ÷ EBITDA" if eixo == "Ano" else "Dívida líquida ÷ EBITDA (12 meses)"
        return (grafico(ls, "receita", "Receita líquida", ur, r1, dr, eixo=eixo) + grafico(ls, "lucro", "Lucro líquido", ul, r1, dlc, eixo=eixo)
                + ("" if fin else grafico(ls, "ebitda", "EBITDA", ue, r1, de, eixo=eixo)
                   + grafico(ls, "mebitda", "Margem EBITDA", "%", lambda v: nf(round(v) or 0.0, 0) + "%", eixo=eixo))
                + grafico(ls, "roe", roe_t, "%", lambda v: nf(round(v) or 0.0, 0) + "%", eixo=eixo)
                + ("" if fin else grafico(ls, "dle", dle_t, "vezes", lambda v: nf(v, 1), cor_neg="#1d4e89", eixo=eixo)))

    # frases factuais sobre consistência
    fechados = [x for _, x, e12 in linhas if not e12]
    pos = sum(1 for x in fechados if (x["lucro"] or 0) > 0)
    frase = f"Lucro positivo em {pos} de {len(fechados)} anos."
    r0, r1v = fechados[0]["receita"], fechados[-1]["receita"]
    if r0 and r1v and r0 > 0 and r1v > 0 and len(fechados) >= 3:
        cagr = ((r1v / r0) ** (1 / (len(fechados) - 1)) - 1) * 100
        frase += f" Receita {'cresceu' if cagr >= 0 else 'caiu'} em média {nf(abs(cagr), 1)}% ao ano de {linhas[0][0]} a {[r for r, _, e in linhas if not e][-1]} (sem descontar a inflação)."
    nota_eb = ("" if fin else "EBITDA calculado com os dados entregues à CVM (lucro operacional + depreciação e amortização); pode diferir do "
               "EBITDA ajustado que a empresa divulga. ")
    seg = ('<div class="seg" role="group" aria-label="Anual ou trimestral"><button type="button" class="on" data-hist="ano">Anual</button>'
           '<button type="button" data-hist="tri">Trimestral</button></div>') if len(tri) >= 4 else ""
    return (f'<section class="cd"><div class="cab"><h2>Histórico {"anual e trimestral" if seg else "anual"}</h2>{seg}</div>'
            f'<p class="sm" data-hist-txt="ano">{frase} Anos fechados somam os 4 trimestres do ano; saldos no fim de dezembro. '
            f'{"A última barra, mais clara, é dos " + rot12 + ". " if linhas[-1][2] else ""}'
            f'Barras vermelhas: prejuízo ou ROE negativo. {"Dívida líquida ÷ EBITDA abaixo de zero (azul) quer dizer caixa maior que a dívida. " if not fin else ""}'
            f'{nota_eb}Toque numa barra para ver o valor.</p>'
            + (f'<p class="sm" data-hist-txt="tri" hidden>Últimos {len(tri)} trimestres, cada um sozinho. ROE e dívida ÷ EBITDA usam os 12 meses até o trimestre. '
               f'Muitos setores têm sazonalidade (varejo vende mais no 4º trimestre, por exemplo): compare com o mesmo trimestre do ano anterior. '
               f'{nota_eb}Toque numa barra para ver o valor.</p>' if seg else "")
            + f'<div class="g2 oper-g anual" data-hist-g="ano">{conjunto(linhas, "Ano")}</div>'
            + (f'<div class="g2 oper-g anual" data-hist-g="tri" hidden>{conjunto(tri, "Trimestre")}</div>' if seg else "")
            + '<p class="sm dica" data-dica></p></section>')


def _tickers_classe(B, cnpj):
    """Ticker de referência de cada classe (ON e PN), para somar os proventos pagos pela empresa."""
    e = B.emp[cnpj]
    out = {}
    for t in e["tickers"]:
        c = "ON" if t["classe"] == "ON" else "PN" if t["classe"].startswith("PN") else None
        if c and B.serie(t["ticker"]):
            vol = sum(l[5] for l in B.serie(t["ticker"])[-60:])
            if c not in out or vol > out[c][1]:
                out[c] = (t["ticker"], vol)
    if not out:   # só a unit no cadastro: ON e PN com o mesmo código (ex.: KLBN3 e KLBN4)
        raiz = e["tickers"][0]["ticker"][:4]
        for c, sufixo in (("ON", "3"), ("PN", "4")):
            if B.serie(raiz + sufixo):
                out[c] = (raiz + sufixo, 0)
    return {c: t for c, (t, _) in out.items()}


def parcelas_futuras(B, tk, hoje):
    """Proventos declarados de uma vez e pagos em parcelas mais de 400 dias depois da data-com (ex.: dividendos antecipados
    em dez/2025, antes da nova tributação, a pagar até 2028). Devolve (lista, soma por ação com data-com nos últimos 12 meses)."""
    ini = (dt.date.fromisoformat(hoje) - dt.timedelta(days=365)).isoformat()
    ls = [x for x in B.proventos(tk) if x.get("pag") and x["pag"] >= hoje and not x["pag"].startswith("9999")
          and (dt.date.fromisoformat(x["pag"]) - dt.date.fromisoformat(x["com"])).days > 400]
    return ls, sum(x["valor"] for x in ls if ini < x["com"] <= hoje)


def aviso_parcelas(B, tk, hoje) -> str:
    ls, s12 = parcelas_futuras(B, tk, hoje)
    if not ls:
        return ""
    tot = sum(x["valor"] for x in ls)
    datas = sorted({x["com"] for x in ls})
    ult = max(x["pag"] for x in ls)[:4]
    tot12, dy = B.dy12(tk)
    txt = (f'<strong>Proventos parcelados:</strong> R$ {nf(tot, 2)} por ação declarados em {", ".join(data_br(d) for d in datas)} ainda serão pagos em parcelas '
           f'até {ult}, mais de um ano depois da data-com (muitas empresas anteciparam dividendos em dezembro de 2025, antes da nova tributação). '
           f'Pela data-com, eles entram todos no ano em que foram declarados.')
    if s12 and dy and tot12:
        txt += f' Sem as parcelas pagas mais de um ano depois, o DY de 12 meses seria {pct(dy * (tot12 - s12) / tot12)} (com elas, {pct(dy)}).'
    return f'<p class="sm aviso-parc">{txt}</p>'


def payout_exercicio(B, cnpj, anos_l, hoje):
    """Payout = dividendos + JCP pagos aos acionistas no ano (demonstração de fluxo de caixa entregue à CVM) ÷ lucro do ano
    (controladores). É o critério de Investidor10 e de muitas empresas. Anos fechados e, no ano corrente, os últimos 12 meses."""
    b = B.bal.get(cnpj) or {}
    pe, q = b.get("prov_ex") or {}, b.get("q") or {}
    if not any("pago" in v for v in pe.values()):
        return None
    out = {}
    ano_fim = int(hoje[:4])
    for a in anos_l:
        if a < ano_fim:
            v = pe.get(str(a)) or {}
            qs = [x for f, x in q.items() if f[:4] == str(a)]
            if "pago" not in v or len(qs) != 4:
                continue
            luc = sum(x.get("lucro_ctrl", x.get("lucro", 0)) for x in qs)
            pago = v["pago"]
        else:
            ult4 = sorted(q.items())[-4:]
            _, l12 = ltm(q, max(q)) if q else (None, None)
            if not l12 or len(ult4) < 4 or not all("pago" in x for _, x in ult4):
                continue
            luc, pago = l12.get("lucro_ctrl", l12.get("lucro")), l12["pago"]
        out[a] = pago / luc * 100 if luc and luc > 0 else None
    return out


def payout_por_ano(B, cnpj, anos_l, hoje):
    """Payout aproximado = proventos com data-com no período × ações em circulação ÷ lucro do período.
    Anos fechados (4 trimestres do ano civil) e, no lugar do ano corrente, os últimos 12 meses."""
    b = B.bal.get(cnpj) or {}
    q, acoes = b.get("q") or {}, b.get("acoes") or {}
    tks = _tickers_classe(B, cnpj)
    if not q or not acoes or not tks:
        return {}
    def dps(tk, ini, fim):
        fat = B.ajustes.get(tk) or []
        tot = 0.0
        for x in B.proventos(tk):
            if ini <= x["com"] <= fim and not str(x.get("tipo", "")).startswith("REST"):
                m = 1.0
                for d, f in fat:      # desdobramento entre a data-com e o fim do período: põe na base de ações do fim
                    if x["com"] <= d <= fim:
                        m *= f
                tot += x["valor"] * m
        return tot
    primeira = min(acoes) if acoes else None
    fat_ref = B.ajustes.get(next(iter(tks.values()))) or []
    def distribuido(ini, fim):
        _, ac = ultimo_ate(acoes, fim)
        if not ac and primeira:
            # a CVM só informa a quantidade de ações a partir de 2020: volta a primeira contagem pelos desdobramentos
            m = 1.0
            for d, f in fat_ref:
                if fim < d <= primeira:
                    m *= f
            ac = {k: v * m for k, v in acoes[primeira].items()}
        ac = escala_acoes(B, cnpj, ac)
        if not ac:
            return None
        on = max(ac.get("on", 0) - ac.get("on_tes", 0), 0)
        pn = max(ac.get("pn", 0) - ac.get("pn_tes", 0), 0)
        d_on = dps(tks["ON"], ini, fim) if "ON" in tks else None
        d_pn = dps(tks["PN"], ini, fim) if "PN" in tks else None
        d_on = d_on if d_on is not None else d_pn
        d_pn = d_pn if d_pn is not None else d_on
        return on * (d_on or 0) + pn * (d_pn or 0)
    out = {}
    ano_fim = int(hoje[:4])
    coms = [x["com"] for t in B.emp[cnpj]["tickers"] + [{"ticker": t} for t in tks.values()] for x in B.proventos(t["ticker"])]
    if not coms:
        return {}
    primeiro = min(coms)   # antes do primeiro provento que a B3 tem registrado, não dá para dizer que foi 0%
    for a in anos_l:
        if f"{a}-12-31" < primeiro:
            continue
        if a < ano_fim:
            qs = [v for f, v in q.items() if f[:4] == str(a)]
            if len(qs) != 4:
                continue
            luc = sum(v.get("lucro_ctrl", v.get("lucro", 0)) for v in qs)
            dist = distribuido(f"{a}-01-01", f"{a}-12-31")
        else:
            ult, l12 = ltm(q, max(q))
            if not l12:
                continue
            luc = l12.get("lucro_ctrl", l12.get("lucro"))
            ini = (dt.date.fromisoformat(hoje) - dt.timedelta(days=365)).isoformat()
            dist = distribuido(ini, hoje)
        if dist == 0:   # sem provento nas classes ON/PN mas com provento em outra ação da empresa (ex.: só na unit): sem dado
            p_ini, p_fim = (f"{a}-01-01", f"{a}-12-31") if a < ano_fim else ((dt.date.fromisoformat(hoje) - dt.timedelta(days=365)).isoformat(), hoje)
            if any(p_ini <= x["com"] <= p_fim for t in B.emp[cnpj]["tickers"] for x in B.proventos(t["ticker"])):
                dist = None
        out[a] = (dist / luc * 100) if dist is not None and luc and luc > 0 else None
    return out


def barras_proventos(B, tk, pv, hoje, anos=10):
    """Proventos por ação (R$, ajustados por desdobramentos e grupamentos) por mês e por ano da data-com."""
    if not pv:
        return ""
    ano_fim = int(hoje[:4])
    ini = max(ano_fim - anos, min(int(x["com"][:4]) for x in pv))
    fat = B.ajustes.get(tk) or []
    por_mes = {}
    for x in pv:
        if int(x["com"][:4]) < ini or str(x.get("tipo", "")).startswith("REST"):
            continue
        m = 1.0
        for d, f in fat:
            if x["com"] <= d:
                m *= f
        por_mes[x["com"][:7]] = por_mes.get(x["com"][:7], 0.0) + x["valor"] * m
    if not por_mes:
        return ""
    por_ano = {}
    for k, v in por_mes.items():
        por_ano[int(k[:4])] = por_ano.get(int(k[:4]), 0.0) + v
    anos_l = list(range(ini, ano_fim + 1))
    r4 = lambda v: nf(v, 2) if v >= 0.1 or v == 0 else nf(v, 3)
    it_ano = [(f"{a % 100:02d}" if len(anos_l) > 8 else str(a), por_ano.get(a, 0.0),
               f"{a}{' (até agora)' if a == ano_fim else ''}: R$ {nf(por_ano.get(a, 0.0), 4)} por ação") for a in anos_l]
    it_mes = []
    for a in anos_l:
        for mm in range(1, 13):
            if a == ano_fim and mm > int(hoje[5:7]):
                break
            v = por_mes.get(f"{a}-{mm:02d}", 0.0)
            rot = (f"{a % 100:02d}" if mm == 1 and (len(anos_l) <= 6 or a % 2 == 0) else "")
            it_mes.append((rot, v, f"{MESES[mm - 1]}/{a}: R$ {nf(v, 4)} por ação"))
    g_ano = svg_barras(it_ano, f"Proventos por ação de {tk} por ano", rot_y=r4, rot_barra=r4, titulo_y="R$ por ação", titulo_x="Ano")
    g_mes = svg_barras(it_mes, f"Proventos por ação de {tk} por mês", rot_y=r4, titulo_y="R$ por ação", titulo_x="Mês")
    ult3 = [por_ano.get(a, 0.0) for a in anos_l if a < ano_fim][-3:]
    pay_ex = payout_exercicio(B, B.tk_emp[tk], anos_l, hoje) if not B.eh_bdr(tk) else None
    ex = bool(pay_ex) and sum(1 for v in pay_ex.values() if v is not None) >= 3
    pay = pay_ex if ex else (payout_por_ano(B, B.tk_emp[tk], anos_l, hoje) if not B.eh_bdr(tk) else {})
    g_pay = ""
    if sum(1 for v in pay.values() if v is not None) >= 3:
        TETO = 300
        it_pay = [("12m" if a == ano_fim else (f"{a % 100:02d}" if len(anos_l) > 8 else str(a)), min(pay[a], TETO) if pay.get(a) is not None else None,
                   f"{'últimos 12 meses' if a == ano_fim else a}: " + (f"payout de {nf(pay[a], 0)}%" if pay.get(a) is not None else "sem lucro no período"),
                   *(("#7fb89a",) if a == ano_fim and pay.get(a) is not None else ()))
                  for a in anos_l]
        g_pay = ('<h3 class="pay-tit">Payout: quanto do lucro virou provento</h3>'
                 + svg_barras(it_pay, f"Payout de {tk} por ano", rot_barra=lambda v: ">300%" if v >= TETO else nf(v, 0) + "%", titulo_y="% do lucro", titulo_x="Ano", cor="#1d4e89")
                 + ('<p class="sm">Dividendos + JCP pagos aos acionistas no ano (fluxo de caixa entregue à CVM) ÷ lucro do ano (controladores). '
                    'Conta pela data em que o dinheiro saiu do caixa: o dividendo declarado em dezembro e pago no ano seguinte entra no ano do pagamento. '
                    'O JCP aparece líquido do imposto retido, então o payout fica um pouco abaixo do calculado com valores brutos. '
                    'Ano com prejuízo fica sem barra. A última barra, mais clara, é dos últimos 12 meses.</p>' if ex else
                    '<p class="sm">Proventos com data-com no ano × ações em circulação ÷ lucro do ano (controladores). Aproximado: '
                   'o dividendo pago no começo do ano costuma ser do lucro do ano anterior, por isso um ano pode passar de 100% e o seguinte ficar baixo. '
                   'Em dezembro de 2025 muitas empresas anteciparam dividendos, às vezes em parcelas a pagar até 2028, por causa da nova tributação: isso infla 2025. '
                   'Ano com prejuízo fica sem barra; acima de 300% a barra é cortada (o valor exato aparece ao tocar). '
                   'Antes de 2020 a quantidade de ações é estimada a partir da primeira informada à CVM. A última barra, mais clara, compara os últimos 12 meses.</p>'))
    return (f'<section class="cd"><div class="cab"><h2>Proventos ao longo do tempo</h2><div class="seg" role="group" aria-label="Agrupar por">'
            f'<button type="button" class="on" data-per="ano">Ano</button><button type="button" data-per="mes">Mês</button></div></div>'
            f'<p class="sm">Dividendos + JCP em R$ por ação, somados pela data-com e ajustados por desdobramentos e grupamentos. '
            f'{ano_fim} vai até hoje.{f" Média dos últimos {len(ult3)} anos completos: <strong>R$ {nf(sum(ult3) / len(ult3), 2)} por ação</strong>." if ult3 else ""}</p>'
            f'{aviso_parcelas(B, tk, hoje)}'
            f'<div data-per-graf="ano">{g_ano}{g_pay}</div><div data-per-graf="mes" hidden>{g_mes}</div>'
            f'<p class="sm dica" data-dica>Toque numa barra para ver o valor.</p></section>')


def termometro(atual, hist, nome="P/L", fmt=mult, lo=0.0, hi=200.0, alto_bom=False, chave=1):
    """Onde o valor de hoje cai na história mensal da própria ação (últimos 10 anos).
    hist = [(data, v1, v2...)]; chave = posição do valor. alto_bom inverte as cores (ex.: dividend yield)."""
    vals = sorted(h[chave] for h in hist if h[chave] is not None and lo < h[chave] < hi)
    if atual is None or not lo < atual < hi or len(vals) < 12:
        return ""
    acima = sum(1 for v in vals if v > atual) / len(vals) * 100
    pos = sum(1 for v in vals if v < atual) / len(vals) * 100
    anos = max(1, round((dt.date.fromisoformat(hist[-1][0]) - dt.date.fromisoformat(hist[0][0])).days / 365))
    med = vals[len(vals) // 2]
    periodo = "do último ano" if anos == 1 else f"dos últimos {anos} anos"
    if vals[0] == vals[-1]:   # sem variação na história (ex.: nunca pagou dividendos): não há o que comparar
        return ""
    if acima >= 50:
        frase = f"mais baixo que em {nf(acima, 0)}% dos meses {periodo}"
    elif pos >= 50:
        frase = f"mais alto que em {nf(pos, 0)}% dos meses {periodo}"
    elif 100 - acima - pos >= 50:
        frase = f"igual ao de {nf(100 - acima - pos, 0)}% dos meses {periodo}"
    else:
        frase = f"mais alto que em {nf(pos, 0)}% e mais baixo que em {nf(acima, 0)}% dos meses {periodo}"
    return (f'<div class="termo{" inv" if alto_bom else ""}"><p><strong>{nome}:</strong> {fmt(atual)} hoje, {frase}</p>'
            f'<div class="termo-barra"><span style="left:{min(max(pos, 1), 99):.0f}%"></span></div>'
            f'<div class="termo-leg"><span>mín.: {fmt(vals[0])}</span><span>mediana: {fmt(med)}</span><span>máx.: {fmt(vals[-1])}</span></div></div>')


def var_pct(s, dias):
    if len(s) < 2:
        return None
    alvo = (dt.date.fromisoformat(s[-1][0]) - dt.timedelta(days=dias)).isoformat()
    i = bisect.bisect_right([d for d, _ in s], alvo) - 1
    return (s[-1][1] / s[i][1] - 1) * 100 if i >= 0 and s[i][1] else None


def chip(v, rot):
    if v is None:
        return ""
    cls = "up" if v > 0 else "dn" if v < 0 else ""
    return f'<span class="chip {cls}">{rot} {pct(v, 1, True)}</span>'


def _pag_ok(x) -> bool:
    """Data de pagamento conhecida (a B3 usa 31/12/9999 para 'a definir')."""
    return bool(x.get("pag")) and not x["pag"].startswith("9999")


def calendario_pagamentos(pv: list, hoje: str, unidade: str = "ação") -> str:
    """Em que mês o dinheiro cai na conta: proventos com data de pagamento, de 12 meses atrás até o último pagamento já
    marcado. A B3 só informa o pagamento dos proventos recentes; o histórico cresce porque proventos.py guarda as datas."""
    ls = [x for x in pv if _pag_ok(x)]
    if not ls:
        return ""
    a0, m0 = int(hoje[:4]), int(hoje[5:7])
    ini = (a0 * 12 + m0 - 1) - 11
    fim = max(a0 * 12 + m0 - 1, max(int(x["pag"][:4]) * 12 + int(x["pag"][5:7]) - 1 for x in ls))
    fim = min(fim, a0 * 12 + m0 - 1 + 12)
    por = {}
    for x in ls:
        k = int(x["pag"][:4]) * 12 + int(x["pag"][5:7]) - 1
        if ini <= k <= fim:
            por.setdefault(k, []).append(x)
    if not por:
        return ""
    anos_ = list(range(ini // 12, fim // 12 + 1))
    cab = "".join(f'<div class="calp-h"><b>{MESES[m - 1].upper()}</b></div>' for m in range(1, 13))
    linhas = ""
    for a in anos_:
        cel = ""
        for m in range(1, 13):
            k = a * 12 + m - 1
            xs = por.get(k, [])
            if not (ini <= k <= fim):
                cel += '<div class="calp-c fora"></div>'
            elif xs:
                tot = sum(x["valor"] for x in xs)
                futuro = all(x["pag"] > hoje for x in xs)
                cel += (f'<div class="calp-c on{" prev" if futuro else ""}" title="{MESES[m - 1]}/{a}: R$ {nf(tot, 4)} por {unidade}'
                        f'{" (previsto)" if futuro else ""}"></div>')
            else:
                cel += '<div class="calp-c"></div>'
        linhas += f'<div class="calp-a">{a}</div>{cel}'
    prox = sorted((x for x in ls if x["pag"] > hoje), key=lambda x: x["pag"])
    lista = ""
    if prox:
        itens = "".join(f'<tr><td><strong>{data_br(x["pag"])}</strong></td><td>{esc(tipo_prov(x["tipo"]))}</td><td>{nf(x["valor"], 4)}</td></tr>' for x in prox[:8])
        lista = (f'<h3 class="sm" style="margin:12px 0 0">Próximos pagamentos</h3><div class="tw"><table class="tb"><thead><tr><th>Pagamento</th><th>Tipo</th>'
                 f'<th>R$/{unidade}</th></tr></thead><tbody>{itens}</tbody></table></div>')
    else:
        lista = '<p class="sm">Nenhum pagamento marcado daqui para a frente.</p>'
    um_ano = (dt.date.fromisoformat(hoje) - dt.timedelta(days=365)).isoformat()
    pagos = [x for x in ls if um_ano < x["pag"] <= hoje]
    total = (f'<p class="sm">Nos últimos 12 meses, caíram <strong>{brl(sum(x["valor"] for x in pagos), 2)} por {unidade}</strong> '
             f'em {len(pagos)} pagamento{"s" if len(pagos) != 1 else ""}, em {len({x["pag"][:7] for x in pagos})} meses diferentes.</p>') if pagos else ""
    a_def = sum(1 for x in pv if x.get("pag", "").startswith("9999") and x["com"] >= f"{a0 - 1}")
    nota = (f" {a_def} provento{'s' if a_def > 1 else ''} já aprovado{'s' if a_def > 1 else ''} ainda sem data de pagamento." if a_def else "")
    return (f'<section class="cd"><h2>Calendário de pagamentos</h2><p class="sm">Mês em que o dinheiro cai na conta. Azul cheio: já pago; contorno: pagamento marcado.{nota}</p>'
            f'<div class="tw"><div class="calp"><div></div>{cab}{linhas}</div></div>{total}{lista}'
            f'<p class="sm">A B3 informa a data de pagamento só dos proventos dos últimos 12 meses e dos já anunciados. O site guarda essas datas, e o calendário fica mais longo com o tempo.</p></section>')


def calendario_proventos(pv: list, hoje: str, anos: int = 10) -> str:
    """Meses em que a empresa declarou proventos (data-com), nos últimos 10 anos, com o resumo por mês."""
    if not pv:
        return ""
    ano_fim = int(hoje[:4])
    ini = max(ano_fim - anos + 1, min(int(x["com"][:4]) for x in pv))
    por = {}
    for x in pv:
        a = int(x["com"][:4])
        if a >= ini:
            por.setdefault(a, {}).setdefault(int(x["com"][5:7]), 0.0)
            por[a][int(x["com"][5:7])] += x["valor"]
    lst = list(range(ano_fim, ini - 1, -1))
    fechados = [a for a in lst if a < ano_fim] or lst
    cont = [sum(1 for a in fechados if m in por.get(a, {})) for m in range(1, 13)]
    mx = max(cont) or 1
    cab = "".join(f'<div class="calp-h"><b>{MESES[m - 1].upper()}</b><span>{nf(cont[m - 1] / len(fechados) * 100, 0)}%</span></div>' for m in range(1, 13))
    resumo = "".join(f'<div class="calp-r" style="--i:{c / mx:.2f}">{c or ""}</div>' for c in cont)
    linhas = ""
    for a in lst:
        cel = "".join(f'<div class="calp-c{" on" if m in por.get(a, {}) else ""}" title="{MESES[m - 1]}/{a}: R$ {nf(por.get(a, {}).get(m, 0), 4)}"></div>' for m in range(1, 13))
        linhas += f'<div class="calp-a">{a}</div>{cel}'
    melhores = sorted(range(1, 13), key=lambda m: -cont[m - 1])
    top = [MESES[m - 1] for m in melhores if cont[m - 1] >= max(2, mx * 0.6)][:4]
    frase = (f'Nos últimos {len(fechados)} anos completos, a empresa declarou proventos com mais frequência em <strong>{", ".join(top)}</strong>.' if top else "")
    return (f'<section class="cd"><h2>Calendário de data-com</h2><p class="sm">Meses com data-com de dividendos ou JCP nos últimos 10 anos: quem tem a ação nesse dia recebe. O pagamento costuma vir semanas ou meses depois. '
            f'O % é a parcela dos anos completos com provento naquele mês.</p>'
            f'<div class="tw"><div class="calp"><div></div>{cab}<div class="calp-a">resumo</div>{resumo}{linhas}</div></div><p class="sm">{frase}</p></section>')


def _mes_txt(m):
    return f"{MESES[int(m[5:7]) - 1]}/{m[2:4]}"


def bloco_operacional(B, tk):
    """Dados mensais de Óleo, Voo e Comex em Números que saem antes do balanço."""
    blocos = B.oper.get(tk) or []
    if not blocos:
        return ""
    cards = ""
    for b in blocos:
        serie = [(m, v) for m, v in b["serie"] if v is not None]
        if len(serie) < 13:
            continue
        d = dict(serie)
        ult_m, ult_v = serie[-1]
        pct = b["unidade"] == "%"
        fmt = lambda v: nf(v, 0 if abs(v) >= 100 else b.get("casas", 1))
        def compara(atual, antes):
            if atual is None or not antes:
                return None
            return (atual - antes) if pct else (atual / antes - 1) * 100
        def chip_var(rot, v):
            if v is None:
                return ""
            txt = f"{'+' if v > 0 else ''}{nf(v, 1)}{' p.p.' if pct else '%'}"
            return f'<span class="chip {"up" if v > 0 else "dn" if v < 0 else ""}">{rot} <b>{txt}</b></span>'
        mes_aa = f"{int(ult_m[:4]) - 1}{ult_m[4:]}"
        # trimestre em curso até o último mês, contra os mesmos meses do ano anterior
        q = (int(ult_m[5:7]) - 1) // 3
        meses_q = [f"{ult_m[:4]}-{m:02d}" for m in range(q * 3 + 1, int(ult_m[5:7]) + 1)]
        meses_q_aa = [f"{int(m[:4]) - 1}{m[4:]}" for m in meses_q]
        media = lambda ms: (sum(d[m] for m in ms) / len(ms)) if all(m in d for m in ms) else None
        tri = compara(media(meses_q), media(meses_q_aa))
        u12 = [m for m, _ in serie[-12:]]
        a12 = [f"{int(m[:4]) - 1}{m[4:]}" for m in u12]
        doze = compara(media(u12), media(a12))
        rot_tri = f"{q + 1}T{ult_m[2:4]} até {MESES[int(ult_m[5:7]) - 1]}" if len(meses_q) < 3 else f"{q + 1}T{ult_m[2:4]}"
        chips = (f'<span class="chip">{_mes_txt(ult_m)}: <b>{fmt(ult_v)}{"%" if pct else " " + esc(b["unidade"])}</b></span>'
                 + chip_var(f"vs {_mes_txt(mes_aa)}", compara(ult_v, d.get(mes_aa)))
                 + chip_var(f"{rot_tri} vs ano anterior", tri)
                 + chip_var("12 meses vs 12 anteriores", doze))
        graf = svg_linha(serie[-60:], f"{b['titulo']}, {tk}", rot_y=lambda v: fmt(v),
                         titulo_y=("%" if pct else b["unidade"]), cor="#7a4f0f")
        cards += (f'<div class="oper"><h3>{esc(b["titulo"])}</h3><div class="chips">{chips}</div>{graf}'
                  f'<p class="sm">{esc(b["nota"])} Fonte: <a href="{b["link"]}" rel="noopener">{esc(b["site"])}</a>, '
                  f'que organiza os dados da {esc(b["fonte"].split("(")[-1].rstrip(")"))}.</p></div>')
    if not cards:
        return ""
    setor = any(b.get("setor") for b in blocos)
    return (f'<section class="cd"><div class="cab"><h2>Dados operacionais</h2></div>'
            f'<p class="sm">Números mensais públicos que saem antes do balanço e ajudam a ver para onde o trimestre está indo. '
            f'{"Exportação é do Brasil inteiro, não só da empresa. " if setor else ""}'
            f'Comparações sempre contra os mesmos meses do ano anterior, por causa da sazonalidade.</p>'
            f'<div class="g2 oper-g">{cards}</div></section>')


def dps_por_ano(B, tk):
    """Proventos por ação (dividendos + JCP, sem restituição de capital) somados por ano da data-com,
    na base de ações de hoje (ajustados por desdobramentos e grupamentos)."""
    fat = B.ajustes.get(tk) or []
    out = {}
    for x in B.proventos(tk):
        if str(x.get("tipo", "")).startswith("REST"):
            continue
        m = 1.0
        for d, f in fat:
            if x["com"] <= d:
                m *= f
        out[int(x["com"][:4])] = out.get(int(x["com"][:4]), 0.0) + x["valor"] * m
    return out


def acoes_por_papel(B, tk, cnpj, preco):
    """Quantas ações cada papel representa: 1, ou o tamanho da unit (preço da unit ÷ preço da ação ON ou PN)."""
    classe = next((t["classe"] for t in B.emp[cnpj]["tickers"] if t["ticker"] == tk), "")
    if classe != "UNIT" and not tk.endswith("11"):
        return 1
    raiz = tk[:4]
    for t in (raiz + "4", raiz + "3"):
        p = B.preco_em(t, B.ult_pregao) if B.serie(t) else None
        if p:
            n = round(preco / p)
            return n if 1 <= n <= 20 else None
    return None


def entradas_calc(B, tk, cnpj, ind, preco):
    """Números públicos que alimentam Bazin e Graham: proventos médios de 5 anos, LPA e VPA (por ação ou por unit)."""
    ano = int(B.ult_pregao[:4])
    dps = dps_por_ano(B, tk)
    coms = [x["com"] for x in B.proventos(tk)]
    primeiro = int(min(coms)[:4]) if coms else ano
    # anos completos com registro de proventos na B3 (antes do primeiro registro não dá para dizer que foi zero)
    anos5 = [a for a in range(ano - 5, ano) if a >= primeiro]
    media5 = sum(dps.get(a, 0.0) for a in anos5) / len(anos5) if len(anos5) >= 3 and any(dps.get(a) for a in anos5) else None
    lpa = vpa = None
    b = B.bal.get(cnpj) or {}
    _, ac = ultimo_ate(b.get("acoes") or {}, B.ult_pregao)
    ac = escala_acoes(B, cnpj, ac)
    n = acoes_por_papel(B, tk, cnpj, preco)
    if ind and ac and n:
        qtd = max(ac.get("on", 0) - ac.get("on_tes", 0), 0) + max(ac.get("pn", 0) - ac.get("pn_tes", 0), 0)
        if qtd:
            lpa = ind["lucro"] / qtd * n if ind.get("lucro") is not None else None
            vpa = ind["pl"] / qtd * n if ind.get("pl") else None
    return anos5, dps, media5, lpa, vpa, n


def graham(lpa, vpa, fator=22.5):
    lr, vr = (round(lpa, 2) if lpa is not None else None), (round(vpa, 2) if vpa is not None else None)
    return math.sqrt(fator * lr * vr) if lr and vr and lr > 0 and vr > 0 else None


def calculadoras(B, tk, cnpj, ind, preco):
    """Bazin e Graham, com os números da ação já preenchidos e editáveis."""
    if not preco:
        return ""
    anos5, dps, media5, lpa, vpa, n = entradas_calc(B, tk, cnpj, ind, preco)
    if media5 is None and (lpa is None or vpa is None):
        return ""
    v = lambda x, c=2: "" if x is None else nf(x, c).replace(".", "")
    unid = "por unit" if n and n > 1 else "por ação"
    # resultado já calculado no HTML (quem lê sem JavaScript, como o Google, vê o número); o navegador recalcula ao editar
    def meio_acima(x, casas):   # arredonda como o navegador (meio para cima sobre o número escrito por extenso)
        return float(Decimal(repr(x)).quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP))
    def res(valor, vazio="–"):
        if valor is None:
            return vazio, "–", ""
        m = (valor / preco - 1) * 100
        return (brl(meio_acima(valor, 2)), f'{"+" if m > 0 else "−" if m < 0 else ""}{nf(meio_acima(abs(m), 1), 1)}%',
                ("up" if m > 0 else "dn" if m < 0 else ""))
    # mesmos números arredondados que aparecem nos campos, para o navegador chegar ao mesmo resultado
    m5r, lr, vr = (round(media5, 4) if media5 else None), (round(lpa, 2) if lpa is not None else None), (round(vpa, 2) if vpa is not None else None)
    bz_v, bz_m, bz_c = res(m5r / 0.06 if m5r else None)
    gr_v, gr_m, gr_c = res(math.sqrt(22.5 * lr * vr) if lr and vr and lr > 0 and vr > 0 else None,
                           "não se aplica (LPA ou VPA ≤ 0)")
    bazin = (f'<div class="calc" data-calc="bazin" data-preco="{preco}"><h3>Fórmula de Bazin</h3>'
             f'<p class="formula">dividendos médios por ano ÷ taxa mínima desejada</p>'
             f'<div class="calc-in"><label>Dividendos + JCP médios {unid} (R$)<input inputmode="decimal" data-c="d" value="{v(media5, 4)}"></label>'
             f'<label>Taxa (% ao ano)<input inputmode="decimal" data-c="t" value="6"></label></div>'
             f'<p class="calc-res">Resultado da fórmula: <strong data-r="v">{bz_v}</strong></p>'
             f'<p class="calc-res">Diferença para o preço de {brl(preco)}: <strong data-r="m" class="{bz_c}">{bz_m}</strong></p>'
             f'<p class="sm">Preenchido com a média de {anos5[0] if anos5 else ""} a {anos5[-1] if anos5 else ""} (anos completos, pela data-com, ajustada por desdobramentos): '
             + " · ".join(f"{a}: {nf(dps.get(a, 0.0), 2)}" for a in anos5) +
             '. 2025 pode incluir antecipações de dezembro por causa da nova tributação. Troque os números para testar outros cenários.</p></div>') if media5 else ""
    graham = (f'<div class="calc" data-calc="graham" data-preco="{preco}"><h3>Fórmula de Graham</h3>'
              f'<p class="formula">√(fator × LPA × VPA)</p>'
              f'<div class="calc-in"><label>LPA, lucro {unid} em 12 meses (R$)<input inputmode="decimal" data-c="l" value="{v(lpa)}"></label>'
              f'<label>VPA, patrimônio {unid} (R$)<input inputmode="decimal" data-c="p" value="{v(vpa)}"></label>'
              f'<label>Fator (15 × 1,5)<input inputmode="decimal" data-c="f" value="22,5"></label></div>'
              f'<p class="calc-res">Resultado da fórmula: <strong data-r="v">{gr_v}</strong></p>'
              f'<p class="calc-res">Diferença para o preço de {brl(preco)}: <strong data-r="m" class="{gr_c}">{gr_m}</strong></p>'
              f'<p class="sm">LPA e VPA com o lucro dos últimos 12 meses e o patrimônio do último balanço (controladores), divididos pelas ações em circulação'
              f'{f" e multiplicados por {n} (ações por unit)" if n and n > 1 else ""}. A fórmula não funciona com prejuízo ou patrimônio negativo.</p></div>') if lpa is not None and vpa is not None else ""
    if not bazin and not graham:
        return ""
    return (f'<section class="cd"><h2>Calculadoras</h2>'
            f'<p class="sm">Duas fórmulas clássicas, já preenchidas com os números públicos desta ação. São contas, não opinião: o resultado muda muito com '
            f'as premissas e <strong>não é preço-alvo nem recomendação de investimento</strong>. Diferença positiva = resultado da fórmula acima do preço atual.</p>'
            f'<div class="g2 oper-g">{bazin}{graham}</div></section>')


def dados_calc(B, acoes) -> dict:
    """Números de cada ação para as calculadoras da /calculadoras/: [preço, dividendos médios 5 anos, LPA, VPA, unit?]."""
    out = {}
    for tk in acoes:
        try:
            ult = B.ultimo(tk)
            preco = ult[4] if ult else None
            if not preco:
                continue
            cnpj = B.tk_emp[tk]
            _, _, media5, lpa, vpa, n = entradas_calc(B, tk, cnpj, indicadores(B, cnpj, B.ult_pregao), preco)
            if media5 is None and (lpa is None or vpa is None):
                continue
            out[tk] = [round(preco, 2), round(media5, 4) if media5 else None, round(lpa, 2) if lpa is not None else None,
                       round(vpa, 2) if vpa is not None else None, 1 if n and n > 1 else 0, B.emp[cnpj]["nome"]]
        except Exception:  # noqa: BLE001  (uma ação com dado faltando não derruba a página)
            continue
    return out


def pg_calculadoras(B, dc: dict) -> str:
    """Hub das calculadoras: Bazin e Graham com o código da ação (números preenchidos e editáveis) e links para os simuladores."""
    pad = next((tk for tk in ("PETR4", "ITUB4", "BBAS3", "VALE3") if tk in dc and dc[tk][1] and dc[tk][2] and dc[tk][3]), None) or next(iter(dc), None)
    pr, d5, lpa, vpa, unit, _ = dc.get(pad) or [None] * 6
    v = lambda x, c=2: "" if x is None else nf(x, c).replace(".", "")
    nome = esc(B.emp[B.tk_emp[pad]]["nome"]) if pad else ""
    opc = "".join(f'<option value="{tk}">' for tk in sorted(dc))
    def res(val):
        if val is None or not pr:
            return "–", "–", ""
        m = (val / pr - 1) * 100
        return brl(val), f'{"+" if m > 0 else "−" if m < 0 else ""}{nf(abs(m), 1)}%', ("up" if m > 0 else "dn" if m < 0 else "")
    bz = res(d5 / 0.06 if d5 else None)
    gr = res(math.sqrt(22.5 * lpa * vpa) if lpa and vpa and lpa > 0 and vpa > 0 else None)
    campo_preco = f'<label>Preço da ação (R$)<input inputmode="decimal" data-c="preco" data-k="0" value="{v(pr)}"></label>'
    bazin = (f'<div class="calc" data-calc="bazin" data-preco="{pr or 0}"><h3>Fórmula de Bazin</h3>'
             f'<p class="formula">dividendos médios por ano ÷ taxa mínima desejada</p>'
             f'<div class="calc-in">{campo_preco}<label>Dividendos + JCP médios por ação (R$)<input inputmode="decimal" data-c="d" data-k="1" value="{v(d5, 4)}"></label>'
             f'<label>Taxa (% ao ano)<input inputmode="decimal" data-c="t" value="6"></label></div>'
             f'<p class="calc-res">Resultado da fórmula: <strong data-r="v">{bz[0]}</strong></p>'
             f'<p class="calc-res">Diferença para o preço: <strong data-r="m" class="{bz[2]}">{bz[1]}</strong></p>'
             f'<p class="sm">Preço máximo para que os dividendos médios dos últimos 5 anos rendam a taxa escolhida. Décio Bazin usava 6% ao ano.</p></div>')
    graham = (f'<div class="calc" data-calc="graham" data-preco="{pr or 0}"><h3>Fórmula de Graham</h3>'
              f'<p class="formula">√(fator × LPA × VPA)</p>'
              f'<div class="calc-in">{campo_preco}<label>LPA, lucro por ação em 12 meses (R$)<input inputmode="decimal" data-c="l" data-k="2" value="{v(lpa)}"></label>'
              f'<label>VPA, patrimônio por ação (R$)<input inputmode="decimal" data-c="p" data-k="3" value="{v(vpa)}"></label>'
              f'<label>Fator (15 × 1,5)<input inputmode="decimal" data-c="f" value="22,5"></label></div>'
              f'<p class="calc-res">Resultado da fórmula: <strong data-r="v">{gr[0] if gr[0] != "–" else "não se aplica (LPA ou VPA ≤ 0)"}</strong></p>'
              f'<p class="calc-res">Diferença para o preço: <strong data-r="m" class="{gr[2]}">{gr[1]}</strong></p>'
              f'<p class="sm">Valor de referência de Benjamin Graham para ações com P/L de até 15 e P/VP de até 1,5. Não funciona com prejuízo ou patrimônio negativo.</p></div>')
    ferr = [("/tesouro/simulador/", "Simulador de renda fixa", "Quanto o dinheiro vira no Tesouro Direto, em CDB, LCI, LCA e na poupança, já descontado o imposto."),
            ("/opcoes/simulador/", "Simulador de opções", "Monte uma operação com opções e veja o resultado no vencimento, o ponto de empate e a perda máxima."),
            ("/rankings/maior-diferenca-graham/", "Ranking da fórmula de Graham", "As ações com o preço mais abaixo do resultado da fórmula, calculado todo dia."),
            ("/carteira/", "Minha carteira", "Acompanhe as suas ações, fundos e títulos, com a variação do dia e os proventos."),
            ("/filtro/", "Filtro de ações", "Filtre as ações por P/L, P/VP, dividend yield, ROE e outros indicadores.")]
    lista = "".join(f'<li><a href="{h}"><strong>{t}</strong></a><span class="sm">{d}</span></li>' for h, t, d in ferr)
    corpo = (f'<section class="cd hero"><div><p class="eyebrow">Calculadoras</p><h1>Calculadoras de investimento: Bazin, Graham e renda fixa</h1>'
             f'<p class="lede">Digite o código de uma ação e as fórmulas de Bazin e de Graham vêm preenchidas com os números públicos dela: preço de fechamento da B3, '
             f'dividendos dos últimos 5 anos, lucro e patrimônio dos balanços na CVM. Todos os campos podem ser editados.</p></div></section>'
             f'<section class="cd"><h2>Bazin e Graham</h2><div class="calc-sel" id="calc-sel" data-indice="/dados/calc.json">'
             f'<label>Código da ação<input id="calc-tk" list="calc-lista" value="{pad or ""}" autocomplete="off" autocapitalize="characters" spellcheck="false"></label>'
             f'<datalist id="calc-lista">{opc}</datalist><p class="sm" id="calc-nome">{f"{pad}: {nome}, fechamento de {data_br(B.ult_pregao)}" if pad else ""}</p></div>'
             f'<div class="g2 oper-g">{bazin}{graham}</div>'
             f'<p class="sm">São contas, não opinião: o resultado muda muito com as premissas e <strong>não é preço-alvo nem recomendação de investimento</strong>. '
             f'Diferença positiva = resultado da fórmula acima do preço atual. Cada ação também tem as duas calculadoras na própria página.</p></section>'
             f'<section class="cd"><h2>Outras ferramentas</h2><ul class="mini calc-lista">{lista}</ul></section>'
             f'<section class="cd texto"><h2>Como as fórmulas funcionam</h2>'
             f'<p><strong>Bazin.</strong> Divide os dividendos e juros sobre capital próprio pagos por ano pela taxa mínima que o investidor quer receber. '
             f'Com dividendos médios de R$ 3 por ação e taxa de 6%, o resultado é R$ 50: acima desse preço, os dividendos passados renderiam menos de 6% ao ano. '
             f'A conta olha para trás e supõe que a empresa vai continuar pagando o mesmo.</p>'
             f'<p><strong>Graham.</strong> Multiplica o lucro por ação (LPA) pelo patrimônio por ação (VPA) e por 22,5, e tira a raiz quadrada. O 22,5 vem de 15 × 1,5: '
             f'os limites de P/L e P/VP que Benjamin Graham considerava razoáveis. A fórmula favorece empresas com lucro e patrimônio altos em relação ao preço, como bancos, '
             f'e ignora dívida, crescimento e a qualidade do lucro.</p>'
             f'<p class="sm">Fontes: cotações e proventos da B3; lucro e patrimônio dos balanços entregues à CVM. Números atualizados todo dia depois do fechamento do pregão.</p></section>')
    return pagina(B, "/calculadoras/", "Calculadoras de investimento: fórmula de Bazin, fórmula de Graham e renda fixa",
                  "Calcule a fórmula de Bazin e a de Graham de qualquer ação da B3, com os números já preenchidos, e simule Tesouro Direto, CDB, LCI e opções.",
                  corpo, "/calculadoras/")


def sobre_empresa(B, tk, cnpj):
    """Bloco recolhido: resumo editorial (empresas do Ibovespa) e ficha com dados oficiais da CVM."""
    e = B.emp[cnpj]
    f = e.get("ficha") or {}
    resumo = B.resumos.get(tk[:4])
    ctrl = [x for x in (B.acion.get(cnpj) or {}).get("lista", []) if x.get("controlador")]
    reais = [x for x in (B.acion.get(cnpj) or {}).get("lista", [])
             if not re.match(r"^(outros|a[çc][õo]es( em)? tesouraria|tesouraria|demais)", (x.get("nome") or "").strip().lower())]
    maior = max(reais or [{}], key=lambda x: x.get("total", 0))
    ativ = f.get("atividade", "")
    if ativ and ativ.isupper():   # algumas empresas escrevem tudo em maiúsculas
        ativ = ativ[0] + ativ[1:].lower()
    seg = next((t["segmento"] for t in e["tickers"] if t["ticker"] == tk), "")
    site = f.get("site", "")
    if site and not site.startswith("http"):
        site = "https://" + site
    itens = [("Atividade declarada à CVM", esc(ativ)) if ativ and not resumo else None,
             ("Fundação", f["fundacao"]) if f.get("fundacao") else None,
             ("Sede", esc(re.sub(r"\b(De|Do|Da|Dos|Das|E)\b", lambda m: m.group(1).lower(), f["sede"]))) if f.get("sede") else None,
             ("Controle", esc(f["controle"].replace(" Holding", "").replace(" holding", "").strip().capitalize())) if f.get("controle") else None,
             ("Controladores", esc(", ".join(nome_acionista(x["nome"]) for x in ctrl[:3]))) if ctrl
             else (("Maior acionista", f'{esc(nome_acionista(maior["nome"]))} ({pct(maior["total"], 1)})') if maior.get("nome") else None),
             ("Segmento de listagem", esc(seg)) if seg else None,
             ("Site", f'<a href="{esc(site)}" rel="noopener nofollow">{esc(site.split("//")[-1].rstrip("/"))}</a>') if site else None]
    ficha = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in (x for x in itens if x))
    if not resumo and not ficha:
        return ""
    return (f'<details class="cd sobre"><summary><h2>Sobre a empresa</h2>'
            f'<span class="sm">o que faz, sede e controle</span></summary>'
            + (f'<p class="resumo">{esc(resumo)}</p>' if resumo else "")
            + (f'<dl class="ficha">{ficha}</dl>' if ficha else "")
            + f'<p class="sm">{"Resumo editorial com base em informações públicas; " if resumo else ""}ficha com dados da CVM (FCA e Formulário de Referência).</p></details>')


def chip_ibov(B, tk, cnpj):
    """Peso da ação (e da empresa) na carteira do Ibovespa, com link para a composição completa."""
    if not B.ibov:
        return ""
    if tk not in B.ibov:
        return '<p class="ibov-linha">Não faz parte da carteira atual do Ibovespa · <a href="/ibovespa/">ver a composição do índice</a></p>'
    ordem = sorted(B.ibov, key=lambda t: -B.ibov[t])
    pos = ordem.index(tk) + 1
    outros = [t["ticker"] for t in B.emp[cnpj]["tickers"] if t["ticker"] in B.ibov and t["ticker"] != tk]
    soma = sum(B.ibov[t] for t in [tk] + outros)
    extra = f' · a empresa soma <strong>{pct(soma, 1)}</strong> ({" + ".join([tk] + outros)})' if outros else ""
    return (f'<p class="ibov-linha">Peso no Ibovespa: <strong>{pct(B.ibov[tk], 2)}</strong> ({pos}º de {len(B.ibov)} ações){extra} · '
            f'<a href="/ibovespa/">ver a composição do índice</a></p>')


def pg_acao(B: Base, tk: str) -> str:
    cnpj = B.tk_emp[tk]
    e = B.emp[cnpj]
    s = B.serie_ajustada(tk)
    ult = B.ultimo(tk)
    hoje_var = (s[-1][1] / s[-2][1] - 1) * 100 if len(s) >= 2 and s[-2][1] else None
    classe = next(t["classe"] for t in e["tickers"] if t["ticker"] == tk)
    seg = next((t["segmento"] for t in e["tickers"] if t["ticker"] == tk), "")
    ind = indicadores(B, cnpj, B.ult_pregao)
    hist = historico_pl(B, cnpj, 10)
    tot12, dy = B.dy12(tk)

    hero = f"""<section class="cd hero"><div>
<p class="eyebrow">Ação {esc(classe)} · {esc(e['setor'] or 'setor não informado')}{' · ' + esc(seg) if seg else ''}</p>
<h1>{esc(tk)} <span>{esc(e['nome'])}</span></h1>
<div class="preco"><strong>{brl(ult[4]) if ult else '–'}</strong>{f'<span class="{"up" if hoje_var > 0 else "dn"}">{"▲" if hoje_var > 0 else "▼"} {pct(abs(hoje_var), 1)} no dia</span>' if hoje_var else ''}</div>
<div class="chips">{chip(var_pct(s, 30), 'mês')}{chip(var_pct(s, 365), '12 meses')}<span class="chip">fechamento de {data_br(ult[0]) if ult else '–'}</span></div>
{chip_ibov(B, tk, cnpj)}{__import__("gerar_etf").linha_acao(B, tk)}{__import__("gerar_opcoes").linha_acao(B, tk)}
</div><div class="acoes-btn"><button type="button" class="btn" data-carteira="{esc(tk)}">+ Minha carteira</button></div></section>"""

    graf = (f'<section class="cd"><div class="cab"><h2>Cotação</h2>{seletor_periodo()}</div>'
            f'<p class="sm">Fechamento em R$, ajustado por desdobramentos e grupamentos</p>{graficos_periodo(s, f"Cotação de {tk}", "Preço (R$ por ação)")}</section>') if s else ""

    if ind:
        fin = ind["fin"]
        it = [("P/L", mult(ind["pl_x"])), ("P/VP", mult(ind["pvp"])), ("ROE", pct(ind["roe"])), ("Margem líquida", pct(ind["ml"]))]
        if not fin:
            it[2:2] = [("EV/EBITDA", mult(ind.get("ev_ebitda"))), ("Dív. líq./EBITDA", mult(ind.get("dl_ebitda")))]
            it.append(("Margem EBITDA", pct(ind.get("mebitda"))))
        it.append(("DY 12 meses", pct(dy)))
        it.append(("Valor de mercado", brl_abrev(ind["vm"])))
        tiles = "".join(f'<div class="ind"><p>{n}</p><strong>{v}</strong></div>' for n, v in it)
        nota = (f'Preço de {data_br(B.ult_pregao)} com o balanço até o {trimestre_rot(ind["fim"])} (12 meses).'
                + (" Empresa financeira: EBITDA e dívida líquida não se aplicam." if fin else "")
                + (" O DY de 12 meses inclui proventos parcelados para anos futuros (veja em Proventos)." if parcelas_futuras(B, tk, B.ult_pregao)[1] else ""))
        # DY mês a mês desta ação (preço e proventos da época)
        hist_dy = [(h[0], B.dy12(tk, h[0])[1]) for h in hist]
        termos = (termometro(ind["pl_x"], hist, "P/L")
                  + termometro(ind["pvp"], hist, "P/VP", fmt=lambda v: mult(v, 2), chave=2)
                  + ("" if fin else termometro(ind.get("ev_ebitda"), hist, "EV/EBITDA", chave=3, hi=100)
                     + termometro(ind.get("dl_ebitda"), hist, "Dív. líq./EBITDA", chave=4, lo=-20, hi=20))
                  + termometro(dy, hist_dy, "Dividend yield (12m)", fmt=pct, lo=-0.01, hi=60, alto_bom=True))
        indic = (f'<section class="cd"><h2>Indicadores</h2><p class="sm">{nota}</p><div class="inds">{tiles}</div>'
                 + (f'<h3 class="termo-tit">Termômetros: hoje contra a história da própria ação</h3>'
                    f'<p class="sm">Cada barra vai do menor ao maior valor mensal dos últimos 10 anos; o traço é hoje. '
                    f'Verde: múltiplo baixo, dívida baixa ou dividendo alto em relação ao passado da própria ação. '
                    f'Não diz se a ação está barata ou cara; empresas mudam com o tempo.</p>{termos}' if termos else "")
                 + '</section>')
    else:
        indic = '<section class="cd"><h2>Indicadores</h2><p class="sm">Sem balanços trimestrais suficientes na CVM para calcular os indicadores.</p></section>'

    # histórico dos múltiplos
    hgraf = ""
    if len(hist) >= 12:
        vals = sorted(h[1] for h in hist if h[1] and h[1] > 0)
        teto = vals[len(vals) // 2] * 4 if vals else None
        gpl = svg_linha([(h[0], h[1]) for h in hist if h[1] and h[1] > 0], f"P/L mensal de {e['nome']}", cor="#1d4e89", rot_y=lambda v: nf(v, 1), teto=teto, media=True, titulo_y="P/L (vezes)")
        gpv = svg_linha([(h[0], h[2]) for h in hist if h[2]], f"P/VP mensal de {e['nome']}", cor="#1d4e89", rot_y=lambda v: nf(v, 2), media=True, titulo_y="P/VP (vezes)")
        hgraf = (f'<div class="g2"><section class="cd"><h2>P/L ao longo do tempo</h2><p class="sm">Último pregão de cada mês, com o balanço conhecido na data. Meses com prejuízo ou P/L muito alto ficam de fora. Tracejado: média do período.</p>{gpl}</section>'
                 f'<section class="cd"><h2>P/VP ao longo do tempo</h2><p class="sm">Último pregão de cada mês. Tracejado: média do período.</p>{gpv}</section></div>')

    # resultados trimestrais (métricas nas linhas, trimestres nas colunas, como nos relatórios)
    b = B.bal.get(cnpj) or {}
    qs = quartos(b.get("q") or {})[-8:][::-1]
    res = ""
    if qs:
        fin = b.get("fin")
        ba = lambda x: "–" if x is None else brl_abrev(x).replace("R$ ", "")
        col = []
        for fim, v in qs:
            _, bal = ultimo_ate(b.get("bal") or {}, fim)
            bal = bal or {}
            _, l12 = ltm(b.get("q") or {}, fim)
            ebitda = v.get("ebit", 0) + v.get("da", 0) if "ebit" in v else None
            e12 = (l12.get("ebit", 0) + l12.get("da", 0)) if l12 and "ebit" in l12 else None
            luc = v.get("lucro_ctrl", v.get("lucro"))
            rec = v.get("receita")
            dl = (bal.get("divida", 0) - bal.get("caixa", 0)) if bal and not fin else None
            pl = bal.get("pl_ctrl", bal.get("pl"))
            l12luc = l12.get("lucro_ctrl", l12.get("lucro")) if l12 else None
            m = lambda a, c: a / c * 100 if a is not None and c else None
            col.append({
                "Receita líquida": ba(rec),
                "Lucro bruto": ba(v.get("bruto")) if "bruto" in v else "–",
                "Margem bruta": pct(m(v.get("bruto"), rec)) if "bruto" in v else "–",
                "EBIT": ba(v.get("ebit")) if "ebit" in v else "–",
                "EBITDA": ba(ebitda),
                "Margem EBITDA": pct(m(ebitda, rec)),
                "Lucro líquido": ba(luc),
                "Margem líquida": pct(m(luc, rec)),
                "Caixa e aplicações": ba(bal.get("caixa")) if bal else "–",
                "Dívida bruta": ba(bal.get("divida")) if bal else "–",
                "Dívida líquida": ba(dl),
                "Dív. líq./EBITDA (12m)": mult(dl / e12, 2) if dl is not None and e12 and e12 > 0 else "–",
                "Patrimônio líquido": ba(pl),
                "ROE (12m)": pct(l12luc / pl * 100) if l12luc is not None and pl and pl > 0 else "–",
            })
        linhas_ok = ["Receita líquida", "Lucro líquido", "Margem líquida", "Patrimônio líquido", "ROE (12m)"] if fin else list(col[0])
        sep = {"Lucro líquido", "Caixa e aplicações", "Patrimônio líquido"}
        cab = "<th>R$</th>" + "".join(f"<th>{trimestre_rot(f)}</th>" for f, _ in qs)
        corpo_t = "".join(f'<tr{" class=sep" if r in sep else ""}><td>{r}</td>' + "".join(f"<td>{c[r]}</td>" for c in col) + "</tr>" for r in linhas_ok)
        res = (f'<section class="cd"><h2>Resultados trimestrais</h2><p class="sm">Consolidado, CVM (ITR e DFP). Lucro atribuído aos controladores; '
               f'saldos no fim de cada trimestre; "12m" = últimos 12 meses.{" Empresa financeira: EBITDA e dívida não se aplicam. O lucro é o contábil, atribuído aos acionistas do banco. O lucro recorrente (ou ajustado) que o banco destaca no release exclui efeitos não recorrentes e pode ser diferente." if fin else ""} Arraste para o lado para ver os trimestres anteriores.</p>'
               f'<div class="tw"><table class="tb tb-t"><thead><tr>{cab}</tr></thead><tbody>{corpo_t}</tbody></table></div></section>')

    # proventos e calendário
    pv = B.proventos(tk)
    pend = B.anuncios_pendentes(cnpj)
    prov = ""
    if pv or pend:
        linhas = "".join(f'<tr><td>{esc(tipo_prov(x["tipo"]))}</td><td>{data_br(x["com"])}</td><td>{data_br(x["pag"]) or "–"}</td><td>{nf(x["valor"], 4)}</td></tr>' for x in pv[:12])
        prov = (f'<section class="cd"><h2>Dividendos e JCP</h2><p class="sm">Total com data-com nos últimos 12 meses: <strong>{brl(tot12, 2)} por ação</strong>. Fonte: B3</p>'
                f'{pendentes_html(pend)}'
                + (f'<div class="tw"><table class="tb"><thead><tr><th>Tipo</th><th>Data-com</th><th>Pagamento</th><th>R$/ação</th></tr></thead><tbody>{linhas}</tbody></table></div>'
                   f'<p class="sm">A B3 informa a data de pagamento só dos proventos mais recentes.</p>' if pv else "") + '</section>')
    cal_pag = calendario_pagamentos(pv, B.ult_pregao)
    cal = calendario_proventos(pv, B.ult_pregao)
    barras = barras_proventos(B, tk, pv, B.ult_pregao)
    anual = historico_anual(B, cnpj, e["nome"])
    duas = (f'{anual}{res}<div class="g2">{prov}{cal_pag or cal}</div>{cal if cal_pag else ""}{barras}') if anual or res or prov else ""

    # documentos
    docs = B.docs.get(cnpj) or []
    dhtml = ""
    if docs:
        itens, por_cat, n = "", {}, 0
        for d_ent, cat, tipo, esp, assunto, link in docs:
            tag = {"Fato Relevante": ("FATO RELEVANTE", "fr"), "Comunicado ao Mercado": ("COMUNICADO", "cm"), "Aviso aos Acionistas": ("AVISO AOS ACIONISTAS", "av")}[cat]
            if por_cat.get(tag[1], 0) >= 30:   # até 30 de cada tipo na página
                continue
            por_cat[tag[1]] = por_cat.get(tag[1], 0) + 1
            titulo = assunto or tipo or cat
            oculto = " hidden" if n >= 5 else ""
            n += 1
            itens += (f'<li data-cat="{tag[1]}"{oculto}><span class="dt">{data_br(d_ent[:10])}</span><span class="tag {tag[1]}">{tag[0]}</span>'
                      f'<a class="tit" href="{esc(link)}" rel="nofollow noopener">{esc(titulo)}</a></li>')
        dhtml = (f'<section class="cd"><div class="cab"><div><h2>Fatos relevantes e comunicados</h2><p class="sm">Documentos entregues à CVM, do mais recente ao mais antigo</p></div>'
                 f'<div class="seg" role="group" aria-label="Filtrar documentos"><button type="button" class="on" data-filtro="">Todos</button>'
                 f'<button type="button" data-filtro="fr">Fatos relevantes</button><button type="button" data-filtro="cm">Comunicados</button>'
                 f'<button type="button" data-filtro="av">Avisos</button></div></div><ul class="docs">{itens}</ul>'
                 f'<p class="sm">Toque no título para abrir o documento na CVM.</p><button type="button" class="btn on mais" data-mais{"" if n > 5 else " hidden"}>Ver mais</button></section>')

    # acionistas
    ac = B.acion.get(cnpj)
    ahtml = ""
    if ac and ac["lista"]:
        mx = max(x["total"] for x in ac["lista"]) or 1
        itens = ""
        for x in [x for x in ac["lista"] if x["total"] >= 0.01][:12]:
            nome = x["nome"]
            link = (f'<a href="/acionistas/{slug_acionista(x)}/">{esc(nome)}</a>' if pagina_acionista(x) else esc(nome))
            extra = ' <span class="ctrl">controlador</span>' if x["controlador"] else ""
            itens += (f'<div class="ac"><div class="ac-l"><span>{link}{extra}</span><span>{pct(x["total"], 2)}</span></div>'
                      f'<div class="ac-b"><i style="width:{x["total"] / mx * 100:.1f}%"></i></div></div>')
        ahtml = (f'<section class="cd"><h2>Principais acionistas</h2><p class="sm">{fonte_acionistas(ac)}, '
                 f'% do total de ações. Clique no acionista para ver em que mais ele investe.</p><div class="acs">{itens}</div></section>')

    # pares
    pares = sorted((c for c, x in B.emp.items() if x["setor"] == e["setor"] and c != cnpj and B.bal.get(c) and not c.startswith("BDR:")), key=lambda c: -(indicadores_cache(B, c) or {}).get("vm", 0))[:6]
    phtml = ""
    if pares and e["setor"]:
        linhas = ""
        for c in [cnpj] + pares:
            i = indicadores_cache(B, c)
            if not i:
                continue
            t = principal(B, c)
            nome = f'<strong>{esc(t)}</strong>' if c == cnpj else f'<a href="/acoes/{t.lower()}/">{esc(t)}</a>'
            linhas += (f'<tr{" class=hl" if c == cnpj else ""}><td>{nome}</td><td>{mult(i["pl_x"])}</td><td>{mult(i["pvp"])}</td>'
                       f'<td>{mult(i.get("ev_ebitda"))}</td><td>{mult(i.get("dl_ebitda"))}</td><td>{pct(i["roe"])}</td><td>{pct(B.dy12(t)[1])}</td><td>{brl_abrev(i["vm"])}</td></tr>')
        phtml = (f'<section class="cd"><h2>Comparação com o setor</h2><p class="sm">{esc(e["setor"])} · mesmo dia de preço, balanço mais recente de cada empresa</p>'
                 f'<div class="tw"><table class="tb"><thead><tr><th>Ação</th><th>P/L</th><th>P/VP</th><th>EV/EBITDA</th><th>Dív. líq./EBITDA</th><th>ROE</th><th>DY 12m</th><th>Valor de mercado</th></tr></thead>'
                 f'<tbody>{linhas}</tbody></table></div></section>')

    outros = [t["ticker"] for t in e["tickers"] if t["ticker"] != tk and B.serie(t["ticker"])]
    ohtml = (f'<p class="sm">Outras ações da empresa: ' + " · ".join(f'<a href="/acoes/{t.lower()}/">{t}</a>' for t in outros) + "</p>") if outros else ""
    corpo = (f'<p class="sm migalha"><a href="/acoes/">Ações</a> › {esc(tk)}</p>{hero}{sobre_empresa(B, tk, cnpj)}<div class="g2">{graf}{indic}</div>{bloco_operacional(B, tk)}{hgraf}{calculadoras(B, tk, cnpj, ind, ult[4] if ult else None)}{duas}{dhtml}{secao_acoes_tesouraria(B, tk, cnpj)}'
             f'<div class="g2">{ahtml}{phtml}</div>{ohtml}')
    desc = (f"{tk} ({e['nome']}): cotação, P/L, P/VP, dividendos, fatos relevantes, resultados trimestrais e principais acionistas. Dados da B3 e da CVM.")
    return pagina(B, f"/acoes/{tk.lower()}/", f"{tk}: cotação, indicadores, dividendos e fatos relevantes", desc, corpo)


_CACHE_IND = {}


def indicadores_cache(B, cnpj):
    if cnpj not in _CACHE_IND:
        _CACHE_IND[cnpj] = indicadores(B, cnpj, B.ult_pregao)
    return _CACHE_IND[cnpj]


# ---------------------------------------------------------------- acionistas
SUFIXOS = re.compile(r"\b(inc|ltd|ltda|llc|lp|plc|corp|corporation|co|company|s ?a|s ?a ?r ?l|limited|the)\b")


PREFIXOS_ACIONISTA = re.compile(r"^(fundos?( de investimento)? (administrados?|geridos?|sob gest[aã]o)( pel[ao]s?| por)?|carteiras? (administradas?|geridas?) por)\s+", re.I)


def nome_acionista(nome: str) -> str:
    """Nome para exibir: sem observações entre parênteses nem 'fundos geridos por'."""
    n = re.sub(r"\s*[\(\[].*?[\)\]]", "", nome).strip(" -–,;")
    n = re.sub(r"\s+[-–]\s+[A-Z0-9]{3,}$", "", n)
    return PREFIXOS_ACIONISTA.sub("", n).strip() or nome


def chave_acionista(x) -> str:
    n = unicodedata.normalize("NFD", nome_acionista(x["nome"])).encode("ascii", "ignore").decode().lower()
    n = SUFIXOS.sub(" ", re.sub(r"[^a-z0-9 ]+", " ", n))
    return re.sub(r"[^a-z0-9]", "", n)


def pagina_acionista(x) -> bool:
    """Só empresas, fundos e entidades (pessoa jurídica) ganham página; pessoas físicas, não."""
    if NAO_ACIONISTA.match(x["nome"]):
        return False
    tipo = (x.get("tipo") or "").lower()
    if "fís" in tipo or "fis" in tipo or tipo.startswith("pf"):
        return False
    return "jur" in tipo or tipo.startswith("pj") or len(re.sub(r"\D", "", x.get("doc") or "")) == 14 or "estrangeir" in tipo


_SLUGS = {}
REDIR_ACIONISTAS = {}   # endereço antigo → endereço da página unificada
# raiz do CNPJ (8 primeiros dígitos) → nome da página única, para entidades que aparecem com várias grafias
UNIFICAR_CNPJ = {
    "00383281": "BNDESPAR (BNDES Participações S.A.)",
    "33657248": "BNDES (Banco Nacional de Desenvolvimento Econômico e Social)",   # o banco; o BNDESPAR é a empresa de participações dele
    # BTG: a gestora aparece como "BTGP Gestão", "BTG Pactual Gestão e Consultoria (de Investimento[s]) Ltda"; o banco também
    # como "BTG Pactual". As holdings (BTG Pactual Holding S.A. e Holding Financeira) têm CNPJ próprio e seguem separadas.
    "12695840": "BTG Pactual Gestão e Consultoria de Investimentos Ltda.",
    "30306294": "Banco BTG Pactual S.A.",
}


def slug_acionista(x) -> str:
    return _SLUGS.get(chave_acionista(x)) or slugify(x["nome"])


def monta_acionistas(B: Base) -> dict:
    grupos = {}
    for cnpj, a in B.acion.items():
        for x in a["lista"]:
            if not pagina_acionista(x) or x["total"] < 1:
                continue
            k = chave_acionista(x)
            g = grupos.setdefault(k, {"nomes": {}, "pos": []})
            nm = nome_acionista(x["nome"])
            g["nomes"][nm] = g["nomes"].get(nm, 0) + 1
            g["pos"].append((cnpj, x, a["data"]))
    usados = set()
    for k, g in grupos.items():
        nome = max(g["nomes"], key=g["nomes"].get)
        g["nome"] = nome
        s = slugify(nome) or k
        while s in usados:
            s += "-2"
        usados.add(s)
        _SLUGS[k] = s
        g["slug"] = s
    # mesma entidade (mesma raiz de CNPJ) escrita de jeitos diferentes nos formulários: vira uma página só.
    # A página que fica é a da grafia com mais empresas (o endereço mais conhecido); as outras redirecionam para ela.
    for raiz, nome in UNIFICAR_CNPJ.items():
        ks = [k for k, g in grupos.items() if any(re.sub(r"\D", "", x.get("doc") or "")[:8] == raiz for _, x, _ in g["pos"])]
        if len(ks) < 2:
            if ks:
                grupos[ks[0]]["nome"] = nome
            continue
        # fica a página com mais empresas; no empate, a que já tem o endereço do nome unificado
        alvo = max(ks, key=lambda k: (len(grupos[k]["pos"]), grupos[k]["slug"] == slugify(nome)))
        ga = grupos[alvo]
        ga["nome"] = nome
        for k in ks:
            if k == alvo:
                continue
            g = grupos.pop(k)
            REDIR_ACIONISTAS[g["slug"]] = ga["slug"]
            _SLUGS[k] = ga["slug"]
            for nm, c in g["nomes"].items():
                ga["nomes"][nm] = ga["nomes"].get(nm, 0) + c
            ga["pos"] += g["pos"]
        # a mesma empresa aparece uma vez só: fica a linha mais recente (e, no empate, a maior participação)
        por_emp = {}
        for p in ga["pos"]:
            q = por_emp.get(p[0])
            if q is None or (p[2] or "", p[1]["total"]) > (q[2] or "", q[1]["total"]):
                por_emp[p[0]] = p
        ga["pos"] = list(por_emp.values())
    return grupos


def fonte_acionistas(ac: dict) -> str:
    """Origem da posição acionária. O Formulário de Referência usa 31/12 do ano do exercício como "data de referência"
    (o de 2026 é entregue ao longo de 2026 e leva 31/12/2026); data futura não é posição: aí mostra o ano do formulário
    e a alteração mais recente informada entre os acionistas."""
    d = ac.get("data") or ""
    if d and d <= dt.date.today().isoformat():
        return f"Formulário de Referência (CVM), posição de {data_br(d)}"
    alt = max((x.get("alterado") or "" for x in ac.get("lista", []) if (x.get("alterado") or "") <= dt.date.today().isoformat()), default="")
    return f"Formulário de Referência {d[:4]} (CVM)" + (f", última alteração informada em {data_br(alt)}" if alt else ", versão mais recente")


def pg_acionista(B: Base, g: dict) -> str:
    linhas = ""
    for cnpj, x, d in sorted(g["pos"], key=lambda p: -p[1]["total"]):
        tk = principal(B, cnpj)
        linhas += (f'<tr><td class="nm"><a href="/acoes/{tk.lower()}/"><strong>{esc(tk)}</strong></a><br><span class="sm">{esc(B.emp[cnpj]["nome"])}</span></td>'
                   f'<td>{pct(x["on"], 2) if x["on"] is not None else "–"}</td><td>{pct(x["pn"], 2) if x["pn"] is not None else "–"}</td>'
                   f'<td><strong>{pct(x["total"], 2)}</strong></td><td>{"sim" if x["controlador"] else ""}</td><td>{data_br(d)}</td></tr>')
    n = len(g["pos"])
    corpo = (f'<p class="sm migalha"><a href="/acionistas/">Acionistas</a> › {esc(g["nome"])}</p>'
             f'<section class="cd hero"><div><p class="eyebrow">Acionista</p><h1>{esc(g["nome"])}</h1>'
             f'<p class="lede">Participação relevante em {n} {"empresa" if n == 1 else "empresas"} listadas na B3, segundo o Formulário de Referência de cada uma.</p></div></section>'
             f'<section class="cd"><h2>Onde investe</h2><p class="sm">Participações informadas pelas empresas à CVM (em geral, a partir de 5% de uma classe de ações).</p>'
             f'<div class="tw"><table class="tb"><thead><tr><th>Empresa</th><th>% ON</th><th>% PN</th><th>% total</th><th>Controlador</th><th>Posição em</th></tr></thead><tbody>{linhas}</tbody></table></div></section>')
    return pagina(B, f"/acionistas/{g['slug']}/", f"{g['nome']}: participações em empresas da B3", f"Empresas da B3 em que {g['nome']} tem participação relevante, com percentual de ações ON, PN e total.", corpo, "/acionistas/")


def pg_acionistas(B: Base, grupos: dict) -> str:
    lst = sorted(grupos.values(), key=lambda g: (-len(g["pos"]), g["nome"]))
    linhas = "".join(f'<tr><td><a href="/acionistas/{g["slug"]}/">{esc(g["nome"])}</a></td><td>{len(g["pos"])}</td></tr>' for g in lst)
    corpo = (f'<section class="cd hero"><div><p class="eyebrow">Acionistas</p><h1>Quem são os grandes acionistas da bolsa</h1>'
             f'<p class="lede">Gestoras, fundos de pensão, empresas e governos com participação relevante em empresas da B3. Clique para ver a carteira de cada um.</p></div></section>'
             f'<section class="cd"><div class="tw"><table class="tb"><thead><tr><th>Acionista</th><th>Empresas</th></tr></thead><tbody>{linhas}</tbody></table></div></section>')
    return pagina(B, "/acionistas/", "Grandes acionistas das empresas da B3", "Lista de gestoras, fundos e empresas com participação relevante em companhias abertas brasileiras.", corpo, "/acionistas/")


# ---------------------------------------------------------------- início e proventos
def url_ativo(B, tk) -> str:
    return f"/bdrs/{tk.lower()}/" if B.eh_bdr(tk) else f"/acoes/{tk.lower()}/"


def linha_tabela(B, tk, pos=None, extra=None):
    cnpj = B.tk_emp[tk]
    i = indicadores_cache(B, cnpj)
    s = B.serie(tk)
    dia = (s[-1][4] / s[-2][4] - 1) * 100 if len(s) >= 2 and s[-2][4] else None
    return (f'<tr>{f"<td>{pos}</td>" if pos else ""}<td class="nm"><a href="{url_ativo(B, tk)}"><strong>{tk}</strong></a><br><span class="sm">{esc(B.emp[cnpj]["nome"][:34])}</span></td>'
            f'{f"<td><strong>{extra}</strong></td>" if extra is not None else ""}<td>{brl(s[-1][4])}</td><td class="{"up" if (dia or 0) > 0 else "dn" if (dia or 0) < 0 else ""}">{pct(dia, 1, True)}</td>'
            f'<td>{mult(i["pl_x"]) if i else "–"}</td><td>{mult(i["pvp"]) if i else "–"}</td><td>{pct(B.dy12(tk)[1])}</td>'
            f'<td>{brl_abrev(i["vm"]) if i else "–"}</td></tr>')


CAB_TABELA = "<th>Ação</th><th>Preço</th><th>Dia</th><th>P/L</th><th>P/VP</th><th>DY 12m</th><th>Valor de mercado</th>"


def caixa_busca(rotulo="Buscar uma ação") -> str:
    return (f'<section class="cd busca-grande"><h2>{rotulo}</h2><label class="sm" for="busca2">Digite o código (ex.: PETR4) ou o nome da empresa</label>'
            '<div class="bg-in"><input id="busca2" type="search" placeholder="Ex.: VALE3, Itaú, Weg" autocomplete="off" data-indice="/busca.json" data-res="busca2-res" data-so-acoes></div>'
            '<ul id="busca2-res" class="busca-res fixo"></ul></section>')


def blocos_mercados(B: Base, bdrs, fiis, etfs, tds) -> str:
    """Home: os outros mercados do site em cartões curtos (FIIs, Fiagros e FI-Infra, BDRs, ETFs, Tesouro e proventos da semana)."""
    import gerar_etf as ge
    import gerar_fii as gf
    import gerar_tesouro as gt

    def dia(tk):
        sr = B.serie(tk)
        return (sr[-1][4] / sr[-2][4] - 1) * 100 if len(sr) >= 2 and sr[-2][4] and sr[-1][0] == B.ult_pregao else None

    def giro(tk):
        return sum(l[5] for l in B.serie(tk)[-21:])

    def cartao(titulo, tks, nome, url, link, rotulo, n=5):
        top = sorted(tks, key=lambda t: -giro(t))[:n]
        if not top:
            return ""
        li = "".join(f'<li><a href="{url(t)}"><strong>{t}</strong></a><span class="sm">{esc(nome(t)[:22])}</span>'
                     + (f'<span class="{"up" if v > 0 else "dn" if v < 0 else ""}">{pct(v, 1, True)}</span>' if (v := dia(t)) is not None else "<span>–</span>")
                     + "</li>" for t in top)
        return (f'<section class="cd"><h2>{titulo}</h2><p class="sm">Os mais negociados no último mês, com a variação do dia.</p>'
                f'<ul class="mini">{li}</ul><p class="sm"><a href="{link}">{rotulo} →</a>'
                + (' · <a href="/fi-infra/">Todos os FI-Infra →</a>' if link == "/fiagros/" else "") + '</p></section>')

    fii_nome = lambda t: gf.resumo(B, t)["nome"]   # noqa: E731
    classe = lambda t: gf.classe_de(B, B.fii_tk[t])   # noqa: E731
    so_fii = [t for t in fiis if classe(t) == "fii"]
    outros = [t for k in ("fiagro", "infra") for t in sorted((t for t in fiis if classe(t) == k), key=lambda t: -giro(t))[:3]]   # 3 de cada
    cards = [cartao("FIIs", so_fii, fii_nome, lambda t: gf.url_tk(B, t), "/fiis/", "Todos os FIIs"),
             cartao("Fiagros e FI-Infra", outros, fii_nome, lambda t: gf.url_tk(B, t), "/fiagros/", "Todos os Fiagros", n=6),
             cartao("BDRs", list(bdrs), lambda t: B.emp[B.tk_emp[t]]["nome"], lambda t: f"/bdrs/{t.lower()}/", "/bdrs/", "Todos os BDRs"),
             cartao("ETFs", list(etfs), lambda t: ge.resumo(B, t)["nome"], ge.url, "/etfs/", "Todos os ETFs")]
    # Tesouro: um título de referência de cada tipo
    td = ""
    if tds:
        base = dt.date.fromisoformat(gt.carregar(B).get("data_base") or B.ult_pregao)
        ref = []
        for tipo, anos in (("Tesouro Selic", 2), ("Tesouro Prefixado", 4), ("Tesouro IPCA+", 9), ("Tesouro IPCA+", 20)):
            cs = [t for t in tds if t["tipo"] == tipo and t not in ref]
            if cs:
                ref.append(min(cs, key=lambda t: abs((dt.date.fromisoformat(t["venc"]) - base).days / 365 - anos)))
        li = "".join(f'<li><a href="{gt.url(t)}"><strong>{esc(gt.nome_tit(t))}</strong></a><span><strong>{gt.fmt_taxa(t, t["h"][-1][1])}</strong></span></li>' for t in ref)
        td = (f'<section class="cd"><h2>Tesouro Direto</h2><p class="sm">Taxa de compra de {data_br(base.isoformat())}, ao ano.</p>'
              f'<ul class="mini">{li}</ul><p class="sm"><a href="/tesouro/">Todos os títulos</a> · <a href="/tesouro/simulador/">Simulador de renda fixa →</a> · <a href="/calculadoras/">Calculadoras de Bazin e Graham →</a></p></section>')
    # proventos da semana: data-com que ainda vem (quem comprar até lá recebe) e pagamentos dos próximos 7 dias
    hoje = B.ult_pregao
    fim = (dt.date.fromisoformat(hoje) + dt.timedelta(days=7)).isoformat()
    urls = {t: gf.url_tk(B, t) for t in fiis} | {t: ge.url(t) for t in etfs} | {t: f"/bdrs/{t.lower()}/" for t in bdrs}
    com, pag = [], []
    for t in list(B.tk_emp) + list(fiis) + list(etfs):
        u = urls.get(t) or (f"/acoes/{t.lower()}/" if not B.tk_emp.get(t, "").startswith("BDR:") and B.serie(t) else None)
        if not u:
            continue
        vistos = set()
        for x in B.proventos(t):
            if str(x.get("tipo", "")).upper().startswith(("AMORT", "REST")):
                continue
            if hoje < x["com"] <= fim:
                com.append((x["com"], -giro(t), t, x, u))
            elif hoje < (x.get("pag") or "") <= fim and (x["pag"], x["valor"]) not in vistos:
                vistos.add((x["pag"], x["valor"]))
                pag.append((x["pag"], -giro(t), t, x, u))

    def lista_prov(itens, rot):
        # os 8 mais negociados, em ordem de data (chave explícita: dois proventos do mesmo papel no mesmo dia empatavam
        # na data e no giro, e o sort caía na comparação de dicts, que derrubou a geração do site de 15 a 19/12/2026)
        itens = sorted(sorted(itens, key=lambda i: i[1])[:8], key=lambda i: (i[0], i[1], i[2]))
        return "".join(f'<li><a href="{u}"><strong>{t}</strong></a><span class="sm">{rot} {data_br(d)[:5]}</span><span>R$ {nf(x["valor"], 4 if x["valor"] < 0.1 else 2)}</span></li>'
                       for d, _, t, x, u in itens)
    pv = '<section class="cd"><div class="cab"><h2>Proventos desta semana</h2><a class="ir" href="/proventos/">Agenda de dividendos →</a></div>'
    if not com and not pag:
        pv += '<p class="sm">Nenhuma data-com ou pagamento de provento nos próximos 7 dias.</p>'
    if com or pag:
        if com:
            pv += (f'<p class="sm">Data-com nos próximos 7 dias ({len(com)}): quem tiver o papel no fim do pregão da data-com recebe.</p>'
                   f'<ul class="mini">{lista_prov(com, "data-com")}</ul>')
        if pag:
            pv += (f'<p class="sm">Pagamentos nos próximos 7 dias ({len(pag)}), dos papéis mais negociados. Valor bruto por ação ou cota.</p>'
                   f'<ul class="mini">{lista_prov(pag, "paga")}</ul>')
    n_pend = len({tk for _, tk, _ in pendentes_todas(B, [t for t in B.tk_emp if not B.tk_emp[t].startswith("BDR:") and B.serie(t)])})
    if n_pend:
        pv += (f'<p class="sm"><a href="/proventos/#anunciados">{n_pend} empresa{"s" if n_pend > 1 else ""} já anunci{"aram" if n_pend > 1 else "ou"} '
               f'dividendos ou JCP que a B3 ainda não registrou →</a></p>')
    pv += '<p class="sm"><a href="/proventos/">Agenda de dividendos das ações</a> · <a href="/fiis/agenda/">Agenda dos FIIs →</a></p></section>'
    # debêntures: as mais negociadas no mês, com a taxa indicativa da ANBIMA
    deb = ""
    import gerar_debentures as gd
    dcods = gd.codigos(B) if gd.carregar(B)["hoje"] else []
    if dcods:
        top = sorted(dcods, key=lambda c: -gd.resumo(B, c)["vol"])[:5]
        li = "".join(f'<li><a href="{gd.url(c)}"><strong>{c}</strong></a><span class="sm">{esc(gd.resumo(B, c)["emp"][:20])}{" · isenta" if gd.resumo(B, c)["isenta"] else ""}</span>'
                     f'<span><strong>{gd.fmt_tx(gd.resumo(B, c)["idx"], gd.resumo(B, c)["txi"])}</strong></span></li>' for c in top)
        deb = (f'<section class="cd"><h2>Debêntures</h2><p class="sm">As mais negociadas no último mês, com a taxa indicativa da ANBIMA de {data_br(gd.carregar(B)["data"])}.</p>'
               f'<ul class="mini">{li}</ul><p class="sm"><a href="/debentures/isentas/">Isentas de IR</a> · <a href="/debentures/">Todas as debêntures →</a></p></section>')
    cards += [td, deb, pv]
    cards = [c for c in cards if c]
    if not cards:
        return ""
    return f'<h2 class="secao-home">Outros mercados</h2><div class="g2">{"".join(cards)}</div>'


def pg_inicio(B: Base, acoes: list, bdrs=(), fiis=(), etfs=(), tds=()) -> str:
    # Ibovespa: a B3 não publica a série diária do índice em dados abertos; o BOVA11 (ETF que replica o índice) serve de régua
    ref = "BOVA11"
    s = B.serie(ref)
    graf = ""
    if s:
        sa = [(l[0], l[4]) for l in s]
        dia = (sa[-1][1] / sa[-2][1] - 1) * 100 if len(sa) > 1 else None
        graf = (f'<section class="cd"><div class="cab"><div><p class="eyebrow">Ibovespa</p><h2>Como a bolsa andou</h2></div>{seletor_periodo()}</div>'
                f'<div class="chips">{chip(dia, "dia")}{chip(var_pct(sa, 30), "mês")}{chip(var_pct(sa, 365), "12 meses")}<span class="chip">fechamento de {data_br(sa[-1][0])}</span></div>'
                f'{graficos_periodo(sa, "Ibovespa (BOVA11)", "BOVA11 (R$ por cota)")}'
                f'<p class="sm">Medido pelo BOVA11, o fundo de índice que replica o Ibovespa (em R$ por cota).</p></section>')
    com_dia = []
    for tk in acoes:
        sr = B.serie(tk)
        if len(sr) >= 2 and sr[-2][4] and sr[-1][5] > 5e6:
            com_dia.append(((sr[-1][4] / sr[-2][4] - 1) * 100, tk))
    lista = lambda xs: "".join(f'<li><a href="/acoes/{t.lower()}/"><strong>{t}</strong></a><span class="sm">{esc(B.emp[B.tk_emp[t]]["nome"][:24])}</span>'
                               f'<span class="{"up" if v > 0 else "dn"}">{pct(v, 1, True)}</span></li>' for v, t in xs)
    altas, baixas = sorted(com_dia, reverse=True)[:6], sorted(com_dia)[:6]
    # 20 maiores empresas do Ibovespa por valor de mercado (um ticker por empresa: o mais negociado)
    por_emp = {}
    for tk in acoes:
        if B.ibov and tk not in B.ibov:
            continue
        c = B.tk_emp[tk]
        vol = sum(l[5] for l in B.serie(tk)[-60:])
        if c not in por_emp or vol > por_emp[c][1]:
            por_emp[c] = (tk, vol)
    top = sorted(por_emp.items(), key=lambda kv: -((indicadores_cache(B, kv[0]) or {}).get("vm") or 0))[:20]
    def peso(c):   # soma das ações da empresa na carteira do Ibovespa (ex.: PETR3 + PETR4)
        p = sum(B.ibov.get(t["ticker"], 0) for t in B.emp[c]["tickers"])
        return pct(p, 1) if p else "–"
    tab = "".join(linha_tabela(B, tk, n, peso(c)) for n, (c, (tk, _)) in enumerate(top, 1))
    corpo = (f'{graf}{caixa_busca()}'
             f'<div class="g2"><section class="cd"><h2>Maiores altas do dia</h2><ul class="mini">{lista(altas)}</ul></section>'
             f'<section class="cd"><h2>Maiores baixas do dia</h2><ul class="mini">{lista(baixas)}</ul></section></div>'
             f'{blocos_mercados(B, bdrs, fiis, etfs, tds)}'
             f'<section class="cd"><h2>As 20 maiores do Ibovespa</h2><p class="sm">Por valor de mercado, no fechamento de {data_br(B.ult_pregao)}. '
             f'"Peso no Ibovespa" é a participação da empresa na carteira do índice divulgada pela B3, somando todas as suas ações (ex.: PETR3 + PETR4); '
             f'juntas, estas 20 somam {pct(sum(sum(B.ibov.get(t["ticker"], 0) for t in B.emp[c]["tickers"]) for c, _ in top), 0)} do índice. '
             f'<a href="/ibovespa/">Ver todas as ações do Ibovespa e seus pesos</a>. Só ações com giro acima de R$ 5 milhões entram nas altas e baixas.</p>'
             f'<div class="tw"><table class="tb"><thead><tr><th>#</th>{CAB_TABELA.replace("<th>Ação</th>", "<th class=nm>Ação</th><th>Peso no Ibovespa</th>", 1)}</tr></thead><tbody>{tab}</tbody></table></div>'
             f'<p><a class="btn on" href="/acoes/">Ver todas as {len(acoes)} ações</a></p></section>')
    return pagina(B, "/", "Bolsa brasileira hoje: Ibovespa, ações, FIIs, ETFs e Tesouro Direto",
                  "Ibovespa, maiores altas e baixas do dia, as maiores empresas da B3, FIIs, Fiagros, BDRs, ETFs, taxas do Tesouro Direto e os proventos da semana.", corpo, "/")


def pg_todas(B: Base, acoes: list) -> str:
    ordem = sorted(acoes, key=lambda tk: -((indicadores_cache(B, B.tk_emp[tk]) or {}).get("vm") or 0))
    tab = "".join(linha_tabela(B, tk) for tk in ordem)
    corpo = (f'<section class="cd hero"><div><p class="eyebrow">Ações</p><h1>Todas as ações da B3</h1>'
             f'<p class="lede">{len(acoes)} ações negociadas nos últimos 30 dias, do maior valor de mercado para o menor. Fechamento de {data_br(B.ult_pregao)}.</p></div></section>'
             f'{caixa_busca()}<section class="cd"><div class="tw"><table class="tb"><thead><tr>{CAB_TABELA}</tr></thead><tbody>{tab}</tbody></table></div></section>')
    return pagina(B, "/acoes/", "Todas as ações da B3: cotação, P/L, P/VP e dividendos", "Lista de todas as ações da B3 com preço, variação do dia, P/L, P/VP, dividend yield e valor de mercado.", corpo, "/acoes/")


# Colunas do filtro: chave, rótulo, unidade digitada pelo usuário, casas, ajuda
FILTRO_COLS = [
    ("pl", "P/L", "x", 1, "Preço ÷ lucro por ação dos últimos 12 meses. Empresas com prejuízo ficam sem P/L."),
    ("pvp", "P/VP", "x", 2, "Preço ÷ patrimônio por ação."),
    ("dy", "DY 12m", "%", 1, "Dividendos + JCP dos últimos 12 meses ÷ preço."),
    ("roe", "ROE", "%", 1, "Lucro dos últimos 12 meses ÷ patrimônio."),
    ("ml", "Margem líquida", "%", 1, "Lucro ÷ receita, últimos 12 meses."),
    ("ev", "EV/EBITDA", "x", 1, "Valor da firma ÷ EBITDA. Não se aplica a bancos e seguradoras."),
    ("dle", "Dív. líq./EBITDA", "x", 1, "Dívida líquida ÷ EBITDA. Negativo = caixa maior que a dívida."),
    ("v12", "Variação 12m", "%", 1, "Variação do preço em 12 meses, ajustada por desdobramentos."),
    ("vm", "Valor de mercado", "R$ bi", 1, "Em bilhões de reais."),
    ("liq", "Liquidez diária", "R$ mi", 1, "Volume médio negociado por dia no último mês, em milhões de reais. Use mínimo e máximo para uma faixa."),
    ("tq", "Trimestres seguidos com lucro", "trimestres", 0,
     "Quantos trimestres seguidos, do mais recente para trás, a empresa teve lucro líquido (sem prejuízo). Mínimo 8 = nenhum prejuízo nos últimos 8 trimestres (2 anos). A conta vai até o primeiro balanço que temos (2015)."),
]
for _k, _r, *_ in [("pl", "P/L"), ("pvp", "P/VP"), ("ev", "EV/EBITDA"), ("dle", "Dív. líq./EBITDA"), ("dy", "DY 12m")]:
    FILTRO_COLS += [
        (_k + "_p", f"{_r}: percentil histórico", "0 a 100", 0,
         f"Onde o {_r} de hoje fica entre os valores mensais dos últimos 10 anos da própria ação: 0 = o menor, 100 = o maior. Precisa de 3 anos de histórico."),
    ]


# (coluna do filtro, nome, posição no histórico mensal ou "dy", limites válidos)
HIST_COLS = [("pl", "P/L", 1, (0, 200)), ("pvp", "P/VP", 2, (0, 200)), ("ev", "EV/EBITDA", 3, (0, 100)),
             ("dle", "Dív. líq./EBITDA", 4, (-20, 20)), ("dy", "DY 12m", "dy", (-0.01, 60))]


def posicao_historica(atual, valores, lo, hi, minimo=36):
    """Percentil (0 = menor valor dos últimos 10 anos, 100 = maior) e diferença para a mediana, em %."""
    vals = sorted(v for v in valores if v is not None and lo < v < hi)
    if atual is None or not lo < atual < hi or len(vals) < minimo:
        return None, None
    perc = sum(1 for v in vals if v < atual) / len(vals) * 100
    med = vals[len(vals) // 2]
    dmed = (atual / med - 1) * 100 if med > 0 else None   # mediana zero ou negativa: diferença em % não faz sentido
    return perc, dmed


def ind_por_papel(B, cnpj, ind):
    """Para BDRs: lucro e patrimônio (US$ da empresa) na base de 1 BDR em R$ (× dólar ÷ proporção), para LPA, VPA e Graham."""
    if not ind or not cnpj.startswith("BDR:"):
        return ind
    info = B.emp[cnpj].get("info") or {}
    r, fx = info.get("razao"), (1.0 if info.get("moeda") == "BRL" else B.dolar(B.ult_pregao))
    if not r or not fx:
        return None
    c = fx / r
    return dict(ind, lucro=ind["lucro"] * c if ind.get("lucro") is not None else None, pl=ind["pl"] * c if ind.get("pl") else None)


def trimestres_com_lucro(B, cnpj):
    """Trimestres consecutivos com lucro líquido positivo, do mais recente para trás (lucro dos controladores quando houver).
    None se não há trimestres ou se o último balanço tem mais de 9 meses."""
    q = quartos((B.bal.get(cnpj) or {}).get("q") or {})
    if not q or (dt.date.fromisoformat(B.ult_pregao) - dt.date.fromisoformat(q[-1][0])).days > 275:
        return None
    n, prox = 0, None
    for f, v in reversed(q):
        if prox and not 80 <= (dt.date.fromisoformat(prox) - dt.date.fromisoformat(f)).days <= 115:
            break
        luc = v.get("lucro_ctrl", v.get("lucro"))
        if luc is None or luc <= 0:
            break
        n, prox = n + 1, f
    return n


def dados_filtro(B: Base, acoes: list, indice=None) -> str:
    indice = B.ibov if indice is None else indice
    linhas = []
    for tk in acoes:
        cnpj = B.tk_emp[tk]
        e, i, s = B.emp[cnpj], indicadores_cache(B, cnpj) or {}, B.serie(tk)
        sa = B.serie_ajustada(tk)
        r = lambda v, c=4: None if v is None else round(v, c)
        liq = sum(l[5] for l in s[-21:]) / min(len(s), 21) if s else None
        hoje = {"pl": i.get("pl_x"), "pvp": i.get("pvp"), "ev": i.get("ev_ebitda"), "dle": i.get("dl_ebitda"), "dy": B.dy12(tk)[1]}
        hist = historico_pl(B, cnpj, 10) if i else []
        extra = []
        for k, _, pos, (lo, hi) in HIST_COLS:
            if pos == "dy":   # só meses depois do primeiro provento registrado (BDRs: a B3 só tem os recentes)
                pv = B.proventos(tk)
                ini = min(x["com"] for x in pv) if pv else "9999"
                vals = [B.dy12(tk, h[0])[1] for h in hist if h[0] >= ini]
            else:
                vals = [h[pos] for h in hist]
            perc, _ = posicao_historica(hoje[k], vals, lo, hi)
            extra.append(r(perc, 1))
        vm = i.get("vm")
        if vm and (e.get("info") or {}).get("moeda") == "BRL":   # BDR de empresa com balanço em reais: valor de mercado em dólar, como as outras
            vm = vm / (B.dolar(B.ult_pregao) or 1)
        linhas.append([tk, e["nome"][:40], e.get("setor") or "Outros", 1 if tk in indice else 0, r(s[-1][4], 2),
                       r(i.get("pl_x")), r(i.get("pvp")), r(hoje["dy"]), r(i.get("roe")), r(i.get("ml")),
                       r(i.get("ev_ebitda")), r(i.get("dl_ebitda")), r(var_pct(sa, 365)),
                       r(vm / 1e9 if vm else None), r(liq / 1e6 if liq else None), trimestres_com_lucro(B, cnpj)] + extra
                      + [1 if i.get("lucro") is not None and i["lucro"] <= 0 else 0])
    cols = (["tk", "nome", "setor", "ibov", "preco"] + [c[0] for c in FILTRO_COLS if not c[0].endswith("_p")]
            + [k + "_p" for k, *_ in HIST_COLS] + ["prej"])
    return json.dumps({"data": B.ult_pregao, "cols": cols, "linhas": linhas}, ensure_ascii=False, separators=(",", ":"))


FILTRO_COLS_BDR = [((k, r, "US$ bi", c, "Da empresa lá fora, em bilhões de dólares.") if k == "vm"
                    else (k, r, u, c, a.replace("Dividendos + JCP", "Dividendos por BDR").replace("da própria ação", "da própria BDR")))
                   for k, r, u, c, a in FILTRO_COLS]


def pg_filtro(B: Base, acoes: list, bdr: bool = False) -> str:
    cols = FILTRO_COLS_BDR if bdr else FILTRO_COLS
    setores = sorted({B.emp[B.tk_emp[tk]].get("setor") or "Outros" for tk in acoes})
    opcoes = ('<optgroup label="Indicadores de hoje">' + "".join(f'<option value="{k}">{r}</option>' for k, r, *_ in cols if not k.endswith("_p"))
              + '</optgroup><optgroup label="Comparado com a história da própria ' + ("BDR" if bdr else "ação") + '">'
              + "".join(f'<option value="{k}">{r}</option>' for k, r, *_ in cols if k.endswith("_p")) + "</optgroup>")
    meta = json.dumps([{"k": k, "r": r, "u": u, "c": c, "a": a} for k, r, u, c, a in cols], ensure_ascii=False)
    atalhos = [("P/L até 10", "pl=0~10"), ("P/VP até 1", "pvp=0~1"), ("DY acima de 6%", "dy=6~"),
               ("ROE acima de 15%", "roe=15~"), ("Dív. líq./EBITDA até 2", "dle=~2"), ("Caixa maior que a dívida", "dle=~0"), ("Liquidez acima de R$ 1 mi/dia", "liq=1~"),
               ("Liquidez entre R$ 1 mi e R$ 50 mi/dia", "liq=1~50"), ("Sem prejuízo nos últimos 8 trimestres", "tq=8~"),
               ("P/L entre os 20% mais baixos da própria história", "pl_p=~20"), ("P/VP entre os 20% mais baixos da própria história", "pvp_p=~20"),
               ("DY entre os 20% mais altos da própria história", "dy_p=80~")]
    if bdr:
        atalhos = [("P/L até 20", "pl=0~20"), ("ROE acima de 20%", "roe=20~"), ("Caixa maior que a dívida", "dle=~0"), ("DY acima de 2%", "dy=2~"),
                   ("Margem líquida acima de 20%", "ml=20~"), ("Liquidez acima de R$ 1 mi/dia", "liq=1~"),
                   ("P/L entre os 20% mais baixos da própria história", "pl_p=~20"), ("P/VP entre os 20% mais baixos da própria história", "pvp_p=~20")]
        nomes = json.dumps({"ibov": " BDRs do índice BDRX", "todas": " BDRs com página", "item": "BDR", "vazio": "Nenhuma BDR", "csv": "filtro-bdrs"}, ensure_ascii=False)
        corpo = (f'<p class="sm migalha"><a href="/bdrs/">BDRs</a> › Filtro</p><section class="cd hero"><div><p class="eyebrow">Filtro de BDRs</p><h1>Filtre as BDRs por indicador</h1>'
                 f'<p class="lede">Os mesmos filtros das ações, para as empresas de fora negociadas na B3 como BDR. '
                 f'Múltiplos calculados em dólar, com o balanço da SEC; dividend yield em reais, com os dividendos por BDR da B3. Fechamento de {data_br(B.ult_pregao)}.</p></div></section>'
                 f'<section class="cd filtro" id="filtro" data-meta=\'{esc(meta)}\' data-json="/dados/filtro-bdr.json" data-base="/bdrs/" data-nomes=\'{esc(nomes)}\'>'
                 f'<div class="f-lin"><label>BDRs<select id="f-univ"><option value="ibov">Só do índice BDRX</option><option value="todas">Todas com página</option></select></label>'
                 f'<label>Setor<select id="f-setor"><option value="">Todos</option>{"".join(f"<option>{esc(x)}</option>" for x in setores)}</select></label></div>')
    else:
        corpo = ""
    corpo = corpo or (f'<section class="cd hero"><div><p class="eyebrow">Filtro de ações</p><h1>Filtre as ações por indicador</h1>'
             f'<p class="lede">Escolha os indicadores, coloque o mínimo e/ou o máximo e veja na hora as ações que passam. '
             f'Dados do fechamento de {data_br(B.ult_pregao)}.</p></div></section>'
             f'<section class="cd filtro" id="filtro" data-meta=\'{esc(meta)}\' data-padrao="pl,pvp,liq,tq">'
             f'<div class="f-lin"><label>Ações<select id="f-univ"><option value="ibov">Só do Ibovespa</option><option value="todas">Todas da B3</option></select></label>'
             f'<label>Setor<select id="f-setor"><option value="">Todos</option>{"".join(f"<option>{esc(x)}</option>" for x in setores)}</select></label></div>')
    corpo += (f'<div id="f-regras"></div>'
             f'<div class="f-lin"><label>Adicionar filtro<select id="f-add"><option value="">Escolha um indicador…</option>{opcoes}</select></label></div>'
             f'<p class="sm">Atalhos: ' + " ".join(f'<button type="button" class="chip f-at" data-q="{q}">{esc(r)}</button>' for r, q in atalhos) +
             ' <button type="button" class="chip f-at" data-q="">Limpar</button></p>'
             f'<p class="f-tot" id="f-tot" aria-live="polite"></p>'
             f'<div class="tw"><table class="tb tb-t" id="f-tab"><thead></thead><tbody></tbody></table></div>'
             f'<p class="sm"><button type="button" class="btn" id="f-csv">Baixar resultado (CSV)</button> '
             f'<button type="button" class="btn" id="f-link">Copiar link deste filtro</button> <span id="f-msg" class="sm"></span></p>'
             f'<p class="sm">Toque no título de uma coluna para ordenar. Indicadores calculados com os balanços da {"SEC, as cotações das BDRs na B3 e o dólar PTAX" if bdr else "CVM e as cotações da B3"}, '
             f'como explicado em <a href="/sobre/">Sobre</a>; podem diferir dos números divulgados pelas empresas. '
             f'Os atalhos são só exemplos de filtro, <strong>não são recomendação de investimento</strong>.</p>'
             f'<p class="sm"><strong>Comparado com a história da própria ação:</strong> usa o valor de cada fim de mês dos últimos 10 anos (mínimo de 3 anos). '
             f'Percentil 0 = o menor valor do período, 100 = o maior; 50 = no meio da história da própria ação. '
             f'Uma ação pode estar abaixo da própria história porque a empresa mudou (fusão, margens menores, mais dívida, juros mais altos): '
             f'compare sempre com o que aconteceu com o negócio.</p>'
             f'<noscript><p>O filtro precisa de JavaScript. A lista completa está em <a href="{"/bdrs/" if bdr else "/acoes/"}">{"BDRs" if bdr else "Ações"}</a>.</p></noscript></section>'
             f'<script src="/filtro.js?v={CSS_V}" defer></script>')
    if bdr:
        corpo = corpo.replace("história da própria ação", "história da própria BDR")
        return pagina(B, "/bdrs/filtro/", "Filtro de BDRs por P/L, P/VP, ROE e dividendos",
                      "Filtre as BDRs negociadas na B3 por P/L, P/VP, ROE, margem, dívida, dividend yield, valor de mercado e liquidez.", corpo, "/bdrs/")
    return pagina(B, "/filtro/", "Filtro de ações da B3 por P/L, P/VP, dividendos e ROE",
                  "Filtre as ações do Ibovespa e da B3 por P/L, P/VP, dividend yield, ROE, margem, dívida, valor de mercado e liquidez.", corpo, "/filtro/")


def roe_anual(B, cnpj, anos=5):
    """ROE de cada ano civil fechado (lucro dos 4 trimestres ÷ patrimônio de dezembro), dos últimos N anos."""
    b = B.bal.get(cnpj) or {}
    q, bal = b.get("q") or {}, b.get("bal") or {}
    ult = int(B.ult_pregao[:4])
    out = []
    for a in range(ult - anos, ult):
        qs = [v for f, v in q.items() if f[:4] == str(a)]
        if len(qs) != 4:
            return None
        luc = sum(v.get("lucro_ctrl", v.get("lucro", 0)) for v in qs)
        _, sb = ultimo_ate(bal, f"{a}-12-31")
        pl = (sb or {}).get("pl_ctrl", (sb or {}).get("pl"))
        if not pl or pl <= 0:
            return None
        out.append(luc / pl * 100)
    return out


LIQ_RANKING = 5e6   # R$ por dia


def dados_rankings(B: Base, acoes: list, liq_min: float = None):
    """Uma ação por empresa (a mais negociada), com liquidez mínima, e as medidas de cada ranking."""
    liq_min = LIQ_RANKING if liq_min is None else liq_min
    por_emp = {}
    for tk in acoes:
        s = B.serie(tk)
        liq = sum(l[5] for l in s[-21:]) / min(len(s), 21) if s else 0
        c = B.tk_emp[tk]
        sit = (B.emp[c].get("situacao") or "").upper()
        if sit and sit != "FASE OPERACIONAL" or "RECUPERA" in B.emp[c]["nome"].upper():
            continue
        if liq >= liq_min and (c not in por_emp or liq > por_emp[c][1]):
            por_emp[c] = (tk, liq)
    linhas = []
    for c, (tk, liq) in por_emp.items():
        ind = indicadores_cache(B, c)
        if not ind:
            continue
        preco = B.ultimo(tk)[4]
        hist = historico_pl(B, c, 10)
        pl_p, pl_m = posicao_historica(ind.get("pl_x"), [h[1] for h in hist], 0, 200)
        pvp_p, pvp_m = posicao_historica(ind.get("pvp"), [h[2] for h in hist], 0, 200)
        _, _, _, lpa, vpa, _ = entradas_calc(B, tk, c, ind_por_papel(B, c, ind), preco)
        g = graham(lpa, vpa)
        roes = roe_anual(B, c)
        linhas.append({"tk": tk, "url": url_ativo(B, tk), "nome": B.emp[c]["nome"], "setor": B.emp[c].get("setor") or "", "preco": preco,
                       "pl": ind.get("pl_x"), "pvp": ind.get("pvp"), "roe": ind.get("roe"), "pl_p": pl_p, "pl_m": pl_m,
                       "pvp_m": pvp_m, "pvp_p": pvp_p, "graham": g, "graham_m": (g / preco - 1) * 100 if g else None,
                       "roe5": sum(roes) / len(roes) if roes else None, "roe_min": min(roes) if roes else None})
    return linhas


RANKINGS = [
    {"slug": "pl-abaixo-da-historia", "titulo": "Menor P/L em relação à própria história",
     "curto": "P/L perto da mínima histórica",
     "desc": "Ações com o P/L de hoje mais perto do menor valor dos últimos 10 anos da própria empresa (percentil histórico).",
     "chave": "pl_p", "ordem": 1, "col": ("Percentil do P/L", lambda r: nf(r["pl_p"], 0)), "extra": ("P/L hoje", lambda r: mult(r["pl"])),
     "filtro": "pl_p=~100&o=pl_p+",
     "metodo": "Percentil 0 = o menor P/L de fim de mês dos últimos 10 anos da empresa; 100 = o maior. Exige 3 anos de histórico e lucro positivo hoje."},
    {"slug": "pvp-abaixo-da-mediana", "titulo": "P/VP mais abaixo da mediana histórica",
     "curto": "P/VP abaixo da própria mediana",
     "desc": "Ações com o P/VP de hoje mais abaixo da mediana dos últimos 10 anos da própria empresa.",
     "chave": "pvp_m", "ordem": 1, "col": ("P/VP vs mediana", lambda r: pct(r["pvp_m"], 0, True)), "extra": ("P/VP hoje", lambda r: mult(r["pvp"], 2)),
     "filtro": "pvp_m=~0&o=pvp_m+",
     "metodo": "Diferença entre o P/VP de hoje e a mediana do P/VP de fim de mês dos últimos 10 anos. Exige 3 anos de histórico."},
    {"slug": "maior-roe-5-anos", "titulo": "Maior ROE médio nos últimos 5 anos",
     "curto": "ROE médio de 5 anos",
     "desc": "Empresas com o maior retorno sobre o patrimônio (ROE) médio nos últimos 5 anos fechados, sem nenhum ano negativo.",
     "chave": "roe5", "ordem": -1, "col": ("ROE médio 5 anos", lambda r: pct(r["roe5"], 1)), "extra": ("Menor ROE do período", lambda r: pct(r["roe_min"], 1)),
     "filtro": "roe=0~&o=roe-", "filtrar": lambda r: r["roe_min"] is not None and r["roe_min"] > 0,
     "metodo": "Média do ROE de cada ano civil (lucro dos controladores dos 4 trimestres ÷ patrimônio de dezembro). Só entram empresas com os 5 anos de balanço e ROE positivo em todos."},
    {"slug": "maior-diferenca-graham", "titulo": "Maior diferença para a fórmula de Graham",
     "curto": "Preço abaixo da fórmula de Graham",
     "desc": "Ações com o preço mais abaixo do resultado da fórmula de Graham, √(22,5 × LPA × VPA), calculada com os números públicos de hoje.",
     "chave": "graham_m", "ordem": -1, "col": ("Diferença para o preço", lambda r: pct(r["graham_m"], 0, True)), "extra": ("Resultado da fórmula", lambda r: brl(r["graham"])),
     "filtro": None,
     "metodo": "Fórmula de Graham com o lucro de 12 meses e o patrimônio do último balanço por ação. Favorece empresas com P/L e P/VP baixos, como bancos; não considera dívida, crescimento nem qualidade do lucro. É uma conta, não um preço-alvo."},
]


def top_ranking(linhas, R, n=6):
    ok = [r for r in linhas if r.get(R["chave"]) is not None and R.get("filtrar", lambda r: True)(r)]
    return sorted(ok, key=lambda r: R["ordem"] * r[R["chave"]])[:n], len(ok)


def tabela_ranking(R, top):
    cab = f'<tr><th>#</th><th class="nm">Ação</th><th>{R["col"][0]}</th><th>{R["extra"][0]}</th></tr>'
    corpo = "".join(f'<tr><td>{i}</td><td class="nm"><a href="{r.get("url") or "/acoes/" + r["tk"].lower() + "/"}"><strong>{r["tk"]}</strong></a><br><span class="sm">{esc(r["nome"][:32])}</span></td>'
                    f'<td><strong>{R["col"][1](r)}</strong></td><td>{R["extra"][1](r)}</td></tr>' for i, r in enumerate(top, 1))
    return f'<div class="tw"><table class="tb"><thead>{cab}</thead><tbody>{corpo}</tbody></table></div>'


AVISO_RANKING = ("Listas automáticas, ordenadas por um número calculado com dados públicos da B3 e da CVM. "
                 "<strong>Não são recomendação de investimento</strong>: um número baixo pode ter motivo (lucro caindo, dívida, mudança no negócio).")


def pg_rankings(B: Base, linhas, bdr=None):
    base, filtro = ("/bdrs/rankings/", "/bdrs/filtro/") if bdr else ("/rankings/", "/filtro/")
    cards = ""
    for R in RANKINGS:
        top, tot = top_ranking(linhas, R)
        desc, tab = R["desc"], tabela_ranking(R, top)
        if bdr:
            desc = desc.replace("Ações", "BDRs").replace("ações", "BDRs")
            tab = tab.replace('<th class="nm">Ação</th>', '<th class="nm">BDR</th>')
        cards += (f'<section class="cd"><h2><a href="{base}{R["slug"]}/">{R["titulo"]}</a></h2><p class="sm">{desc}</p>'
                  f'{tab}<p class="sm"><a href="{base}{R["slug"]}/">Como é calculado</a>'
                  + (f' · <a href="{filtro}#u=todas&liq={bdr["liq_filtro"] if bdr else 5}~&{R["filtro"]}">Ver mais no filtro</a>' if R["filtro"] else "") + '</p></section>')
    if bdr:
        corpo = (f'<p class="sm migalha"><a href="/bdrs/">BDRs</a> › Rankings</p><section class="cd hero"><div><p class="eyebrow">Rankings de BDRs</p><h1>Rankings de BDRs</h1>'
                 f'<p class="lede">As 6 primeiras de cada lista, atualizadas a cada pregão. Fechamento de {data_br(B.ult_pregao)}. '
                 f'Só BDRs com pelo menos {bdr["liq_txt"]} negociados por dia, uma por empresa. Múltiplos em dólar, com o balanço da SEC.</p>'
                 f'<p class="sm">{AVISO_RANKING.replace("da B3 e da CVM", "da B3, da SEC e do Banco Central")}</p></div></section>'
                 f'<div class="g2 anual">{cards}</div>')
        return pagina(B, base, "Rankings de BDRs: P/L e P/VP abaixo da história, ROE e fórmula de Graham",
                      "Rankings automáticos das BDRs negociadas na B3: P/L perto da mínima histórica, P/VP abaixo da mediana, maior ROE médio de 5 anos e fórmula de Graham.",
                      corpo, "/bdrs/")
    corpo = (f'<section class="cd hero"><div><p class="eyebrow">Rankings</p><h1>Rankings de ações da B3</h1>'
             f'<p class="lede">As 6 primeiras de cada lista, atualizadas a cada pregão. Fechamento de {data_br(B.ult_pregao)}. '
             f'Só ações com pelo menos R$ 5 milhões negociados por dia, uma por empresa; empresas em recuperação judicial ou extrajudicial ficam de fora.</p><p class="sm">{AVISO_RANKING}</p></div></section>'
             f'<div class="g2 anual">{cards}</div>')
    return pagina(B, "/rankings/", "Rankings de ações: P/L e P/VP abaixo da história, ROE e fórmula de Graham",
                  "Rankings automáticos de ações da B3: P/L perto da mínima histórica, P/VP abaixo da mediana, maior ROE médio de 5 anos e fórmula de Graham.",
                  corpo, "/rankings/")


def pg_ranking(B: Base, linhas, R, bdr=None):
    top, tot = top_ranking(linhas, R)
    if bdr:
        base = "/bdrs/rankings/"
        outros = " · ".join(f'<a href="{base}{x["slug"]}/">{x["curto"]}</a>' for x in RANKINGS if x is not R)
        tabela = tabela_ranking(R, top).replace('<th class="nm">Ação</th>', '<th class="nm">BDR</th>')
        metodo = R["metodo"].replace("lucro dos controladores", "lucro (SEC)").replace("ano civil", "ano civil, em dólar")
        corpo = (f'<p class="sm migalha"><a href="/bdrs/">BDRs</a> › <a href="{base}">Rankings</a> › {esc(R["curto"])}</p>'
                 f'<section class="cd hero"><div><p class="eyebrow">Ranking de BDRs</p><h1>{R["titulo"]}</h1><p class="lede">{R["desc"].replace("Ações", "BDRs").replace("ações", "BDRs")}</p>'
                 f'<p class="sm">Fechamento de {data_br(B.ult_pregao)}. {tot} BDRs com dados e liquidez de pelo menos {bdr["liq_txt"]} por dia; aqui estão as 6 primeiras.</p></div></section>'
                 f'<section class="cd">{tabela}'
                 + (f'<p><a class="btn on" href="/bdrs/filtro/#u=todas&liq={bdr["liq_filtro"]}~&{R["filtro"]}">Ver a lista completa no filtro</a></p>' if R["filtro"] else "") + '</section>'
                 f'<section class="cd"><h2>Como é calculado</h2><p>{metodo} Os múltiplos usam o preço da BDR convertido em dólar (× proporção ÷ PTAX) e o balanço da SEC; '
                 f'a fórmula de Graham é convertida para reais por BDR.</p><p class="sm">{AVISO_RANKING.replace("da B3 e da CVM", "da B3, da SEC e do Banco Central")}</p>'
                 f'<p class="sm">Outros rankings: {outros}</p></section>')
        return pagina(B, f"{base}{R['slug']}/", f"{R['titulo']}: ranking de BDRs",
                      R["desc"].replace("Ações", "BDRs").replace("ações", "BDRs") + f" Atualizado em {data_br(B.ult_pregao)}.", corpo, "/bdrs/")
    outros = " · ".join(f'<a href="/rankings/{x["slug"]}/">{x["curto"]}</a>' for x in RANKINGS if x is not R)
    corpo = (f'<p class="sm migalha"><a href="/rankings/">Rankings</a> › {esc(R["curto"])}</p>'
             f'<section class="cd hero"><div><p class="eyebrow">Ranking</p><h1>{R["titulo"]}</h1><p class="lede">{R["desc"]}</p>'
             f'<p class="sm">Fechamento de {data_br(B.ult_pregao)}. {tot} ações com dados e liquidez de pelo menos R$ 5 milhões por dia; aqui estão as 6 primeiras.</p></div></section>'
             f'<section class="cd">{tabela_ranking(R, top)}'
             + (f'<p><a class="btn on" href="/filtro/#u=todas&liq=5~&{R["filtro"]}">Ver a lista completa no filtro</a></p>' if R["filtro"] else "") + '</section>'
             f'<section class="cd"><h2>Como é calculado</h2><p>{R["metodo"]}</p><p class="sm">{AVISO_RANKING}</p>'
             f'<p class="sm">Outros rankings: {outros}</p></section>')
    return pagina(B, f"/rankings/{R['slug']}/", f"{R['titulo']}: ranking de ações da B3",
                  R["desc"] + f" Atualizado em {data_br(B.ult_pregao)}.", corpo, "/rankings/")


def pg_ibovespa(B: Base, acoes: list) -> str:
    """Composição do Ibovespa: todas as ações da carteira do dia, com peso, peso acumulado e pesos por setor."""
    if not B.ibov:
        return ""
    com_pagina = set(acoes)
    ordem = sorted(B.ibov.items(), key=lambda kv: -kv[1])
    data_cart = B.ibov_data
    if re.match(r"^\d{2}/\d{2}/\d{2}$", data_cart):
        data_cart = f"{data_cart[:6]}20{data_cart[6:]}"
    linhas, acum = "", 0.0
    por_setor, por_emp = {}, {}
    for i, (tk, peso) in enumerate(ordem, 1):
        acum += peso
        c = B.tk_emp.get(tk)
        e = B.emp.get(c) if c else None
        nome = e["nome"] if e else (B.ativos.get(tk) or {}).get("nome", "")   # sem cadastro na CVM: nome curto do pregão
        setor = (e.get("setor") if e else "") or "Outros"
        setor_curto = setor.split(" - ")[-1] if " - " in setor else setor
        por_setor[setor_curto] = por_setor.get(setor_curto, 0) + peso
        if c:
            por_emp[c] = por_emp.get(c, 0) + peso
        s = B.serie(tk)
        dia = (s[-1][4] / s[-2][4] - 1) * 100 if len(s) >= 2 and s[-2][4] else None
        lk = f'<a href="/acoes/{tk.lower()}/"><strong>{tk}</strong></a>' if tk in com_pagina else f"<strong>{tk}</strong>"
        linhas += (f'<tr><td>{i}</td><td class="nm">{lk}<br><span class="sm">{esc(nome[:34])}</span></td><td><strong>{pct(peso, 2)}</strong></td>'
                   f'<td>{pct(acum, 1)}</td><td>{brl(s[-1][4]) if s else "–"}</td>'
                   f'<td class="{"up" if (dia or 0) > 0 else "dn" if (dia or 0) < 0 else ""}">{pct(dia, 1, True) if dia is not None else "–"}</td></tr>')
    setores = sorted(por_setor.items(), key=lambda kv: -kv[1])
    tab_set = "".join(f'<tr><td class="nm">{esc(st)}</td><td><strong>{pct(p, 1)}</strong></td>'
                      f'<td><div class="barra-h"><span style="width:{min(p / setores[0][1] * 100, 100):.0f}%"></span></div></td></tr>' for st, p in setores)
    top5 = sum(p for _, p in ordem[:5])
    top10 = sum(p for _, p in ordem[:10])
    maior_emp = max(por_emp.items(), key=lambda kv: kv[1]) if por_emp else None
    n_emp = len(por_emp)
    corpo = (f'<section class="cd hero"><div><p class="eyebrow">Ibovespa</p><h1>Composição do Ibovespa hoje: ações e pesos</h1>'
             f'<p class="lede">As {len(ordem)} ações da carteira do Ibovespa e quanto cada uma pesa no índice, pela carteira divulgada pela B3 em {data_cart}. '
             f'Atualizado todo dia.</p>'
             f'<div class="chips"><span class="chip">{len(ordem)} ações de {n_emp} empresas</span><span class="chip">5 maiores: {pct(top5, 1)}</span>'
             f'<span class="chip">10 maiores: {pct(top10, 1)}</span></div></div></section>'
             f'<section class="cd"><h2>Todas as ações do Ibovespa, por peso</h2>'
             f'<p class="sm">Peso = participação na carteira teórica do índice. "Acumulado" soma os pesos de cima até a linha. '
             f'Toque no código para ver a página da ação com indicadores, dividendos e balanços.</p>'
             f'<div class="tw"><table class="tb"><thead><tr><th>#</th><th class="nm">Ação</th><th>Peso</th><th>Acumulado</th><th>Preço</th><th>Dia</th></tr></thead>'
             f'<tbody>{linhas}</tbody></table></div></section>'
             f'<section class="cd"><h2>Peso de cada setor no Ibovespa</h2><p class="sm">Soma dos pesos das ações de cada setor, pela classificação da CVM.</p>'
             f'<div class="tw"><table class="tb"><thead><tr><th class="nm">Setor</th><th>Peso</th><th></th></tr></thead><tbody>{tab_set}</tbody></table></div></section>'
             f'<section class="cd texto"><h2>O que é o Ibovespa</h2>'
             f'<p>O Ibovespa é o principal índice da bolsa brasileira, a B3. Ele funciona como uma carteira teórica de ações: mostra, em pontos, '
             f'quanto valeria hoje um investimento nas ações mais negociadas do país, nas proporções definidas pela própria B3. Quando se diz que '
             f'"a bolsa subiu", quase sempre se fala do Ibovespa.</p>'
             f'<h2>Como a carteira é montada</h2>'
             f'<p>A B3 revisa a carteira a cada quatro meses, com vigência a partir de janeiro, maio e setembro. Entram as ações mais negociadas, que juntas '
             f'respondem pela maior parte do volume da bolsa e que foram negociadas na grande maioria dos pregões do período; ações de preço muito baixo ficam de fora. '
             f'O peso de cada ação acompanha o valor de mercado das ações em circulação (o chamado free float), com limites para que uma única empresa '
             f'não domine o índice. Entre uma revisão e outra, o peso muda todo dia junto com o preço: se uma ação sobe mais que as outras, passa a pesar mais.</p>'
             f'<h2>Como ler esta página</h2>'
             f'<p>Hoje as 5 maiores posições somam {pct(top5, 1)} do índice e as 10 maiores, {pct(top10, 1)}. '
             + (f'A empresa com maior peso é a {esc(B.emp[maior_emp[0]]["nome"].title())}, com {pct(maior_emp[1], 1)} somando todas as suas ações. ' if maior_emp else "")
             + f'Isso quer dizer que o Ibovespa depende muito de poucas empresas e de poucos setores, como bancos, petróleo e mineração: '
             f'um dia ruim para elas costuma derrubar o índice mesmo com a maioria das outras ações subindo.</p>'
             f'<p>Quem compra um fundo de índice (ETF) atrelado ao Ibovespa, como o BOVA11, tem na prática uma carteira com esses mesmos pesos. '
             f'Para comparar as empresas do índice por P/L, P/VP, dividendos e outros indicadores, use o <a href="/filtro/#u=ibov">filtro de ações</a> '
             f'ou veja os <a href="/rankings/">rankings</a>.</p>'
             f'<p class="sm">Fonte: carteira do dia do Ibovespa divulgada pela B3. <strong>Sem recomendação de investimento.</strong></p></section>')
    return pagina(B, "/ibovespa/", "Composição do Ibovespa hoje: todas as ações e seus pesos",
                  f"Lista completa das {len(ordem)} ações do Ibovespa e o peso de cada uma no índice, atualizada todo dia pela carteira da B3. Peso por setor e concentração.",
                  corpo, "/")


def pendentes_todas(B: Base, acoes: list) -> list:
    """(data, ticker, anúncio) de todas as empresas com página: provento publicado na CVM e ainda fora da B3."""
    primeiro = {}
    for tk in sorted(acoes, key=lambda t: -sum(l[5] for l in B.serie(t)[-21:])):   # o ticker mais negociado representa a empresa
        primeiro.setdefault(B.tk_emp.get(tk), tk)
    out = []
    for cnpj, tk in primeiro.items():
        if cnpj:
            out += [(x["data"], tk, x) for x in B.anuncios_pendentes(cnpj)]
    return sorted(out, key=lambda t: (t[0], t[1]), reverse=True)


def pg_proventos(B: Base, acoes: list) -> str:
    # hoje no horário de Brasília: data-com ou pagamento de ontem já não é "próximo", mesmo antes do pregão de hoje fechar
    hoje = max(B.ult_pregao, (dt.datetime.utcnow() - dt.timedelta(hours=3)).date().isoformat())
    prox, rec, pags = [], [], []
    for tk in acoes:
        for x in B.proventos(tk):
            if x["com"] >= hoje:
                prox.append((x["com"], tk, x))
            elif x["com"] >= (dt.date.fromisoformat(hoje) - dt.timedelta(days=30)).isoformat():
                rec.append((x["com"], tk, x))
            if x["com"] < hoje and x.get("pag") and x["pag"] >= hoje:   # data-com já passou, pagamento ainda vem: quem tinha a ação recebe
                pags.append((x["pag"], tk, x))
    linha_p = lambda d, tk, x: (f'<tr><td><a href="/acoes/{tk.lower()}/">{tk}</a></td><td>{esc(tipo_prov(x["tipo"]))}</td><td>{data_br(x["pag"])}</td>'
                                f'<td>{data_br(x["com"])}</td><td>{nf(x["valor"], 4)}</td></tr>')
    cab_p = "<thead><tr><th>Ação</th><th>Tipo</th><th>Pagamento</th><th>Data-com</th><th>R$/ação</th></tr></thead>"
    linha = lambda c, tk, x: (f'<tr><td><a href="/acoes/{tk.lower()}/">{tk}</a></td><td>{esc(tipo_prov(x["tipo"]))}</td><td>{data_br(x["com"])}</td>'
                              f'<td>{data_br(x["pag"]) or "a definir"}</td><td>{nf(x["valor"], 4)}</td></tr>')
    cab = "<thead><tr><th>Ação</th><th>Tipo</th><th>Data-com</th><th>Pagamento</th><th>R$/ação</th></tr></thead>"
    pend = pendentes_todas(B, acoes)
    anunc = ""
    if pend:
        li = "".join(f'<tr><td><a href="/acoes/{tk.lower()}/">{tk}</a></td><td>{data_br(d)}</td><td class="nm"><a href="{esc(x["link"])}" rel="nofollow noopener">{esc(x["titulo"])}</a></td></tr>'
                     for d, tk, x in pend)
        anunc = (f'<section class="cd" id="anunciados"><h2>Anunciados, aguardando registro na B3</h2><p class="sm">Avisos de dividendos e JCP que as empresas já publicaram na CVM e que a B3 '
                 f'ainda não registrou. Valor, data-com e pagamento aparecem nas tabelas acima quando a B3 registrar, em geral em poucos dias úteis. Abra o documento para ver os detalhes.</p>'
                 f'<div class="tw"><table class="tb"><thead><tr><th>Ação</th><th>Publicado</th><th class="nm">Documento</th></tr></thead><tbody>{li}</tbody></table></div></section>')
    corpo = (f'<section class="cd hero"><div><p class="eyebrow">Proventos</p><h1>Agenda de dividendos e JCP</h1><p class="lede">Datas-com à frente, pagamentos marcados e proventos anunciados nos últimos 30 dias, de todas as ações da B3. '
             f'Para receber, é preciso ter a ação no fim do pregão da data-com; o dinheiro cai na data de pagamento. Fonte: B3.</p></div></section>'
             + (f'<section class="cd"><h2>Próximas datas-com</h2><p class="sm">Quem comprar até a data-com (inclusive) recebe o provento.</p><div class="tw"><table class="tb">{cab}<tbody>{"".join(linha(*p) for p in sorted(prox, key=lambda p: (p[0], p[1])))}</tbody></table></div></section>' if prox else
                '<section class="cd"><h2>Próximas datas-com</h2><p class="sm">Nenhuma data-com à frente na base da B3 hoje. As empresas costumam anunciar o provento poucos dias antes da data-com; a agenda é atualizada ao longo do dia.</p></section>')
             + (f'<section class="cd"><h2>Próximos pagamentos</h2><p class="sm">Proventos com a data-com já passada e o pagamento marcado: recebe quem tinha a ação na data-com.</p><div class="tw"><table class="tb">{cab_p}<tbody>{"".join(linha_p(*p) for p in sorted(pags, key=lambda p: (p[0], p[1])))}</tbody></table></div></section>' if pags else "")
             + anunc
             + (f'<section class="cd"><h2>Últimos 30 dias</h2><div class="tw"><table class="tb">{cab}<tbody>{"".join(linha(*p) for p in sorted(rec, key=lambda p: (p[0], p[1]), reverse=True))}</tbody></table></div></section>' if rec else "")
             )
    return pagina(B, "/proventos/", "Agenda de dividendos e JCP: datas-com e pagamentos das ações", "Agenda de dividendos e JCP das ações da B3: próximas datas-com, pagamentos marcados e proventos anunciados nos últimos 30 dias, atualizada todo dia.", corpo, "/proventos/")


# Quem já citou o portal como fonte: (veículo, título da matéria, data AAAA-MM-DD, link). A mais recente primeiro.
CITACOES = [
    ("Mais ES", "Bolsa perde cerca de 3% na semana, inflação supera teto da meta e juros elevados desafiam a economia", "2026-12-11",
     "https://maises.com.br/noticia/52131/bolsa-perde-cerca-de-3-na-semana-inflacao-supera-teto-da-meta-e-juros-elevados-desafiam-a-economia.html"),
]


def citado_por() -> str:
    if not CITACOES:
        return ""
    itens = "".join(f'<li><strong>{esc(v)}</strong>: <a href="{esc(u)}" rel="noopener">{esc(t)}</a> ({data_br(d)})</li>'
                    for v, t, d, u in sorted(CITACOES, key=lambda c: c[2], reverse=True))
    return (f'<section class="cd"><h2>Citado por</h2><p class="sm">Veículos e sites que usaram dados do Investimento em Números como fonte.</p>'
            f'<ul class="lista">{itens}</ul><p class="sm">Usou nossos dados? Escreva para oleoemnumeros@gmail.com que a gente coloca aqui.</p></section>')


def pg_sobre(B: Base) -> str:
    corpo = ('<section class="cd hero"><div><p class="eyebrow">Sobre</p><h1>Como o site funciona</h1></div></section><section class="cd"><ul class="lista">'
             '<li><strong>Cotações:</strong> arquivo oficial de cotações da B3 (COTAHIST), atualizado a cada pregão. O gráfico é ajustado por desdobramentos e grupamentos.</li>'
             '<li><strong>Balanços:</strong> ITR e DFP da CVM (dados abertos), consolidado quando existe. Trimestres calculados pela diferença dos valores acumulados no ano.</li>'
             '<li><strong>Indicadores:</strong> preço do último pregão com o lucro dos últimos 12 meses e o patrimônio do último balanço. EBITDA = lucro operacional (antes do resultado financeiro) + depreciação e amortização do fluxo de caixa. Dívida líquida = empréstimos e financiamentos − caixa e aplicações. Pode diferir do número divulgado pela empresa.</li>'
             '<li><strong>Histórico de P/L e P/VP:</strong> usa, em cada data, só os balanços conhecidos até ela (fim do trimestre + 45 dias).</li>'
             '<li><strong>Proventos:</strong> B3 (página de cada empresa listada), verificados de hora em hora nos dias úteis, das 8h às 23h. O dividend yield (DY) soma dividendos e JCP com data-com nos últimos 12 meses e não inclui restituição de capital.</li>'
             '<li><strong>Fatos relevantes e comunicados:</strong> documentos entregues à CVM (IPE). Os novos vêm da consulta pública do RAD da CVM, verificada de hora em hora nos dias úteis, das 8h às 23h; o histórico vem da base aberta da CVM, atualizada semanalmente.</li>'
             '<li><strong>Dados operacionais:</strong> séries mensais dos sites irmãos: produção operada da ANP (Óleo em Números), passageiros e ocupação da ANAC (Voo em Números) e exportação brasileira por produto da Secex (Comex em Números). A exportação é do país inteiro, não da empresa.</li>'
             '<li><strong>Acionistas:</strong> Formulário de Referência (CVM), posição acionária. Pessoas físicas não ganham página própria.</li>'
             '<li><strong>BDRs:</strong> cotação e proventos da B3, em reais por BDR; balanços que a empresa entrega à SEC (10-Q e 10-K), em dólares; dólar PTAX de venda do Banco Central. '
             'A proporção (quantas BDRs equivalem a 1 ação lá fora) é a quantidade de BDRs emitidas informada pela B3 dividida pelas ações em circulação informadas à SEC, arredondada. '
             'P/L, P/VP e EV/EBITDA são calculados em dólar: preço da BDR × proporção ÷ PTAX do dia, vezes as ações em circulação. Empresas que publicam em outra moeda ficam só com cotação e dividendos.</li>'
             '<li><strong>FIIs:</strong> cotação e rendimentos da B3; patrimônio, cotas, cotistas, composição do ativo e taxa de administração do informe mensal à CVM; '
             'imóveis, vacância, inquilinos e resultado do informe trimestral; documentos e histórico de rendimentos do Fundos.NET (avisos estruturados de "Rendimentos e Amortizações" que cada fundo entrega). '
             'O mapa mostra a cidade de cada imóvel, tirada do endereço informado, com o ponto no centro da cidade (coordenadas do IBGE). Tipo do fundo (tijolo, papel, fundo de fundos, híbrido) pela composição do ativo.</li>'
             '<li><strong>Debêntures:</strong> taxa indicativa, PU, duration e NTN-B de referência do arquivo diário de Mercado Secundário de Debêntures da ANBIMA '
             '(guardamos um por dia, desde dezembro de 2026); características, negócios do mercado secundário e agenda de eventos do SND (debentures.com.br); '
             'público-alvo e agência de rating das ofertas da Resolução CVM 160. Isenção de IR = debênture incentivada (Lei 12.431) no cadastro do SND.</li>'
             '<li>Não fazemos recomendação de investimento. Os dados são públicos e organizados automaticamente; confira sempre a fonte antes de decidir.</li></ul></section>') + citado_por()
    return pagina(B, "/sobre/", "Como o site funciona", "Fontes e métodos do Investimento em Números.", corpo, "/sobre/")


# ---------------------------------------------------------------- saída
def redirecionamento(destino: str, oque: str) -> str:
    """Página que só leva para o novo endereço (fora do Google, com canonical para o destino)."""
    url = BASE + destino
    return ('<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><title>Endereço mudou · Investimento em Números</title>'
            f'<meta name="robots" content="noindex"><link rel="canonical" href="{url}"><meta http-equiv="refresh" content="0; url={destino}"></head>'
            f'<body><p>Este endereço mudou. Veja <a href="{destino}">{oque}</a>.</p></body></html>')


def escrever(saida: Path, caminho: str, conteudo: str):
    destino = saida / caminho.lstrip("/")
    if caminho.endswith("/"):
        destino = destino / "index.html"
    destino.parent.mkdir(parents=True, exist_ok=True)
    if PREFIXO and destino.suffix == ".html":
        conteudo = re.sub(r'(href|src|data-indice)="/(?!/)', lambda m: f'{m.group(1)}="{PREFIXO}/', conteudo)
    if PREFIXO and destino.name == "busca.json":
        conteudo = conteudo.replace('"/acoes/', f'"{PREFIXO}/acoes/').replace('"/acionistas/', f'"{PREFIXO}/acionistas/').replace('"/bdrs/', f'"{PREFIXO}/bdrs/').replace('"/fiis/', f'"{PREFIXO}/fiis/').replace('"/fiagros/', f'"{PREFIXO}/fiagros/').replace('"/fi-infra/', f'"{PREFIXO}/fi-infra/').replace('"/etfs/', f'"{PREFIXO}/etfs/').replace('"/tesouro/', f'"{PREFIXO}/tesouro/').replace('"/debentures/', f'"{PREFIXO}/debentures/').replace('"/opcoes/', f'"{PREFIXO}/opcoes/')
    destino.write_text(conteudo, encoding="utf-8")


def gerar(saida: Path) -> int:
    B = Base()
    if saida.exists():
        shutil.rmtree(saida)
    saida.mkdir(parents=True)
    for f in (RAIZ / "site").iterdir():
        shutil.copy(f, saida / f.name)
    lim = (dt.date.fromisoformat(B.ult_pregao) - dt.timedelta(days=30)).isoformat()
    acoes = sorted(tk for tk in B.tk_emp if not B.tk_emp[tk].startswith("BDR:") and B.serie(tk) and B.serie(tk)[-1][0] >= lim)
    grupos = monta_acionistas(B)
    paginas = ["/", "/acionistas/", "/proventos/", "/sobre/"]
    escrever(saida, "/acoes/", pg_todas(B, acoes))
    paginas.append("/acoes/")
    dc = dados_calc(B, acoes)
    if dc:
        escrever(saida, "/calculadoras/", pg_calculadoras(B, dc))
        escrever(saida, "/dados/calc.json", json.dumps(dc, separators=(",", ":")))
        paginas.append("/calculadoras/")
    escrever(saida, "/filtro/", pg_filtro(B, acoes))
    escrever(saida, "/dados/filtro.json", dados_filtro(B, acoes))
    paginas.append("/filtro/")
    pib = pg_ibovespa(B, acoes)
    if pib:
        escrever(saida, "/ibovespa/", pib)
        paginas.append("/ibovespa/")
    lr = dados_rankings(B, acoes)
    escrever(saida, "/rankings/", pg_rankings(B, lr))
    paginas.append("/rankings/")
    for R in RANKINGS:
        escrever(saida, f"/rankings/{R['slug']}/", pg_ranking(B, lr, R))
        paginas.append(f"/rankings/{R['slug']}/")
    escrever(saida, "/acionistas/", pg_acionistas(B, grupos))
    escrever(saida, "/proventos/", pg_proventos(B, acoes))
    escrever(saida, "/sobre/", pg_sobre(B))
    for tk in acoes:
        escrever(saida, f"/acoes/{tk.lower()}/", pg_acao(B, tk))
        paginas.append(f"/acoes/{tk.lower()}/")
    for g in grupos.values():
        escrever(saida, f"/acionistas/{g['slug']}/", pg_acionista(B, g))
        paginas.append(f"/acionistas/{g['slug']}/")
    for de, para in REDIR_ACIONISTAS.items():
        escrever(saida, f"/acionistas/{de}/", redirecionamento(f"/acionistas/{para}/", "a página do acionista"))
    from gerar_bdr import gerar_bdrs
    bdrs = gerar_bdrs(B, saida, paginas, escrever)
    from gerar_fii import gerar_fiis, url_tk as gf_url
    fiis = gerar_fiis(B, saida, paginas, escrever)
    from gerar_carteira import gerar_carteira
    from gerar_etf import gerar_etfs
    etfs = gerar_etfs(B, saida, paginas, escrever)
    import gerar_tesouro as gt
    tds = gt.gerar_tesouro(B, saida, paginas, escrever)
    import gerar_debentures as gd
    debs = gd.gerar_debentures(B, saida, paginas, escrever)
    import gerar_opcoes
    opcs = gerar_opcoes.gerar_opcoes(B, saida, paginas, escrever)
    import gerar_aprenda
    gerar_aprenda.gerar_aprenda(B, saida, paginas, escrever, acoes, bdrs, fiis, etfs)
    gerar_carteira(B, saida, paginas, escrever, acoes, bdrs, fiis, etfs)
    escrever(saida, "/", pg_inicio(B, acoes, bdrs, fiis, etfs, tds))   # a home por último: mostra todos os mercados
    # /dolar/: o câmbio fica no Economia em Números; este endereço só leva para lá
    escrever(saida, "/dolar/", '<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><title>Dólar hoje · Economia em Números</title>'
             '<meta name="robots" content="noindex"><link rel="canonical" href="https://economiaemnumeros.com.br/cambio/">'
             '<meta http-equiv="refresh" content="0; url=https://economiaemnumeros.com.br/cambio/"></head><body>'
             '<p>A cotação do dólar e do câmbio fica no <a href="https://economiaemnumeros.com.br/cambio/">Economia em Números</a>.</p></body></html>')
    busca = [[tk, B.emp[B.tk_emp[tk]]["nome"], f"/acoes/{tk.lower()}/"] for tk in acoes] + [[tk, B.emp[B.tk_emp[tk]]["nome"], f"/bdrs/{tk.lower()}/"] for tk in bdrs] + [[tk, B.fii[B.fii_tk[tk]]["nome"], gf_url(B, tk)] for tk in fiis] + [[tk, "ETF " + B.etf[tk]["nome"], f"/etfs/{tk.lower()}/"] for tk in etfs] + [[gt.nome_tit(t), "Tesouro Direto", gt.url(t)] for t in tds] + [[c, "Debênture " + gd.resumo(B, c)["emp"], gd.url(c)] for c in debs] + [[u + " opções", "Grade de opções de " + u, gerar_opcoes.url(u)] for u in opcs] + [[g["nome"], "acionista", f"/acionistas/{g['slug']}/"] for g in grupos.values()]
    escrever(saida, "/busca.json", json.dumps(busca, ensure_ascii=False, separators=(",", ":")))
    hoje = dt.date.today().isoformat()
    escrever(saida, "/sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
             + "".join(f"<url><loc>{BASE}{p}</loc><lastmod>{hoje}</lastmod></url>" for p in paginas if not fora_do_google(p)) + "</urlset>")
    escrever(saida, "/robots.txt", f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n")
    if not PREFIXO:
        escrever(saida, "/CNAME", BASE.split("//")[1] + "\n")
        # Google AdSense: autoriza a conta de anúncios (a conta ainda não foi submetida ao AdSense)
        escrever(saida, "/ads.txt", "google.com, pub-6821901461220676, DIRECT, f08c47fec0942fa0\n")
    escrever(saida, "/.nojekyll", "")
    print(f"{len(paginas)} páginas geradas em {saida} (último pregão {B.ult_pregao}, {len(acoes)} ações, {len(bdrs)} BDRs, {len(fiis)} fundos, {len(etfs)} ETFs, {len(grupos)} acionistas)")
    # alerta: provento anunciado na CVM há mais de 5 dias e ainda fora da B3 (a B3 travou ou o filtro errou)
    pend = pendentes_todas(B, acoes)
    velhos = [(d, tk, x) for d, tk, x in pend if d <= (dt.date.fromisoformat(B.ult_pregao) - dt.timedelta(days=5)).isoformat()]
    print(f"proventos anunciados na CVM e ainda fora da B3: {len(pend)} ({len(velhos)} há mais de 5 dias)")
    for d, tk, x in velhos[:20]:
        print(f"::warning::{tk}: aviso de provento de {data_br(d)} ainda não está na B3 ({x['titulo'][:80]})")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--saida", default=str(RAIZ / "docs"))
    raise SystemExit(gerar(Path(ap.parse_args().saida)))
