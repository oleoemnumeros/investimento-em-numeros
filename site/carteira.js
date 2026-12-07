// Minha carteira: tudo acontece no navegador. A carteira fica no localStorage ("carteira-v1") e nada é enviado.
// A chave "carteira-v1" não muda entre versões do site: mudar a chave faria a pessoa perder a carteira.
(function () {
  "use strict";
  var CHAVE = "carteira-v1";
  var $ = function (id) { return document.getElementById(id) || FANTASMA; };
  // elemento que não existe (página antiga ainda em cache com o script novo): aceita tudo e não quebra a página
  var FANTASMA = { style: {}, dataset: {}, classList: { add: function () {}, remove: function () {}, toggle: function () {}, contains: function () { return false; } },
    addEventListener: function () {}, insertAdjacentHTML: function () {}, querySelectorAll: function () { return []; }, focus: function () {}, select: function () {} };
  function on(id, ev, fn) { var el = document.getElementById(id); if (el) el.addEventListener(ev, fn); }
  var DADOS = null;
  var cart = ler();
  try { if (cart.length) localStorage.setItem(CHAVE + "-copia", JSON.stringify(cart)); } catch (e) { /* sem espaço */ }   // já cria a cópia de segurança
  var textoEditado = false;          // a pessoa mexeu na caixa de colar: não sobrescrever o que ela digitou
  var aberto = {};                   // listas expandidas ("ver todos"), mantidas entre redesenhos
  var filtro = { setor: "acao", docs: "todos", nt: "todos", cat: "" };
  // Cores por tipo e por fatia (ordem fixa; "Outros" sempre cinza). Paleta categórica validada (dataviz).
  var COR_TIPO = { acao: "#257de0", fii: "#f47230", bdr: "#00b894", etf: "#f2a600", td: "#ee7fac", deb: "#7e5bd6" };
  var NOME_TIPO = { acao: "Ações", fii: "FIIs", bdr: "BDRs", etf: "ETFs", td: "Tesouro", deb: "Debêntures" };
  var CORES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"], OUTROS = "#b8c2cc";
  var CAT = { fr: "Fato relevante", cm: "Comunicado ao mercado", av: "Aviso aos acionistas", rl: "Relatório", as: "Assembleia", ot: "Outros documentos" };
  var TAG = { fr: "fr", av: "av" };

  function ler() {
    var v = [];
    try { v = JSON.parse(localStorage.getItem(CHAVE) || "[]"); } catch (e) { v = []; }
    if (!Array.isArray(v) || !v.length) {   // principal vazia ou estragada: tenta a cópia de segurança
      try { var c = JSON.parse(localStorage.getItem(CHAVE + "-copia") || "[]"); if (Array.isArray(c) && c.length) v = c; } catch (e) { /* sem cópia */ }
    }
    return Array.isArray(v) ? v.filter(function (x) { return x && x.tk && x.q > 0; }) : [];
  }
  function gravar(apagar) {
    try {
      localStorage.setItem(CHAVE, JSON.stringify(cart));
      if (cart.length) localStorage.setItem(CHAVE + "-copia", JSON.stringify(cart));
      else if (apagar) localStorage.removeItem(CHAVE + "-copia");
    } catch (e) { msg("Não foi possível guardar neste navegador (modo anônimo?). Use \"Guardar link da carteira\"."); }
  }
  // lista antiga do botão "+ Minha carteira" (chave "carteira", só tickers, sem quantidade): oferece completar
  function antigos() {
    var v = [];
    try { v = JSON.parse(localStorage.getItem("carteira") || "[]"); } catch (e) { v = []; }
    if (!Array.isArray(v)) return;
    var tem = {}; cart.forEach(function (x) { tem[x.tk] = 1; });
    v = v.map(function (t) { return String(t).toUpperCase(); }).filter(function (t) { return /^[A-Z0-9]{4,6}$/.test(t) && !tem[t] && DADOS && DADOS.ativos[t]; });
    try { if (v.length) localStorage.setItem("carteira", JSON.stringify(v)); else localStorage.removeItem("carteira"); } catch (e) {}
    var box = document.getElementById("cart-antigos");
    if (!v.length) { if (box) box.remove(); return; }
    if (!box) { $("cart-saida").insertAdjacentHTML("beforebegin", '<p class="cd cart-antigos" id="cart-antigos"></p>'); box = document.getElementById("cart-antigos"); }
    if (!box) return;
    box.innerHTML = "Você marcou antes, sem quantidade: " + v.map(function (t) { return '<button type="button" class="cart-ant" data-tk="' + t + '">' + t + "</button>"; }).join(" ") + " · toque para informar a quantidade.";
    box.querySelectorAll("button").forEach(function (b) {
      b.addEventListener("click", function () { var d = $("cart-montar-det"); d.open = true; $("cart-tk").value = b.getAttribute("data-tk"); $("cart-q").value = "";
        if (d.scrollIntoView) d.scrollIntoView({ behavior: "smooth", block: "start" }); $("cart-q").focus(); });
    });
  }
  // Imposto de renda sobre os proventos, para pessoa física residente no Brasil (regras de 2026):
  // JCP: 17,5% na fonte (15% se pago até 2025). Dividendos de uma mesma empresa: 10% na fonte sobre o total do mês
  // quando passam de R$ 50 mil no mês (Lei 15.270/2025). Rendimentos de FII, Fiagro e FI-Infra: isentos.
  // BDR: não há retenção na fonte; o IR é apurado no carnê-leão (tabela progressiva), então não é descontado aqui.
  var NOTA_IR = '<p class="sm cart-nota-ir">IR estimado para pessoa física: JCP com 17,5% retido na fonte; dividendos isentos, salvo quando a mesma empresa paga mais de R$ 50 mil a você no mês (aí são 10% sobre o total); rendimentos de FII, Fiagro e FI-Infra isentos; proventos de ETF, 15% retidos na fonte. BDR: o imposto é pago por você no carnê-leão, conforme a sua renda, e não está descontado. Não é recomendação nem cálculo oficial.</p>';
  function impostos(lista) {
    var divMes = {};   // soma de dividendos por empresa (4 letras do código) e mês de pagamento
    lista.forEach(function (p) {
      if (p.t === "acao" && /^divid/i.test(p.tipo)) { var k = p.tk.slice(0, 4) + "|" + (p.pag || p.com).slice(0, 7); divMes[k] = (divMes[k] || 0) + p.rec; }
    });
    lista.forEach(function (p) {
      var ir = 0, txt = "isento";
      if (p.t === "bdr") { txt = "carnê-leão"; }
      else if (p.t === "etf") { ir = p.rec * 0.15; txt = "−" + fR(ir) + " (15%)"; }
      else if (/^jcp/i.test(p.tipo)) { var al = (p.pag || p.com) < "2026-01-01" ? 0.15 : 0.175; ir = p.rec * al; txt = "−" + fR(ir) + " (" + fN(al * 100, 1) + "%)"; }
      else if (p.t === "acao" && /^divid/i.test(p.tipo) && divMes[p.tk.slice(0, 4) + "|" + (p.pag || p.com).slice(0, 7)] > 50000) { ir = p.rec * 0.10; txt = "−" + fR(ir) + " (10%)"; }
      else if (/^(amort|restit)/i.test(p.tipo)) { txt = "–"; }
      p.ir = ir; p.liq = p.rec - ir; p.irTxt = txt;
    });
  }
  function msg(t) { $("cart-msg").textContent = t || ""; }
  var fN = function (v, c) { return (v == null || isNaN(v)) ? "–" : v.toLocaleString("pt-BR", { minimumFractionDigits: c, maximumFractionDigits: c }); };
  var fR = function (v) { return v == null ? "–" : "R$ " + fN(v, 2); };
  // valor curto para os quadros: R$ 2,18 mi · R$ 212,6 mil · R$ 16.842 · R$ 987,40
  var fC = function (v) {
    if (v == null || isNaN(v)) return "–";
    var a = Math.abs(v);
    if (a >= 1e6) return "R$ " + fN(v / 1e6, 2) + " mi";
    if (a >= 1e5) return "R$ " + fN(v / 1e3, 1) + " mil";
    if (a >= 1e3) return "R$ " + fN(v, 0);
    return fR(v);
  };
  // a B3 usa 31/12/9999 para pagamento ainda sem data
  var fD = function (d) { return d && d.slice(0, 4) !== "9999" ? d.slice(8, 10) + "/" + d.slice(5, 7) + "/" + d.slice(0, 4) : "a definir"; };
  var fDc = function (d) { return d && d.slice(0, 4) !== "9999" ? d.slice(8, 10) + "/" + d.slice(5, 7) : "a definir"; };
  // variação do dia: ▲ verde / ▼ vermelho, sempre com o sinal no número (dá para ler sem as cores)
  var classeDia = function (v) { return v > 0.005 ? "up" : v < -0.005 ? "dn" : "zero"; };
  var setaDia = function (v) { var c = classeDia(v); return '<span class="seta" aria-hidden="true">' + (c === "up" ? "▲" : c === "dn" ? "▼" : "■") + '</span>'; };
  var sinal = function (v) { return v > 0.005 ? "+" : v < -0.005 ? "−" : ""; };
  var fRs = function (v) { return sinal(v) + fR(Math.abs(v)); };
  var fPs = function (p) { return (p > 0.005 ? "+" : p < -0.005 ? "−" : "") + fN(Math.abs(p), 2) + "%"; };
  var MES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
  var esc = function (t) { return String(t == null ? "" : t).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); };
  var hoje = new Date(); hoje = hoje.getFullYear() + "-" + String(hoje.getMonth() + 1).padStart(2, "0") + "-" + String(hoje.getDate()).padStart(2, "0");

  function numero(t) {
    t = String(t).trim();
    if (/,/.test(t)) t = t.replace(/\./g, "").replace(",", ".");
    else if (/^\d{1,3}(\.\d{3})+$/.test(t)) t = t.replace(/\./g, "");   // 1.000 = mil (ponto de milhar)
    var n = parseFloat(t); return isNaN(n) ? null : n;
  }
  function por(tk, q) {
    tk = String(tk || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
    if (!tk) return "Digite o código do papel.";
    if (DADOS && !DADOS.ativos[tk]) return tk + " não está no site (confira o código).";
    if (q == null || q < 0) return "Quantidade inválida.";
    var i = cart.findIndex(function (x) { return x.tk === tk; });
    if (q === 0) { if (i >= 0) cart.splice(i, 1); }
    else if (i >= 0) cart[i].q = q; else cart.push({ tk: tk, q: q });
    return "";
  }

  // ---------------------------------------------------------------- peças visuais
  // lista com as N primeiras linhas e botão "ver todos"
  function limita(id, itens, n) {
    var tudo = aberto[id], mostra = tudo ? itens : itens.slice(0, n);
    var btn = itens.length > n ? '<button type="button" class="btn on cart-mais" data-lista="' + id + '">' +
      (tudo ? "Mostrar menos" : "Ver todos (" + itens.length + ")") + '</button>' : "";
    return { html: mostra.join(""), btn: btn };
  }
  function tabela(cab, linhas, id, n, vazio) {
    if (!linhas.length) return vazio ? '<p class="sm">' + vazio + '</p>' : "";
    var r = limita(id, linhas, n);
    return '<div class="tw"><table class="tb"><thead><tr>' + cab.map(function (c) { return "<th>" + c + "</th>"; }).join("") +
      '</tr></thead><tbody>' + r.html + '</tbody></table></div>' + r.btn;
  }
  // rosca: fatias [{rot, v, cor}] com o total no meio e a legenda com %
  function rosca(titulo, fatias, centro) {
    var tot = fatias.reduce(function (s, f) { return s + f.v; }, 0);
    if (!tot) return "";
    var R = 55, C = 2 * Math.PI * R, ac = 0, gap = fatias.length > 1 ? 1.5 : 0;
    var arcos = fatias.map(function (f) {
      var L = f.v / tot * C, l = Math.max(L - gap, 0.5), a = '<circle r="' + R + '" cx="70" cy="70" fill="none" stroke="' + f.cor + '" stroke-width="17" stroke-dasharray="' +
        l.toFixed(2) + " " + (C - l).toFixed(2) + '" stroke-dashoffset="' + (-ac).toFixed(2) +
        '" transform="rotate(-90 70 70)"><title>' + esc(f.rot) + ": " + fN(f.v / tot * 100, 1) + "% · " + fR(f.v) + '</title></circle>';
      ac += L; return a;
    }).join("");
    var leg = fatias.map(function (f) {
      return '<li title="' + esc(fR(f.v)) + '"><span class="cart-bola" style="background:' + f.cor + '"></span><span class="cart-leg-rot">' + esc(f.rot) +
        '</span><span class="cart-leg-v">' + fN(f.v / tot * 100, 1) + '%</span></li>';
    }).join("");
    return '<section class="cd cart-graf"><h2>' + titulo + '</h2><div class="cart-rosca"><svg viewBox="0 0 140 140" width="140" height="140" role="img" aria-label="' +
      esc(titulo) + '">' + arcos + '<text x="70" y="66" text-anchor="middle" class="cart-centro-r">' + esc(centro[0]) + '</text><text x="70" y="84" text-anchor="middle" class="cart-centro-v">' +
      esc(centro[1]) + '</text></svg><ul class="cart-leg">' + leg + '</ul></div></section>';
  }
  function fatiasPor(grupos, max) {   // {rótulo: valor} -> 5 maiores + Outros
    var ls = Object.keys(grupos).map(function (k) { return [k, grupos[k]]; }).sort(function (p, q) { return q[1] - p[1]; });
    var f = ls.slice(0, max).map(function (x, i) { return { rot: x[0], v: x[1], cor: CORES[i] }; });
    var resto = ls.slice(max).reduce(function (s, x) { return s + x[1]; }, 0);
    if (resto > 0) f.push({ rot: "Outros", v: resto, cor: OUTROS });
    return f;
  }
  // barras empilhadas por tipo, mês a mês; a parte a receber em tom claro
  function barras(meses, porMes) {
    if (!meses.length) return '<p class="sm">Seus papéis não pagaram proventos nos últimos 12 meses.</p>';
    var W = 960, H = 250, PL = 8, PB = 40, PT = 20, bw = (W - PL * 2) / meses.length;
    var max = Math.max.apply(null, meses.map(function (m) { return porMes[m].tot; })) || 1;
    var tipos = ["acao", "fii", "bdr", "etf", "td", "deb"], hoje7 = hoje.slice(0, 7), soma = 0, temRec = false;
    var g = meses.map(function (m, i) {
      var x = PL + i * bw + bw * 0.18, w = bw * 0.64, y = H - PB, partes = "", d = porMes[m];
      if (m < hoje7) soma += d.pago;   // média só dos 12 meses completos
      tipos.forEach(function (t) {
        [["p", 1], ["r", 0.35]].forEach(function (z) {
          var v = d[t + z[0]] || 0; if (v <= 0) return;
          if (z[0] === "r") temRec = true;
          var h = v / max * (H - PB - PT); y -= h;
          partes += '<rect x="' + x.toFixed(1) + '" y="' + y.toFixed(1) + '" width="' + w.toFixed(1) + '" height="' + Math.max(h - 1, 0.5).toFixed(1) +
            '" rx="2" fill="' + COR_TIPO[t] + '" fill-opacity="' + z[1] + '"></rect>';
        });
      });
      var rot = MES[+m.slice(5, 7) - 1], ano = (m.slice(5, 7) === "01" || i === 0) ? m.slice(0, 4) : "";
      var dica = MES[+m.slice(5, 7) - 1] + "/" + m.slice(0, 4) + ": " + fR(d.tot) + (d.receber ? " (" + fR(d.receber) + " a receber)" : "");
      return '<g class="cart-bar"><title>' + dica + '</title><rect x="' + (PL + i * bw).toFixed(1) + '" y="0" width="' + bw.toFixed(1) + '" height="' + H + '" fill="transparent"></rect>' +
        partes + '<text x="' + (PL + i * bw + bw / 2).toFixed(1) + '" y="' + (H - PB + 16) + '" text-anchor="middle" class="cart-eixo">' + rot + '</text>' +
        (ano ? '<text x="' + (PL + i * bw + bw / 2).toFixed(1) + '" y="' + (H - PB + 32) + '" text-anchor="middle" class="cart-eixo cart-ano">' + ano + '</text>' : "") +
        (d.tot === max ? '<text x="' + (PL + i * bw + bw / 2).toFixed(1) + '" y="' + (Math.max(y - 5, 11)).toFixed(1) + '" text-anchor="middle" class="cart-rot">' + fC(d.tot) + '</text>' : "") + '</g>';
    }).join("");
    var leg = tipos.filter(function (t) { return meses.some(function (m) { return porMes[m][t + "p"] || porMes[m][t + "r"]; }); })
      .map(function (t) { return '<li><span class="cart-bola" style="background:' + COR_TIPO[t] + '"></span>' + NOME_TIPO[t] + '</li>'; }).join("");
    return '<p class="cart-media">Média recebida nos últimos 12 meses completos: <strong>' + fC(soma / 12) + ' por mês</strong></p>' +
      '<div class="cart-barras"><svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Proventos por mês">' +
      '<line x1="0" x2="' + W + '" y1="' + (H - PB) + '" y2="' + (H - PB) + '" stroke="#d6dee5"></line>' + g + '</svg></div><ul class="cart-leg cart-leg-h">' + leg +
      (temRec ? '<li><span class="cart-bola cart-bola-clara"></span>Tom claro: a receber (anunciado)</li>' : "") + '</ul>';
  }
  function lista(id, itens, vazio) {   // <ul> com 5 itens e o botão logo depois
    var ul = $(id), r = limita(id, itens, 5);
    ul.innerHTML = itens.length ? r.html : '<li>' + vazio + '</li>';
    var b = ul.nextElementSibling; if (b && b.classList.contains("cart-mais")) b.remove();
    if (r.btn) ul.insertAdjacentHTML("afterend", r.btn);
  }

  // ---------------------------------------------------------------- página
  function desenhar() {
    if (DADOS) try { antigos(); } catch (e) { /* lista antiga é só um extra */ }
    try { desenha(); } catch (e) {
      $("cart-saida").hidden = true; $("cart-vazia").hidden = true; $("cart-carregando").hidden = false;
      $("cart-carregando").innerHTML = "<p>Sua carteira está guardada (" + cart.length + " papéis), mas houve um erro ao montar a página. Recarregue a página; se continuar, use \"Guardar link da carteira\" e nos avise.</p>";
      if (window.console) console.error(e);
    }
  }
  function desenha() {
    var tem = cart.length > 0 && DADOS;
    $("cart-carregando").hidden = true;
    $("cart-saida").hidden = !tem; $("cart-vazia").hidden = !!tem;
    if (!textoEditado) $("cart-texto").value = cart.map(function (x) { return x.tk + " " + String(x.q).replace(".", ","); }).join("\n");
    if (!tem) { $("cart-montar-det").open = true; return; }
    var A = DADOS.ativos, total = 0, renda = 0, dia = 0, diaBase = 0, diaN = 0, linhas = [], prov = [], docs = [], nts = [], fora = [], porTipo = { acao: 0, fii: 0, bdr: 0, etf: 0, td: 0, deb: 0 };
    var setores = { acao: {}, fii: {}, bdr: {}, etf: {}, td: {}, deb: {} }, porMes = {};
    cart.forEach(function (x) {
      var a = A[x.tk]; if (!a) { fora.push(x.tk); return; }
      var v = a.p * x.q; total += v; renda += (a.r12 || 0) * x.q; porTipo[a.t] += v;
      // variação do dia: fechamento contra o anterior, com o provento que ficou "ex" somado de volta; sem negócio no dia, conta como sem variação
      var dv = null;
      if (a.pa) { dv = (a.p - a.pa + (a.px || 0)) * x.q; dia += dv; diaBase += a.pa * x.q; diaN++; } else diaBase += v;
      var s = a.s || (a.t === "fii" ? "Outros" : "Sem setor");
      setores[a.t][s] = (setores[a.t][s] || 0) + v;
      (a.pv || []).forEach(function (p) {
        if ((p[1] && p[1] >= hoje) || p[0] >= hoje) prov.push({ tk: x.tk, t: a.t, u: a.u, com: p[0], pag: p[1], v: p[2], tipo: p[3], rec: p[2] * x.q });
      });
      Object.keys(a.m || {}).forEach(function (m) {
        var d = porMes[m] = porMes[m] || { tot: 0, pago: 0, receber: 0 };
        var pg = a.m[m][0] * x.q, rc = a.m[m][1] * x.q;
        d[a.t + "p"] = (d[a.t + "p"] || 0) + pg; d[a.t + "r"] = (d[a.t + "r"] || 0) + rc;
        d.pago += pg; d.receber += rc; d.tot += pg + rc;
      });
      (a.d || []).forEach(function (d) { docs.push({ tk: x.tk, t: a.t, u: a.u, d: d[0], c: d[1], tit: d[2], l: d[3] }); });
      (a.nt || []).forEach(function (n) { nts.push({ tk: x.tk, t: a.t, u: a.u, d: n[0], f: n[1], tit: n[2], l: n[3] }); });
      linhas.push({ x: x, a: a, v: v, dv: dv });
    });
    linhas.sort(function (p, q) { return q.v - p.v; });
    // Fiagro e FI-Infra entram no grupo dos fundos: os rótulos deixam de dizer só "FIIs"
    var comOutros = linhas.some(function (l) { return l.a.t === "fii" && l.a.k; });
    NOME_TIPO.fii = comOutros ? "FIIs e fundos" : "FIIs";

    impostos(prov);
    // resumo
    var aRec = prov.filter(function (p) { return p.pag && p.pag >= hoje; });
    var aReceber = aRec.reduce(function (s, p) { return s + p.rec; }, 0);
    var aReceberLiq = aRec.reduce(function (s, p) { return s + p.liq; }, 0);
    prov.sort(function (p, q) { return (p.pag || p.com).localeCompare(q.pag || q.com); });
    var prox = prov.filter(function (p) { return p.pag && p.pag >= hoje; })[0];
    $("cart-valor").textContent = fR(total);
    var elDia = $("cart-dia");
    if (elDia) {
      elDia.hidden = !diaN;
      if (diaN) {
        var dp = diaBase ? dia / diaBase * 100 : 0;
        elDia.className = "cart-dia " + classeDia(dia);
        elDia.innerHTML = setaDia(dia) + " " + fRs(dia) + " (" + fPs(dp) + ")<small>no dia · fechamento de " + fD(DADOS.pregao) + "</small>";
        elDia.title = "Variação do dia: fechamento de " + fD(DADOS.pregao) + " contra o pregão anterior. Nos papéis que ficaram ex, o provento é somado de volta. Papéis sem negócio no dia contam como sem variação.";
      }
    }
    var nT = function (t) { return linhas.filter(function (l) { return l.a.t === t; }).length; };
    var NOME1 = { acao: ["ação", "ações"], fii: comOutros ? ["fundo", "fundos"] : ["FII", "FIIs"], bdr: ["BDR", "BDRs"], etf: ["ETF", "ETFs"], td: ["título do Tesouro", "títulos do Tesouro"], deb: ["debênture", "debêntures"] };
    $("cart-composicao").textContent = ["acao", "fii", "bdr", "etf", "td", "deb"].filter(function (t) { return nT(t); })
      .map(function (t) { return nT(t) + " " + NOME1[t][nT(t) === 1 ? 0 : 1]; }).join(" · ");
    var kpi = function (rot, val, sub, cheio) {
      return '<div class="cart-kpi"><p>' + rot + '</p><strong' + (cheio ? ' title="' + esc(cheio) + '"' : "") + '>' + val + '</strong>' + (sub ? '<span>' + sub + '</span>' : "") + '</div>';
    };
    var noDia = prox ? prov.filter(function (p) { return p.pag === prox.pag; }) : [];
    $("cart-resumo").innerHTML = kpi("Renda em 12 meses", fC(renda), "proventos com data-com em 12 meses", fR(renda)) +
      kpi("Dividend yield", total ? fN(renda / total * 100, 2) + "%" : "–", "renda 12m ÷ valor") +
      kpi("A receber (líquido)", fC(aReceberLiq), aReceber - aReceberLiq > 0.005 ? "−" + fC(aReceber - aReceberLiq) + " de IR" : "anunciados · sem IR na fonte", "Líquido " + fR(aReceberLiq) + " · bruto " + fR(aReceber) + " · IR " + fR(aReceber - aReceberLiq)) +
      kpi("Próximo pagamento", prox ? fDc(prox.pag) : "–", prox ? noDia.map(function (p) { return p.tk; }).filter(function (v, i, s) { return s.indexOf(v) === i; }).slice(0, 3).join(", ") +
        " · " + fC(noDia.reduce(function (s, p) { return s + p.liq; }, 0)) + " líq." : "nada anunciado");

    // gráficos de rosca
    var gr = rosca("Carteira por tipo", ["acao", "fii", "bdr", "etf", "td", "deb"].filter(function (t) { return porTipo[t] > 0; })
      .map(function (t) { return { rot: NOME_TIPO[t], v: porTipo[t], cor: COR_TIPO[t] }; }), ["total", fC(total)]);
    [["acao", "Ações por setor"], ["fii", comOutros ? "Fundos por segmento" : "FIIs por segmento"], ["bdr", "BDRs por setor"], ["etf", "ETFs por grupo"], ["td", "Tesouro por tipo"], ["deb", "Debêntures por indexador"]].forEach(function (z) {
      if (porTipo[z[0]] > 0) gr += rosca(z[1], fatiasPor(setores[z[0]], 5), [NOME1[z[0]][1], fC(porTipo[z[0]])]);
    });
    $("cart-graficos").innerHTML = gr;

    // proventos mês a mês: os 12 meses até hoje e os anunciados à frente
    var d0 = new Date(hoje.slice(0, 7) + "-15T12:00:00"); d0.setMonth(d0.getMonth() - 12);   // 12 meses completos + o mês atual
    var m = d0.getFullYear() + "-" + String(d0.getMonth() + 1).padStart(2, "0");
    var fim = Object.keys(porMes).sort().pop() || hoje.slice(0, 7), meses = [];
    if (fim < hoje.slice(0, 7)) fim = hoje.slice(0, 7);
    var d6 = new Date(hoje.slice(0, 7) + "-15T12:00:00"); d6.setMonth(d6.getMonth() + 6);
    var lim6 = d6.getFullYear() + "-" + String(d6.getMonth() + 1).padStart(2, "0");
    if (fim > lim6) fim = lim6;
    while (m <= fim && meses.length < 24) {
      meses.push(m); porMes[m] = porMes[m] || { tot: 0, pago: 0, receber: 0 };
      var y = +m.slice(0, 4), mm = +m.slice(5, 7) + 1; if (mm > 12) { y++; mm = 1; } m = y + "-" + String(mm).padStart(2, "0");
    }
    $("cart-mensal").innerHTML = barras(meses.some(function (k) { return porMes[k].tot > 0; }) ? meses : [], porMes);

    // próximos proventos (5 primeiros)
    $("cart-prov").innerHTML = tabela(["Papel", "Pagamento", "Líquido", "IR", "Bruto", "Tipo", "Data-com", "Por cota"], prov.map(function (p) {
      return '<tr><td><a href="' + p.u + '">' + p.tk + '</a></td><td>' + fD(p.pag) + '</td><td><strong>' + fR(p.liq) + '</strong></td><td class="cart-ir">' + p.irTxt + '</td><td>' + fR(p.rec) +
        '</td><td>' + esc(p.tipo) + '</td><td>' + fD(p.com) + (p.com >= hoje ? ' <span class="tag av">à frente</span>' : '') + '</td><td>R$ ' + fN(p.v, 4) + '</td></tr>';
    }), "prov", 5, "Nenhum provento anunciado com pagamento à frente para os seus papéis.") + (prov.length ? NOTA_IR : "");

    // seus papéis, por tipo (5 primeiros de cada, por valor)
    $("cart-pos").innerHTML = ["acao", "fii", "bdr", "etf", "td", "deb"].map(function (t) {
      var ls = linhas.filter(function (l) { return l.a.t === t; });
      if (!ls.length) return "";
      var vt = ls.reduce(function (s, l) { return s + l.v; }, 0), rt = ls.reduce(function (s, l) { return s + (l.a.r12 || 0) * l.x.q; }, 0);
      var gd = 0, gb = 0, gn = 0;
      ls.forEach(function (l) { if (l.dv != null) { gd += l.dv; gb += l.a.pa * l.x.q; gn++; } else gb += l.v; });
      var gTxt = gn ? ' · <span class="' + classeDia(gd) + '">' + setaDia(gd) + ' ' + fRs(gd) + ' (' + fPs(gb ? gd / gb * 100 : 0) + ') no dia</span>' : "";
      return '<h3 class="cart-tipo"><span class="cart-bola" style="background:' + COR_TIPO[t] + '"></span>' + (t === "fii" ? (comOutros ? "FIIs, Fiagros e FI-Infra" : "FIIs (fundos imobiliários)") : NOME_TIPO[t]) +
        ' <span class="sm">' + fR(vt) + ' · ' + fN(total ? vt / total * 100 : null, 1) + '% da carteira' + (t === "td" ? " · valor de venda de hoje" : t === "deb" ? " · pelo preço indicativo da ANBIMA" : ' · DY ' + (vt ? fN(rt / vt * 100, 1) : "–") + '% · renda 12m ' + fR(rt)) + gTxt + '</span></h3>' +
        tabela(["Papel", "Preço", "Dia", "Quantidade", "Valor", "% da carteira", "DY 12m", "Renda 12m", ""], ls.map(function (l) {
          var cDia = "–";
          if (l.dv != null) {
            var pp = (l.a.p + (l.a.px || 0)) / l.a.pa * 100 - 100;
            cDia = '<span class="' + classeDia(pp) + ' cart-dia-c"' + (l.a.px ? ' title="Inclui R$ ' + fN(l.a.px, 4) + ' de provento por cota que ficou ex no dia"' : "") + '>' + setaDia(pp) + " " + fPs(pp) + '</span>' +
              '<br><span class="sm">' + fRs(l.dv) + '</span>' + (l.a.px ? '<br><span class="sm">c/ provento</span>' : "");
          }
          return '<tr><td><a href="' + l.a.u + '"><strong>' + l.x.tk + '</strong></a><br><span class="sm">' + esc(l.a.n) + '</span></td>' +
            '<td>' + fR(l.a.p) + '</td><td class="nw">' + cDia + '</td>' +
            '<td><input class="cart-qtd" data-tk="' + l.x.tk + '" type="number" min="0" step="any" value="' + l.x.q + '" aria-label="Quantidade de ' + l.x.tk + '"></td><td>' + fR(l.v) + '</td><td>' + fN(total ? l.v / total * 100 : null, 1) + '%</td>' +
            '<td>' + (l.a.dy == null ? "–" : fN(l.a.dy, 1) + "%") + '</td><td>' + fR((l.a.r12 || 0) * l.x.q) + '</td>' +
            '<td><button type="button" class="cart-tirar" data-tk="' + l.x.tk + '" aria-label="Tirar ' + l.x.tk + ' da carteira">✕</button></td></tr>';
        }), "pos-" + t, 5, "");
    }).join("") + (fora.length ? '<p class="sm">Sem cotação hoje (guardados na carteira mesmo assim): ' + fora.join(", ") + '.</p>' : "");

    // por setor (filtro de tipo; 5 primeiros)
    var gs = {}, base = 0;
    ["acao", "fii", "bdr", "etf", "td", "deb"].forEach(function (t) {
      if (filtro.setor !== "todos" && filtro.setor !== t) return;
      Object.keys(setores[t]).forEach(function (s) {
        var k = filtro.setor === "todos" && t !== "acao" ? NOME1[t][0] + " · " + s : s;
        gs[k] = (gs[k] || 0) + setores[t][s]; base += setores[t][s];
      });
    });
    var st = Object.keys(gs).map(function (k) { return [k, gs[k]]; }).sort(function (p, q) { return q[1] - p[1]; });
    var rs = limita("setor", st.map(function (s) {
      var pc = base ? s[1] / base * 100 : 0;
      return '<div class="cart-barra"><div class="cart-barra-rot"><span>' + esc(s[0]) + '</span><span>' + fN(pc, 1) + '% · ' + fC(s[1]) + '</span></div>' +
        '<div class="cart-barra-fundo"><div style="width:' + pc.toFixed(1) + '%"></div></div></div>';
    }), 5);
    $("cart-setor").innerHTML = st.length ? rs.html + rs.btn : '<p class="sm">Nenhum papel deste tipo na carteira.</p>';

    // fatos relevantes e documentos (tipo de investimento + tipo de documento; 5 primeiros)
    var docsT = docs.filter(function (d) { return filtro.docs === "todos" || d.t === filtro.docs; });
    var cats = {}; docsT.forEach(function (d) { cats[d.c] = (cats[d.c] || 0) + 1; });
    if (filtro.cat && !cats[filtro.cat]) filtro.cat = "";
    $("cart-doc-cat").innerHTML = '<option value="">Todos (' + docsT.length + ')</option>' + Object.keys(CAT).filter(function (c) { return cats[c]; })
      .map(function (c) { return '<option value="' + c + '"' + (c === filtro.cat ? " selected" : "") + '>' + CAT[c] + ' (' + cats[c] + ')</option>'; }).join("");
    var ds = docsT.filter(function (d) { return !filtro.cat || d.c === filtro.cat; }).sort(function (p, q) { return q.d.localeCompare(p.d); });
    lista("cart-docs", ds.map(function (d) {
      return '<li><span class="dt">' + fD(d.d) + '</span><a href="' + d.u + '"><strong>' + d.tk + '</strong></a><span class="tag ' + (TAG[d.c] || "cm") + '">' +
        esc(CAT[d.c] || "Documento").toUpperCase() + '</span><a class="tit" href="' + esc(d.l) + '" rel="nofollow noopener" target="_blank">' + esc(d.tit) + '</a></li>';
    }), "Nenhum documento recente com esse filtro.");

    // notícias (tipo; 5 primeiras) e atalhos para buscar mais no Google Notícias
    var ns = nts.filter(function (n) { return filtro.nt === "todos" || n.t === filtro.nt; }).sort(function (p, q) { return q.d.localeCompare(p.d); });
    lista("cart-nt", ns.map(function (n) {
      return '<li><span class="dt">' + fD(n.d) + '</span><a href="' + n.u + '"><strong>' + n.tk + '</strong></a>' + (n.f ? '<span class="sm">' + esc(n.f) + '</span>' : "") +
        '<a class="tit" href="' + esc(n.l) + '" rel="nofollow noopener" target="_blank">' + esc(n.tit) + '</a></li>';
    }), "Sem notícias recentes com esse filtro.");
    var lb = linhas.filter(function (l) { return filtro.nt === "todos" || l.a.t === filtro.nt; });
    $("cart-nt-busca").innerHTML = lb.length ? "Buscar mais no Google Notícias: " + lb.map(function (l) {
      return '<a href="https://news.google.com/search?q=%22' + l.x.tk + '%22&hl=pt-BR&gl=BR&ceid=BR:pt-419" rel="nofollow noopener" target="_blank">' + l.x.tk + '</a>';
    }).join(" · ") : "";
  }

  // ---------------------------------------------------------------- eventos
  document.addEventListener("click", function (e) {
    var b = e.target.closest(".cart-mais");
    if (b) { aberto[b.dataset.lista] = !aberto[b.dataset.lista]; desenhar(); return; }
    var s = e.target.closest(".cart-seg button");
    if (s) {
      var g = s.closest(".cart-seg");
      g.querySelectorAll("button").forEach(function (x) { x.classList.toggle("on", x === s); });
      filtro[g.dataset.grupo] = s.dataset.v; aberto[g.dataset.grupo] = aberto["cart-" + g.dataset.grupo] = false; desenhar();
    }
  });
  on("cart-ir-editar", "click", function () { $("cart-montar-det").open = true; });
  on("cart-doc-cat", "change", function (e) { filtro.cat = e.target.value; aberto["cart-docs"] = false; desenhar(); });
  on("cart-form", "submit", function (e) {
    e.preventDefault();
    var tk = $("cart-tk").value, q = numero($("cart-q").value);
    var erro = por(tk, q); msg(erro);
    if (!erro) { gravar(); desenhar(); $("cart-tk").value = ""; $("cart-q").value = ""; $("cart-tk").focus(); }
  });
  on("cart-pos", "change", function (e) {
    var t = e.target; if (!t.classList.contains("cart-qtd")) return;
    msg(por(t.dataset.tk, numero(t.value))); gravar(); desenhar();
  });
  on("cart-pos", "click", function (e) {
    var t = e.target.closest(".cart-tirar"); if (!t) return;
    por(t.dataset.tk, 0); gravar(); desenhar();
  });
  on("cart-texto", "input", function () { textoEditado = true; });
  on("cart-importar", "click", function () {
    var erros = [], novo = [];
    $("cart-texto").value.split(/\n+/).forEach(function (l) {
      var m = l.trim().match(/^([A-Za-z0-9]{4,12})[\s;,\t]+([\d.,]+)/); if (!m) { if (l.trim()) erros.push(l.trim()); return; }
      var tk = m[1].toUpperCase(), q = numero(m[2]);
      if (DADOS && !DADOS.ativos[tk]) { erros.push(tk); return; }
      if (q > 0) novo.push({ tk: tk, q: q });
    });
    if (!novo.length) { msg("Nenhum papel reconhecido na lista; a carteira continua como estava."); return; }
    cart = novo; textoEditado = false; gravar(); desenhar();
    msg(erros.length ? "Não reconhecidos: " + erros.join(", ") : "Carteira atualizada.");
  });
  on("cart-copiar", "click", function () {
    var t = $("cart-texto").value;
    if (navigator.clipboard) navigator.clipboard.writeText(t).then(function () { msg("Lista copiada."); }, function () { $("cart-texto").select(); });
    else $("cart-texto").select();
  });
  function link() {
    return location.origin + "/carteira/#c=" + cart.map(function (x) { return x.tk + ":" + x.q; }).join(",");
  }
  on("cart-link", "click", function () {
    if (!cart.length) { msg("A carteira está vazia."); return; }
    var u = link();
    if (navigator.share) { navigator.share({ title: "Minha carteira", url: u }).catch(function () {}); return; }
    if (navigator.clipboard) navigator.clipboard.writeText(u).then(function () { msg("Link copiado. Salve nos favoritos ou mande para você mesmo: ao abrir, a carteira volta."); });
    else prompt("Copie o link da sua carteira:", u);
  });
  on("cart-limpar", "click", function () {
    if (!cart.length) return;
    if (!window.confirm("Apagar toda a carteira deste navegador?")) return;
    cart = []; textoEditado = false; gravar(true); desenhar(); msg("Carteira apagada deste navegador.");
  });

  fetch("/dados/carteira.json").then(function (r) { return r.json(); }).then(function (d) {
    DADOS = d;
    $("cart-lista").innerHTML = Object.keys(d.ativos).sort().map(function (tk) { return '<option value="' + tk + '">' + esc(d.ativos[tk].n) + '</option>'; }).join("");
    var h = location.hash.match(/^#c=([A-Za-z0-9:.,]+)/);   // carteira vinda de um link guardado
    if (h) {
      var nova = h[1].split(",").map(function (i) { var z = i.split(":"); return { tk: z[0].toUpperCase(), q: parseFloat(z[1]) }; })
        .filter(function (x) { return x.tk && x.q > 0; });
      if (nova.length) { cart = nova; gravar(); msg("Carteira carregada do link (" + nova.length + " papéis)."); }
      try { history.replaceState(null, "", location.pathname + location.search); } catch (e) {}
    }
    var p = new URLSearchParams(location.search).get("adicionar");  // botão "Adicionar à minha carteira" das páginas de cada papel
    if (p) { $("cart-montar-det").open = true; $("cart-tk").value = p.toUpperCase(); $("cart-q").focus(); }
    else if (cart.length) $("cart-montar-det").open = false;
    desenhar();
  }).catch(function () {
    $("cart-carregando").innerHTML = "<p>Não foi possível carregar as cotações agora. Sua carteira continua guardada (" + cart.length + " papéis): recarregue a página.</p>";
  });
})();
