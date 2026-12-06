// Simulador de estratégias com opções (/opcoes/simulador/). Dados: /dados/opcoes/<ativo>.json, gerados todo dia com as séries do fechamento.
// Resultado no vencimento (linha cheia) e valor hoje pelo modelo de Black-Scholes com a VI de cada série (tracejada).
(function () {
  var box = document.getElementById('sim'); if (!box) return;
  var ATIVOS = JSON.parse(box.getAttribute('data-ativos') || '[]'), BASE = box.getAttribute('data-dados') || '/dados/opcoes/';
  function $(id) { return document.getElementById(id); }
  var selU = $('so-und'), selV = $('so-venc'), selE = $('so-est'), elP = $('so-pernas'), elR = $('so-res'), elG = $('so-graf'), elI = $('so-info'), elD = $('so-dica');
  var D = null, pernas = [], cache = {};

  function f2(v, c) { c = c == null ? 2 : c; return Number(v).toLocaleString('pt-BR', { minimumFractionDigits: c, maximumFractionDigits: c }); }
  function R(v) { return (v < -0.004 ? '−' : '') + 'R$ ' + f2(Math.abs(v)); }
  function data(d) { return d.slice(8, 10) + '/' + d.slice(5, 7) + '/' + d.slice(0, 4); }
  function erf(x) { var s = x < 0 ? -1 : 1; x = Math.abs(x); var t = 1 / (1 + 0.3275911 * x);
    return s * (1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x)); }
  function N(x) { return 0.5 * (1 + erf(x / Math.SQRT2)); }
  function bs(t, S, K, T, r, v) {
    if (T <= 0 || !v) return t === 'C' ? Math.max(0, S - K) : Math.max(0, K - S);
    var st = v * Math.sqrt(T), d1 = (Math.log(S / K) + (r + v * v / 2) * T) / st, d2 = d1 - st;
    return t === 'C' ? S * N(d1) - K * Math.exp(-r * T) * N(d2) : K * Math.exp(-r * T) * N(-d2) - S * N(-d1);
  }
  function dlt(t, S, K, T, r, v) {
    if (T <= 0 || !v) return t === 'C' ? (S > K ? 1 : 0) : (S < K ? -1 : 0);
    var d1 = (Math.log(S / K) + (r + v * v / 2) * T) / (v * Math.sqrt(T)); return t === 'C' ? N(d1) : N(d1) - 1;
  }
  function num(t) { t = String(t || '').trim(); if (t.indexOf(',') >= 0) t = t.replace(/\./g, '').replace(',', '.'); var v = parseFloat(t); return isNaN(v) ? null : v; }

  // séries: [cod, tipo, strike, venc, preço, compra, venda, vi, negócios, hoje]
  function series(v, t) { return D.s.filter(function (s) { return s[3] === v && s[1] === t; }).sort(function (a, b) { return a[2] - b[2]; }); }
  function porCod(c) { for (var i = 0; i < D.s.length; i++) if (D.s[i][0] === c) return D.s[i]; return null; }
  function perto(t, alvo) {
    var xs = series(selV.value, t), boas = xs.filter(function (s) { return s[9] && s[8] > 0; });
    if (boas.length) xs = boas; if (!xs.length) return null;
    return xs.reduce(function (m, s) { return Math.abs(s[2] - alvo) < Math.abs(m[2] - alvo) ? s : m; });
  }
  // prêmio: na compra, a oferta de venda; na venda, a oferta de compra; ofertas muito longe do preço de referência são ignoradas
  function preco(s, lado) {
    if (!s) return 0; var ref = s[4] || 0;
    if (lado > 0) return s[6] > 0 && (!ref || s[6] <= Math.max(ref * 1.25, ref + 0.05)) ? s[6] : ref;
    return s[5] > 0 && (!ref || s[5] >= Math.min(ref * 0.75, ref - 0.05)) ? s[5] : ref;
  }
  function perna(lado, tipo, s, q) { return { lado: lado, tipo: tipo, cod: s ? s[0] : '', q: q || 100, pr: tipo === 'A' ? D.S : preco(s, lado) }; }

  function modelo(e) {
    var S = D.S, P = [];
    var A = function (q) { P.push({ lado: 1, tipo: 'A', cod: '', q: q || 100, pr: S }); };
    var C = function (l, a, q) { var s = perto('C', S * a); if (s) P.push(perna(l, 'C', s, q)); };
    var Pt = function (l, a, q) { var s = perto('P', S * a); if (s) P.push(perna(l, 'P', s, q)); };
    if (e === 'compra_call') C(1, 1); else if (e === 'compra_put') Pt(1, 1);
    else if (e === 'venda_coberta') { A(); C(-1, 1.05); } else if (e === 'put_protetora') { A(); Pt(1, 0.95); }
    else if (e === 'venda_put') Pt(-1, 0.97); else if (e === 'trava_alta') { C(1, 1); C(-1, 1.05); }
    else if (e === 'trava_baixa') { Pt(1, 1); Pt(-1, 0.95); } else if (e === 'straddle') { C(1, 1); Pt(1, 1); }
    else if (e === 'strangle') { C(1, 1.05); Pt(1, 0.95); } else if (e === 'borboleta') { C(1, 0.96); C(-1, 1, 200); C(1, 1.04); }
    else if (e === 'collar') { A(); Pt(1, 0.95); C(-1, 1.05); }
    pernas = P; desenhaPernas(); calcula();
  }

  function desenhaPernas() {
    elP.innerHTML = pernas.map(function (p, i) {
      var ops = p.tipo === 'A' ? '' : series(selV.value, p.tipo).map(function (s) {
        return '<option value="' + s[0] + '"' + (s[0] === p.cod ? ' selected' : '') + '>' + s[0] + ' · strike ' + f2(s[2]) + ' · R$ ' + f2(s[4]) + (s[9] ? '' : ' (antigo)') + '</option>';
      }).join('');
      return '<div class="so-perna" data-i="' + i + '">' +
        '<label>Operação<select data-k="lado"><option value="1"' + (p.lado > 0 ? ' selected' : '') + '>Compra</option><option value="-1"' + (p.lado < 0 ? ' selected' : '') + '>Venda</option></select></label>' +
        '<label>Tipo<select data-k="tipo"><option value="C"' + (p.tipo === 'C' ? ' selected' : '') + '>Call</option><option value="P"' + (p.tipo === 'P' ? ' selected' : '') + '>Put</option><option value="A"' + (p.tipo === 'A' ? ' selected' : '') + '>Ação</option></select></label>' +
        (p.tipo === 'A' ? '' : '<label class="so-serie">Série<select data-k="cod">' + ops + '</select></label>') +
        '<label>Quantidade<input data-k="q" inputmode="numeric" value="' + p.q + '"></label>' +
        '<label>' + (p.tipo === 'A' ? 'Preço da ação' : 'Prêmio') + '<input data-k="pr" inputmode="decimal" value="' + f2(p.pr) + '"></label>' +
        '<button type="button" class="so-tira" aria-label="Tirar esta perna">✕</button></div>';
    }).join('') || '<p class="sm">Nenhuma perna. Use "Adicionar perna" ou escolha uma estratégia.</p>';
  }

  function muda(ev) {
    var el = ev.target, cx = el.closest && el.closest('.so-perna'); if (!cx) return;
    var p = pernas[+cx.getAttribute('data-i')], k = el.getAttribute('data-k');
    if (k === 'lado') { p.lado = +el.value; if (p.tipo !== 'A') p.pr = preco(porCod(p.cod), p.lado); desenhaPernas(); }
    else if (k === 'tipo') { p.tipo = el.value; if (p.tipo === 'A') { p.cod = ''; p.pr = D.S; } else { var s = perto(p.tipo, D.S); p.cod = s ? s[0] : ''; p.pr = preco(s, p.lado); } desenhaPernas(); }
    else if (k === 'cod') { p.cod = el.value; p.pr = preco(porCod(p.cod), p.lado); desenhaPernas(); }
    else if (k === 'q') { var q = num(el.value); p.q = q > 0 ? q : 0; }
    else if (k === 'pr') { var v = num(el.value); p.pr = v >= 0 ? v : 0; }
    calcula();
  }
  elP.addEventListener('change', muda);
  elP.addEventListener('input', function (ev) { var k = ev.target.getAttribute('data-k'); if (k === 'q' || k === 'pr') muda(ev); });
  elP.addEventListener('click', function (ev) {
    if (!ev.target.classList.contains('so-tira')) return;
    pernas.splice(+ev.target.closest('.so-perna').getAttribute('data-i'), 1); selE.value = 'vazia'; desenhaPernas(); calcula();
  });
  $('so-add').addEventListener('click', function () {
    if (!D) return; var s = perto('C', D.S); pernas.push(perna(1, 'C', s, 100)); selE.value = 'vazia'; desenhaPernas(); calcula();
  });

  function T() { var x = D.v[selV.value]; return x ? x[0] / 252 : 0; }
  function vence(X) { // resultado no vencimento, em R$
    return pernas.reduce(function (t, p) {
      var v = p.tipo === 'A' ? X : (function () { var s = porCod(p.cod); if (!s) return 0; return p.tipo === 'C' ? Math.max(0, X - s[2]) : Math.max(0, s[2] - X); })();
      return t + p.lado * p.q * (v - p.pr);
    }, 0);
  }
  function hoje(X) { // valor hoje pelo modelo, em R$
    var tt = T(), r = D.r;
    return pernas.reduce(function (t, p) {
      if (p.tipo === 'A') return t + p.lado * p.q * (X - p.pr);
      var s = porCod(p.cod); if (!s) return t;
      var vi = (s[7] || D.vi || 30) / 100;
      return t + p.lado * p.q * (bs(p.tipo, X, s[2], tt, r, vi) - p.pr);
    }, 0);
  }

  function calcula() {
    if (!D) return;
    if (!pernas.length) { elR.innerHTML = ''; elG.innerHTML = ''; elD.textContent = ''; return; }
    var S = D.S, custo = pernas.reduce(function (t, p) { return t + p.lado * p.q * p.pr; }, 0);
    var inclina = pernas.reduce(function (t, p) { return t + p.lado * p.q * (p.tipo === 'P' ? 0 : 1); }, 0);
    var pts = [0, S * 3]; pernas.forEach(function (p) { var s = porCod(p.cod); if (s) pts.push(s[2]); });
    for (var i = 0; i <= 300; i++) pts.push(S * 3 * i / 300);
    var vals = pts.map(vence), mx = Math.max.apply(null, vals), mn = Math.min.apply(null, vals);
    var emp = [], a = 0;
    for (i = 1; i <= 3000; i++) { var x0 = S * 2 * (i - 1) / 3000, x1 = S * 2 * i / 3000, y0 = vence(x0), y1 = vence(x1);
      if ((y0 < 0) !== (y1 < 0) && Math.abs(y1 - y0) > 1e-9) emp.push(x0 + (x1 - x0) * Math.abs(y0) / Math.abs(y1 - y0)); }
    var tt = T(), del = pernas.reduce(function (t, p) {
      if (p.tipo === 'A') return t + p.lado * p.q;
      var s = porCod(p.cod); return s ? t + p.lado * p.q * dlt(p.tipo, S, s[2], tt, D.r, (s[7] || D.vi || 30) / 100) : t;
    }, 0);
    var tiles = [[custo >= 0 ? 'Custo para montar' : 'Crédito ao montar', R(Math.abs(custo))],
      ['Ganho máximo no vencimento', inclina > 0 ? 'ilimitado' : R(mx)], ['Perda máxima no vencimento', inclina < 0 ? 'ilimitada' : R(Math.min(0, mn))],
      ['Ponto' + (emp.length > 1 ? 's' : '') + ' de empate', emp.length ? emp.slice(0, 3).map(function (e) { return R(e) + ' (' + (e >= S ? '+' : '−') + f2(Math.abs(e / S - 1) * 100, 1) + '%)'; }).join(' e ') : '–'],
      ['Delta da posição', f2(del, 0) + ' ações']];
    elR.innerHTML = tiles.map(function (t) { return '<div class="ind"><p>' + t[0] + '</p><strong>' + t[1] + '</strong></div>'; }).join('');
    grafico();
  }

  function grafico() {
    var S = D.S, w = 600, h = 300, PL = 76, PR = 14, PT = 16, PB = 44, n = 160, xs = [], yv = [], yh = [];
    for (var i = 0; i <= n; i++) { var X = S * (0.7 + 0.6 * i / n); xs.push(X); yv.push(vence(X)); yh.push(hoje(X)); }
    var lo = Math.min.apply(null, yv.concat(yh, [0])), hi = Math.max.apply(null, yv.concat(yh, [0]));
    if (hi - lo < 1) { hi += 1; lo -= 1; }
    var pad = (hi - lo) * 0.06; lo -= pad; hi += pad;
    var X = function (v) { return PL + (w - PL - PR) * (v - xs[0]) / (xs[n] - xs[0]); }, Y = function (v) { return PT + (h - PT - PB) * (1 - (v - lo) / (hi - lo)); };
    var g = '', passo = Math.pow(10, Math.floor(Math.log10((hi - lo) / 4))), m = [1, 2, 2.5, 5, 10].map(function (k) { return k * passo; }).filter(function (k) { return (hi - lo) / k <= 6; })[0] || passo;
    for (var v = Math.ceil(lo / m) * m; v <= hi; v += m) g += '<line x1="' + PL + '" y1="' + Y(v).toFixed(1) + '" x2="' + (w - PR) + '" y2="' + Y(v).toFixed(1) + '" stroke="#e3e9ef"/><text x="' + (PL - 8) + '" y="' + (Y(v) + 5).toFixed(1) + '" text-anchor="end">' + f2(v, 0) + '</text>';
    [0.8, 0.9, 1, 1.1, 1.2].forEach(function (f) { g += '<text x="' + X(S * f).toFixed(1) + '" y="' + (h - PB + 20) + '" text-anchor="middle">' + f2(S * f) + '</text>'; });
    g += '<line x1="' + PL + '" y1="' + Y(0).toFixed(1) + '" x2="' + (w - PR) + '" y2="' + Y(0).toFixed(1) + '" stroke="#7a8794"/>';
    g += '<line x1="' + X(S).toFixed(1) + '" y1="' + PT + '" x2="' + X(S).toFixed(1) + '" y2="' + (h - PB) + '" stroke="#7a8794" stroke-dasharray="4 4"/><text x="' + (X(S) + 4).toFixed(1) + '" y="' + (PT + 12) + '">hoje</text>';
    var lin = function (ys, cor, tr) { return '<polyline fill="none" stroke="' + cor + '" stroke-width="2"' + (tr ? ' stroke-dasharray="6 5"' : '') + ' stroke-linejoin="round" points="' + ys.map(function (y, i) { return X(xs[i]).toFixed(1) + ',' + Y(y).toFixed(1); }).join(' ') + '"/>'; };
    elG.innerHTML = '<p class="leg-graf"><span><i style="background:#257de0"></i>No vencimento (' + data(selV.value) + ')</span> <span><i style="background:#f47230"></i>Hoje, pelo modelo</span></p>' +
      '<svg viewBox="0 0 ' + w + ' ' + h + '" class="graf so-svg" role="img" aria-label="Resultado da estratégia conforme o preço de ' + D.u + '"><g class="eixo">' + g + '</g>' +
      lin(yh, '#f47230', true) + lin(yv, '#257de0') + '<line class="so-mira" x1="0" y1="' + PT + '" x2="0" y2="' + (h - PB) + '" stroke="#16324a" visibility="hidden"/></svg>';
    var svg = elG.querySelector('svg'), mira = svg.querySelector('.so-mira');
    function mostra(ev) {
      var r = svg.getBoundingClientRect(), px = (ev.clientX - r.left) / r.width * w; if (px < PL || px > w - PR) return;
      var Xp = xs[0] + (px - PL) / (w - PL - PR) * (xs[n] - xs[0]);
      mira.setAttribute('x1', px); mira.setAttribute('x2', px); mira.setAttribute('visibility', 'visible');
      elD.innerHTML = 'Se ' + D.u + ' estiver a <strong>' + R(Xp) + '</strong> (' + (Xp >= S ? '+' : '−') + f2(Math.abs(Xp / S - 1) * 100, 1) + '%): no vencimento <strong>' + R(vence(Xp)) + '</strong>; hoje, pelo modelo, ' + R(hoje(Xp)) + '.';
    }
    svg.addEventListener('pointermove', mostra); svg.addEventListener('pointerdown', mostra);
    elD.textContent = 'Passe o dedo ou o mouse no gráfico para ver o resultado em cada preço.';
  }

  function carregaAtivo(u) {
    elI.textContent = 'Carregando ' + u + '…';
    var vai = function (d) {
      D = d; cache[u] = d;
      var vs = Object.keys(d.v).sort(), pref = vs.filter(function (v) { return d.v[v][1] && d.v[v][0] >= 5; })[0] || vs[0];
      selV.innerHTML = vs.map(function (v) { return '<option value="' + v + '"' + (v === pref ? ' selected' : '') + '>' + data(v) + ' · ' + (d.v[v][1] ? 'mensal' : 'semanal') + ' · ' + d.v[v][0] + ' dias úteis</option>'; }).join('');
      elI.innerHTML = '<strong>' + u + '</strong> fechou ' + data(d.d) + ' a <strong>' + R(d.S) + '</strong>' + (d.vi ? ' · volatilidade implícita de 1 mês ' + f2(d.vi, 1) + '%' : '') + ' · <a href="/opcoes/' + u.toLowerCase() + '/">grade completa</a>';
      modelo(selE.value);
    };
    if (cache[u]) return vai(cache[u]);
    fetch(BASE + u.toLowerCase() + '.json').then(function (r) { return r.json(); }).then(vai).catch(function () { elI.textContent = 'Não foi possível carregar as opções de ' + u + '.'; });
  }

  selU.innerHTML = ATIVOS.map(function (u) { return '<option>' + u + '</option>'; }).join('');
  var h0 = (location.hash || '').replace('#', '').toUpperCase();
  if (ATIVOS.indexOf(h0) >= 0) selU.value = h0;
  selU.addEventListener('change', function () { try { history.replaceState(null, '', '#' + selU.value); } catch (e) { } carregaAtivo(selU.value); });
  selV.addEventListener('change', function () {
    if (selE.value !== 'vazia') return modelo(selE.value);
    pernas.forEach(function (p) { if (p.tipo === 'A') return; var o = porCod(p.cod), s = perto(p.tipo, o ? o[2] : D.S); p.cod = s ? s[0] : ''; p.pr = preco(s, p.lado); });
    desenhaPernas(); calcula();
  });
  selE.addEventListener('change', function () { modelo(selE.value); });
  if (ATIVOS.length) carregaAtivo(selU.value);
})();
