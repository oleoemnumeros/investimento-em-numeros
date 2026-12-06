// Filtro de ações e de BDRs: lê /dados/filtro.json (ou o arquivo indicado em data-json) e filtra no navegador.
// Estado no endereço (#u=ibov&s=Bancos&pl=0~10&o=dy-), para o usuário salvar ou mandar o link.
(function () {
  var raiz = document.getElementById('filtro');
  if (!raiz) return;
  var META = JSON.parse(raiz.getAttribute('data-meta'));
  // a mesma página serve para ações e BDRs: arquivo de dados, endereço das páginas e nomes vêm do HTML
  var JSON_URL = raiz.getAttribute('data-json') || '/dados/filtro.json', BASE = raiz.getAttribute('data-base') || '/acoes/';
  var NOMES = JSON.parse(raiz.getAttribute('data-nomes') || '{"ibov":" ações do Ibovespa","todas":" ações da B3","item":"Ação","vazio":"Nenhuma ação","csv":"filtro-acoes"}');
  var POR = {}; META.forEach(function (m) { POR[m.k] = m; });
  var COLS_TAB = (raiz.getAttribute('data-cols') || 'pl,pvp,dy,roe,ml,ev,dle,v12,vm,liq').split(',');
  var PADRAO = (raiz.getAttribute('data-padrao') || 'pl,pvp').split(',');
  var dados = null, idx = {}, regras = [], ordem = { k: raiz.getAttribute('data-ordem') || 'vm', desc: true };
  var elRegras = document.getElementById('f-regras'), elAdd = document.getElementById('f-add');
  var elUniv = document.getElementById('f-univ'), elSetor = document.getElementById('f-setor');
  var elTot = document.getElementById('f-tot'), tab = document.getElementById('f-tab');

  function nf(v, c) {
    return v.toLocaleString('pt-BR', { minimumFractionDigits: c, maximumFractionDigits: c });
  }
  function curto(k) {
    return POR[k].r.replace(': percentil histórico', ' percentil').replace(': vs mediana histórica', ' vs mediana');
  }
  function colunas() {   // base + as colunas dos filtros ativos que não estão na base (ex.: percentil histórico)
    var extra = regras.map(function (r) { return r.k; }).filter(function (k) { return COLS_TAB.indexOf(k) < 0; });
    if (COLS_TAB.indexOf(ordem.k) < 0 && ordem.k !== 'tk' && extra.indexOf(ordem.k) < 0 && POR[ordem.k]) extra.push(ordem.k);
    return extra.concat(COLS_TAB);
  }
  function fmt(k, v, prej) {
    if (v === null || v === undefined) return (k === 'pl' || k === 'pl_p' || k === 'pl_m') && prej ? 'prejuízo' : '–';
    var m = POR[k];
    if (/_m$/.test(k)) return (v > 0 ? '+' : v < 0 ? '−' : '') + nf(Math.abs(v), 0) + '%';
    if (/_p$/.test(k)) return nf(v, 0);
    if (m.u === '%') return nf(v, m.c) + '%';
    if (m.u === 'R$ bi') return v >= 1 ? 'R$ ' + nf(v, 1) + ' bi' : 'R$ ' + nf(v * 1000, 0) + ' mi';
    if (m.u === 'R$ mi') return 'R$ ' + nf(v, v < 10 ? 1 : 0) + ' mi';
    if (m.u === 'mil') return nf(v, v < 10 ? 1 : 0) + ' mil';
    if (m.u === 'R$') return 'R$ ' + nf(v, 2);
    if (m.u === 'US$ bi') return v >= 1000 ? 'US$ ' + nf(v / 1000, 2) + ' tri' : v >= 1 ? 'US$ ' + nf(v, 1) + ' bi' : 'US$ ' + nf(v * 1000, 0) + ' mi';
    return nf(v, m.c);
  }
  function num(t) {
    t = (t || '').trim().replace(/\s/g, '');
    if (!t) return null;
    if (t.indexOf(',') >= 0) t = t.replace(/\./g, '').replace(',', '.');   // 1.234,5 -> 1234.5
    var v = parseFloat(t);
    return isNaN(v) ? null : v;
  }

  // ---------- regras ----------
  function desenhaRegras() {
    elRegras.innerHTML = '';
    regras.forEach(function (r, i) {
      var m = POR[r.k], d = document.createElement('div');
      d.className = 'f-regra';
      d.innerHTML = '<span class="f-nome" title="' + m.a + '">' + m.r + ' <small>(' + m.u + ')</small></span>' +
        '<label><span class="sr">mínimo</span><input inputmode="decimal" placeholder="mín." value="' + (r.min === null ? '' : String(r.min).replace('.', ',')) + '"></label>' +
        '<span class="f-ate">até</span>' +
        '<label><span class="sr">máximo</span><input inputmode="decimal" placeholder="máx." value="' + (r.max === null ? '' : String(r.max).replace('.', ',')) + '"></label>' +
        '<button type="button" class="f-x" aria-label="Tirar filtro ' + m.r + '">×</button>';
      var ins = d.querySelectorAll('input');
      ins[0].addEventListener('input', function () { r.min = num(this.value); atualiza(); });
      ins[1].addEventListener('input', function () { r.max = num(this.value); atualiza(); });
      d.querySelector('.f-x').addEventListener('click', function () { regras.splice(i, 1); desenhaRegras(); atualiza(); });
      elRegras.appendChild(d);
    });
    Array.prototype.forEach.call(elAdd.options, function (o) {
      o.disabled = !!o.value && regras.some(function (r) { return r.k === o.value; });
    });
  }
  elAdd.addEventListener('change', function () {
    if (!this.value) return;
    regras.push({ k: this.value, min: null, max: null });
    this.value = '';
    desenhaRegras(); atualiza();
    var ins = elRegras.querySelectorAll('.f-regra:last-child input'); if (ins[0]) ins[0].focus();
  });
  elUniv.addEventListener('change', atualiza);
  elSetor.addEventListener('change', atualiza);

  // ---------- endereço ----------
  function paraHash() {
    var p = ['u=' + elUniv.value];
    if (elSetor.value) p.push('s=' + encodeURIComponent(elSetor.value));
    regras.forEach(function (r) { p.push(r.k + '=' + (r.min === null ? '' : r.min) + '~' + (r.max === null ? '' : r.max)); });
    p.push('o=' + ordem.k + (ordem.desc ? '-' : '+'));
    return '#' + p.join('&');
  }
  function deHash(h) {
    regras = [];
    (h || '').replace(/^#/, '').split('&').forEach(function (par) {
      var kv = par.split('='), k = kv[0], v = decodeURIComponent(kv[1] || '');
      if (k === 'u') elUniv.value = v === 'todas' ? 'todas' : 'ibov';
      else if (k === 's') elSetor.value = v;
      else if (k === 'o') { ordem.k = v.replace(/[+-]$/, ''); ordem.desc = /-$/.test(v); }
      else if (POR[k]) {
        var a = v.split('~');
        regras.push({ k: k, min: a[0] === '' ? null : parseFloat(a[0]), max: a[1] === '' || a[1] === undefined ? null : parseFloat(a[1]) });
      }
    });
    if (!POR[ordem.k] && ordem.k !== 'tk') ordem = { k: 'vm', desc: true };
  }
  Array.prototype.forEach.call(document.querySelectorAll('.f-at'), function (b) {
    b.addEventListener('click', function () {
      var q = b.getAttribute('data-q');
      if (!q) { regras = []; elSetor.value = ''; }
      else {
        var kv = q.split('='), a = kv[1].split('~');
        regras = regras.filter(function (r) { return r.k !== kv[0]; });
        regras.push({ k: kv[0], min: a[0] === '' ? null : parseFloat(a[0]), max: a[1] === '' ? null : parseFloat(a[1]) });
      }
      desenhaRegras(); atualiza();
    });
  });

  // ---------- resultado ----------
  function passa(l) {
    if (elUniv.value === 'ibov' && !l[idx.ibov]) return false;
    if (elSetor.value && l[idx.setor] !== elSetor.value) return false;
    for (var i = 0; i < regras.length; i++) {
      var r = regras[i], v = l[idx[r.k]];
      if (r.min === null && r.max === null) continue;
      if (v === null || v === undefined) return false;
      if (r.min !== null && v < r.min) return false;
      if (r.max !== null && v > r.max) return false;
    }
    return true;
  }
  function cabecalho() {
    var th = function (k, rot) {
      var on = ordem.k === k, seta = on ? (ordem.desc ? ' ▼' : ' ▲') : '';
      return '<th' + (k === 'tk' ? ' class="nm"' : '') + '><button type="button" class="f-ord" data-k="' + k + '"' +
        (on ? ' aria-sort="' + (ordem.desc ? 'descending' : 'ascending') + '"' : '') + '>' + rot + seta + '</button></th>';
    };
    tab.tHead.innerHTML = '<tr>' + th('tk', NOMES.item) + colunas().map(function (k) { return th(k, curto(k)); }).join('') + '</tr>';
    Array.prototype.forEach.call(tab.tHead.querySelectorAll('.f-ord'), function (b) {
      b.addEventListener('click', function () {
        var k = b.getAttribute('data-k');
        if (ordem.k === k) ordem.desc = !ordem.desc;
        else { ordem.k = k; ordem.desc = k !== 'tk' && !/^(pl|pvp|ev|dle)(_p|_m)?$/.test(k); }
        atualiza();
      });
    });
  }
  var resultado = [];
  function atualiza() {
    if (!dados) return;
    resultado = dados.linhas.filter(passa);
    var k = ordem.k, i = idx[k], s = ordem.desc ? -1 : 1;
    resultado.sort(function (a, b) {
      var x = a[i], y = b[i];
      if (x === null || x === undefined) return 1;
      if (y === null || y === undefined) return -1;
      return (k === 'tk' ? String(x).localeCompare(String(y)) : x - y) * s;
    });
    cabecalho();
    var html = '';
    resultado.forEach(function (l) {
      var prej = l[idx.prej];
      html += '<tr><td class="nm"><a href="' + BASE + l[0].toLowerCase() + '/"><strong>' + l[0] + '</strong></a><br><span class="sm">' +
        l[idx.nome] + '</span></td>' + colunas().map(function (c) {
          var v = l[idx[c]], cls = c === 'v12' && v !== null ? (v > 0 ? ' class="up"' : v < 0 ? ' class="dn"' : '') : '';
          if (COLS_TAB.indexOf(c) < 0) cls = ' class="hist"';
          return '<td' + cls + '>' + fmt(c, v, prej) + '</td>';
        }).join('') + '</tr>';
    });
    tab.tBodies[0].innerHTML = html || '<tr><td colspan="' + (colunas().length + 1) + '">' + NOMES.vazio + ' passa em todos os filtros. Afrouxe algum limite.</td></tr>';
    if (window.encolheTabela) window.encolheTabela(tab);
    var base = dados.linhas.filter(function (l) { return elUniv.value !== 'ibov' || l[idx.ibov]; }).length;
    elTot.innerHTML = '<strong>' + resultado.length + '</strong> de ' + base + (elUniv.value === 'ibov' ? NOMES.ibov : NOMES.todas) +
      ' passam no filtro.';
    try { history.replaceState(null, '', paraHash()); } catch (e) { }
  }

  // ---------- CSV e link ----------
  document.getElementById('f-csv').addEventListener('click', function () {
    var cols = colunas();
    var cab = [NOMES.item, 'Empresa', 'Setor', 'Preço'].concat(cols.map(function (k) { return POR[k].r + ' (' + POR[k].u + ')'; }));
    var linhas = [cab].concat(resultado.map(function (l) {
      return [l[0], l[idx.nome], l[idx.setor], l[idx.preco]].concat(cols.map(function (k) { return l[idx[k]]; }))
        .map(function (v) { return v === null || v === undefined ? '' : typeof v === 'number' ? String(v).replace('.', ',') : '"' + String(v).replace(/"/g, '""') + '"'; }).join(';');
    }));
    var a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob(['﻿' + linhas.join('\n')], { type: 'text/csv;charset=utf-8' }));
    a.download = NOMES.csv + '-' + dados.data + '.csv';
    document.body.appendChild(a); a.click(); a.remove();
  });
  document.getElementById('f-link').addEventListener('click', function () {
    var msg = document.getElementById('f-msg'), url = location.href;
    var ok = function () { msg.textContent = 'Link copiado.'; setTimeout(function () { msg.textContent = ''; }, 2500); };
    if (navigator.clipboard) navigator.clipboard.writeText(url).then(ok, function () { msg.textContent = url; });
    else msg.textContent = url;
  });

  // ---------- início ----------
  deHash(location.hash);
  if (!location.hash) regras = PADRAO.map(function (k) { return { k: k, min: null, max: null }; });
  desenhaRegras();
  elTot.textContent = 'Carregando…';
  fetch(JSON_URL).then(function (r) { return r.json(); }).then(function (d) {
    dados = d;
    d.cols.forEach(function (c, i) { idx[c] = i; });
    atualiza();
  }).catch(function () { elTot.textContent = 'Não foi possível carregar os dados. Recarregue a página.'; });
})();
