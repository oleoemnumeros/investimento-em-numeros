// Simulador de renda fixa (Tesouro Direto × CDB × LCI/LCA × poupança). Tudo no navegador; premissas na página.
(function () {
  "use strict";
  var raiz = document.getElementById("sim");
  if (!raiz) return;
  var C = JSON.parse(raiz.getAttribute("data-cfg"));
  var $ = function (id) { return document.getElementById(id); };
  function num(t) { t = String(t || "").trim(); if (/^\d{1,3}(\.\d{3})+(,\d+)?$/.test(t)) t = t.replace(/\./g, ""); return parseFloat(t.replace(",", ".")); }
  function fN(v, c) { return v.toLocaleString("pt-BR", { minimumFractionDigits: c, maximumFractionDigits: c }); }
  function fR(v) { return "R$ " + fN(v, 2); }
  if (C.cdi != null) $("s-cdi").value = fN(C.cdi, 2);
  if (C.ipca != null) $("s-ipca").value = fN(C.ipca, 2);
  function aliq(dias) { return dias <= 180 ? 0.225 : dias <= 360 ? 0.20 : dias <= 720 ? 0.175 : 0.15; }
  function perto(lista, anos) {   // título com vencimento mais perto do prazo
    if (!lista || !lista.length) return null;
    var alvo = new Date(C.hoje + "T12:00:00"); alvo.setDate(alvo.getDate() + Math.round(anos * 365.25));
    return lista.slice().sort(function (a, b) { return Math.abs(new Date(a.v) - alvo) - Math.abs(new Date(b.v) - alvo); })[0];
  }
  // capitaliza mês a mês; custódia de 0,20% a.a. sobre o saldo acima da isenção
  function cresce(V, taxa, anos, custodia, isencao) {
    var meses = Math.max(1, Math.round(anos * 12)), s = V, cust = 0, fm = Math.pow(1 + taxa, 1 / 12);
    for (var i = 0; i < meses; i++) { s *= fm; if (custodia) cust += Math.max(0, s - (isencao || 0)) * 0.002 / 12; }
    return { bruto: s, cust: cust };
  }
  function calcula() {
    var V = num($("s-valor").value), A = num($("s-anos").value), cdi = num($("s-cdi").value) / 100, ipca = num($("s-ipca").value) / 100;
    var pcdb = num($("s-cdb").value) / 100, plci = num($("s-lci").value) / 100;
    if (!(V > 0) || !(A > 0) || isNaN(cdi)) return;
    var dias = A * 365.25, al = aliq(dias), linhas = [], nota = [];
    function add(nome, taxa, ir, custodia, isencao, extra) {
      var r = cresce(V, taxa, A, custodia, isencao), ganho = r.bruto - V - r.cust, imp = ir ? Math.max(0, ganho) * al : 0, liq = r.bruto - r.cust - imp;
      linhas.push({ n: nome, x: extra || "", b: r.bruto, ir: imp, c: r.cust, l: liq, aa: Math.pow(liq / V, 1 / A) - 1 });
    }
    var s = perto(C.sel, A);
    add("Tesouro Selic" + (s ? " " + s.v.slice(0, 4) : ""), (1 + cdi) * (1 + (s ? s.tx : 0) / 100) - 1, true, true, 10000, "Selic + " + fN(s ? s.tx : 0, 2) + "%");
    var p = perto(C.pre, A);
    if (p) add(p.n, p.tx / 100, true, true, 0, fN(p.tx, 2) + "% ao ano");
    var ip = perto(C.ipcap, A);
    if (ip && !isNaN(ipca)) add(ip.n, (1 + ipca) * (1 + ip.tx / 100) - 1, true, true, 0, "IPCA + " + fN(ip.tx, 2) + "%");
    add("CDB", cdi * pcdb, true, false, 0, fN(pcdb * 100, 0) + "% do CDI");
    add("LCI / LCA", cdi * plci, false, false, 0, fN(plci * 100, 0) + "% do CDI, isenta de IR");
    var trm = Math.pow(1 + (C.tr || 0) / 100, 1 / 12) - 1;
    var pm = cdi * 100 > 8.5 ? 0.005 : Math.pow(1 + cdi * 0.7, 1 / 12) - 1;   // regra da poupança (Selic acima ou abaixo de 8,5%)
    var poup = Math.pow((1 + pm) * (1 + trm), 12) - 1;
    add("Poupança", poup, false, false, 0, cdi * 100 > 8.5 ? "0,5% ao mês + TR" : "70% da Selic + TR");
    linhas.sort(function (a, b) { return b.l - a.l; });
    $("s-tab").querySelector("tbody").innerHTML = linhas.map(function (r, i) {
      return '<tr' + (i === 0 ? ' class="hl"' : "") + '><td class="nm"><strong>' + r.n + '</strong><br><span class="sm">' + r.x + '</span></td><td>' + fR(r.b) +
        '</td><td>' + (r.ir ? "−" + fR(r.ir) : "isento") + '</td><td>' + (r.c ? "−" + fR(r.c) : "–") + '</td><td><strong>' + fR(r.l) + '</strong></td><td>' + fN(r.aa * 100, 2) + '%</td></tr>';
    }).join("");
    $("s-nota").textContent = "Prazo de " + fN(A, A % 1 ? 1 : 0) + (A === 1 ? " ano" : " anos") + ": IR de " + fN(al * 100, 1) + "% sobre o ganho. " +
      (p ? "Prefixado e IPCA+: títulos com vencimento mais perto do prazo, pela taxa de compra de hoje." : "");
  }
  ["s-valor", "s-anos", "s-cdi", "s-ipca", "s-cdb", "s-lci"].forEach(function (id) { $(id).addEventListener("input", calcula); });
  calcula();
})();
