"""Contas de opções usadas pelo robô e pelo gerador: dias úteis da B3, Black-Scholes, volatilidade implícita e gregas.

Convenções da B3 (Manual de Apreçamento de Opções): prazo em dias úteis / 252 e juro contínuo r = ln(1 + taxa ao ano).
Sem dividendos no modelo: a B3 ajusta o preço de exercício das opções de ações pelos proventos em dinheiro.
"""
from __future__ import annotations

import datetime as dt
import math
from functools import lru_cache


def _pascoa(ano: int) -> dt.date:
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    mes = (h + l_ - 7 * m + 114) // 31
    dia = ((h + l_ - 7 * m + 114) % 31) + 1
    return dt.date(ano, mes, dia)


@lru_cache(maxsize=None)
def feriados(ano: int) -> frozenset:
    """Dias sem pregão na B3: feriados nacionais, Carnaval, Sexta-feira Santa, Corpus Christi, 24 e 31 de dezembro."""
    p = _pascoa(ano)
    fixos = [(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (12, 24), (12, 25), (12, 31)]
    if ano >= 2024:
        fixos.append((11, 20))   # Consciência Negra, feriado nacional desde 2024
    out = {dt.date(ano, m, d) for m, d in fixos}
    out |= {p - dt.timedelta(days=48), p - dt.timedelta(days=47), p - dt.timedelta(days=2), p + dt.timedelta(days=60)}
    return frozenset(out)


def pregao(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in feriados(d.year)


@lru_cache(maxsize=200000)
def dias_uteis(d0: dt.date, d1: dt.date) -> int:
    """Pregões depois de d0 até d1, inclusive (0 se d1 <= d0)."""
    if d1 <= d0:
        return 0
    n, d = 0, d0
    while d < d1:
        d += dt.timedelta(days=1)
        if pregao(d):
            n += 1
    return n


def _N(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _n(x: float) -> float:
    return math.exp(-x * x / 2) / math.sqrt(2 * math.pi)


def bs(tipo: str, S: float, K: float, T: float, r: float, sig: float) -> float:
    """Preço Black-Scholes. tipo 'C' (compra) ou 'P' (venda); T em anos (DU/252); r contínuo; sig ao ano."""
    if T <= 0 or sig <= 0:
        return max(0.0, S - K) if tipo == "C" else max(0.0, K - S)
    st = sig * math.sqrt(T)
    d1 = (math.log(S / K) + (r + sig * sig / 2) * T) / st
    d2 = d1 - st
    if tipo == "C":
        return S * _N(d1) - K * math.exp(-r * T) * _N(d2)
    return K * math.exp(-r * T) * _N(-d2) - S * _N(-d1)


def vol_implicita(tipo: str, preco: float, S: float, K: float, T: float, r: float) -> float | None:
    """Volatilidade implícita (fração ao ano) por bisseção; None se o preço está fora do que o modelo admite."""
    if not preco or preco <= 0 or T <= 0 or S <= 0 or K <= 0:
        return None
    lo, hi = 0.005, 5.0
    if preco < bs(tipo, S, K, T, r, lo) - 1e-6 or preco > bs(tipo, S, K, T, r, hi):
        return None
    for _ in range(80):
        mid = (lo + hi) / 2
        if bs(tipo, S, K, T, r, mid) > preco:
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-5:
            break
    v = (lo + hi) / 2
    return v if 0.01 < v < 4.9 else None


def gregas(tipo: str, S: float, K: float, T: float, r: float, sig: float) -> dict:
    """Delta, gama, theta (R$ por dia útil), vega (R$ por 1 ponto de volatilidade)."""
    if T <= 0 or not sig:
        return {}
    st = sig * math.sqrt(T)
    d1 = (math.log(S / K) + (r + sig * sig / 2) * T) / st
    d2 = d1 - st
    gama = _n(d1) / (S * st)
    vega = S * _n(d1) * math.sqrt(T) / 100
    if tipo == "C":
        delta = _N(d1)
        theta = (-S * _n(d1) * sig / (2 * math.sqrt(T)) - r * K * math.exp(-r * T) * _N(d2)) / 252
    else:
        delta = _N(d1) - 1
        theta = (-S * _n(d1) * sig / (2 * math.sqrt(T)) + r * K * math.exp(-r * T) * _N(-d2)) / 252
    return {"delta": delta, "gama": gama, "theta": theta, "vega": vega}


def r_continuo(taxa_aa_pct: float) -> float:
    return math.log(1 + (taxa_aa_pct or 0) / 100)


def preco_ref(ult, bid, ask, neg) -> float | None:
    """Preço para a conta: meio entre a melhor oferta de compra e de venda do fechamento, se as duas existem e não estão
    muito abertas; senão o último negócio."""
    if bid and ask and ask >= bid and (ask - bid) <= max(0.05, 0.25 * ask):
        return (bid + ask) / 2
    return ult or None


def terceira_sexta(ano: int, mes: int) -> dt.date:
    d = dt.date(ano, mes, 15)
    while d.weekday() != 4:
        d += dt.timedelta(days=1)
    while not pregao(d):
        d -= dt.timedelta(days=1)
    return d
