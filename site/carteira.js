// Minha carteira: tudo acontece no navegador. A carteira fica no localStorage ("carteira-v1") e nada é enviado.
(function () {
  "use strict";
  var CHAVE = "carteira-v1";
  var $ = function (id) { return document.getElementById(id); };
  var DADOS = null;
  var cart = ler();
  var textoEditado = false;   // a pessoa mexeu na caixa de colar: não sobrescrever o que ela digitou

  function ler() {
    try { var v = JSON.parse(localStorage.getItem(CHAVE) || "[]"); return Array.isArray(v) ? v : []; } catch (e) { return []; }
  }
  function gravar() {
    try { localStorage.setItem(CHAVE, JSON.stringify(cart)); } catch (e) { msg("Não foi possível guardar neste navegador (modo anônimo?). A carteira vale só enquanto a página estiver aberta."); }
  }
  function msg(t) { $("cart-msg").textContent = t || ""; }
  var fN = function (v, c) { return (v == null || isNaN(v)) ? "–" : v.toLocaleString("pt-BR", { minimumFractionDigits: c, maximumFractionDigits: c }); };
  var fR = function (v) { return v == null ? "–" : "R$ " + fN(v, 2); };
  var fD = function (d) { return d ? d.slice(8, 10) + "/" + d.slice(5, 7) + "/" + d.slice(0, 4) : "a definir"; };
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

  function desenhar() {
    var tem = cart.length > 0 && DADOS;
    $("cart-saida").hidden = !tem; $("cart-vazia").hidden = !!tem;
    if (!textoEditado) $("cart-texto").value = cart.map(function (x) { return x.tk + " " + String(x.q).replace(".", ","); }).join("\n");
    if (!tem) return;
    var A = DADOS.ativos, total = 0, renda = 0, linhas = [], setores = {}, prov = [], docs = [], fora = [];
    cart.forEach(function (x) {
      var a = A[x.tk]; if (!a) { fora.push(x.tk); return; }
      var v = a.p * x.q; total += v; renda += (a.r12 || 0) * x.q;
      var s = a.t === "fii" ? "FII · " + (a.s || "outros") : a.t === "bdr" ? "BDR · " + (a.s || "exterior") : (a.s || "Outros");
      setores[s] = (setores[s] || 0) + v;
      (a.pv || []).forEach(function (p) {
        if ((p[1] && p[1] >= hoje) || p[0] >= hoje) prov.push({ tk: x.tk, u: a.u, com: p[0], pag: p[1], v: p[2], tipo: p[3], rec: p[2] * x.q });
      });
      (a.d || []).forEach(function (d) { docs.push({ tk: x.tk, u: a.u, d: d[0], c: d[1], t: d[2], l: d[3] }); });
      linhas.push({ x: x, a: a, v: v });
    });
    linhas.sort(function (p, q) { return q.v - p.v; });
    // separado por tipo: ações, FIIs e BDRs, cada um com a sua tabela e o seu subtotal
    var TIPOS = [["acao", "Ações"], ["fii", "FIIs (fundos imobiliários)"], ["bdr", "BDRs"]];
    $("cart-pos").innerHTML = TIPOS.map(function (T) {
      var ls = linhas.filter(function (l) { return l.a.t === T[0]; });
      if (!ls.length) return "";
      var vt = ls.reduce(function (s, l) { return s + l.v; }, 0), rt = ls.reduce(function (s, l) { return s + (l.a.r12 || 0) * l.x.q; }, 0);
      return '<h3 class="cart-tipo">' + T[1] + ' <span class="sm">' + fR(vt) + ' · ' + fN(total ? vt / total * 100 : null, 1) + '% da carteira · DY ' +
        (vt ? fN(rt / vt * 100, 1) : "–") + '% · renda 12m ' + fR(rt) + '</span></h3>' +
        '<div class="tw"><table class="tb"><thead><tr><th>Papel</th><th>Quantidade</th><th>Preço</th><th>Valor</th><th>% da carteira</th><th>DY 12m</th><th>Renda 12m</th><th></th></tr></thead><tbody>' +
        ls.map(function (l) {
          return '<tr><td><a href="' + l.a.u + '"><strong>' + l.x.tk + '</strong></a><br><span class="sm">' + esc(l.a.n) + '</span></td>' +
            '<td><input class="cart-qtd" data-tk="' + l.x.tk + '" type="number" min="0" step="any" value="' + l.x.q + '" aria-label="Quantidade de ' + l.x.tk + '"></td>' +
            '<td>' + fR(l.a.p) + '</td><td>' + fR(l.v) + '</td><td>' + fN(total ? l.v / total * 100 : null, 1) + '%</td>' +
            '<td>' + (l.a.dy == null ? "–" : fN(l.a.dy, 1) + "%") + '</td><td>' + fR((l.a.r12 || 0) * l.x.q) + '</td>' +
            '<td><button type="button" class="cart-tirar" data-tk="' + l.x.tk + '" aria-label="Tirar ' + l.x.tk + ' da carteira">✕</button></td></tr>';
        }).join("") + '</tbody></table></div>';
    }).join("");
    if (fora.length) $("cart-pos").innerHTML += '<p class="sm">Sem cotação hoje (guardados na carteira mesmo assim): ' + fora.join(", ") + '.</p>';
    prov.sort(function (p, q) { return (p.pag || p.com).localeCompare(q.pag || q.com); });
    var aReceber = prov.filter(function (p) { return p.pag && p.pag >= hoje; }).reduce(function (s, p) { return s + p.rec; }, 0);
    var prox = prov.filter(function (p) { return p.pag && p.pag >= hoje; })[0];
    $("cart-prov").innerHTML = prov.length ? prov.map(function (p) {
      return '<tr><td><a href="' + p.u + '">' + p.tk + '</a></td><td>' + esc(p.tipo) + '</td><td>' + fD(p.com) + (p.com >= hoje ? ' <span class="tag av">à frente</span>' : '') +
        '</td><td>' + fD(p.pag) + '</td><td>R$ ' + fN(p.v, 4) + '</td><td><strong>' + fR(p.rec) + '</strong></td></tr>';
    }).join("") : '<tr><td colspan="6">Nenhum provento anunciado com pagamento à frente para os seus papéis.</td></tr>';
    var ind = function (rot, val) { return '<div class="ind"><p>' + rot + '</p><strong>' + val + '</strong></div>'; };
    $("cart-resumo").innerHTML = ind("Valor da carteira", fR(total)) + ind("Renda em 12 meses", fR(renda)) +
      ind("Dividend yield da carteira", total ? fN(renda / total * 100, 2) + "%" : "–") + ind("A receber (já anunciado)", fR(aReceber)) +
      ind("Próximo pagamento", prox ? fD(prox.pag) + " · " + prox.tk : "–") + ind("Papéis", String(linhas.length));
    var st = Object.keys(setores).map(function (k) { return [k, setores[k]]; }).sort(function (p, q) { return q[1] - p[1]; });
    $("cart-setor").innerHTML = st.map(function (s) {
      var pc = total ? s[1] / total * 100 : 0;
      return '<div class="cart-barra"><div class="cart-barra-rot"><span>' + esc(s[0]) + '</span><span>' + fN(pc, 1) + '%</span></div>' +
        '<div class="cart-barra-fundo"><div style="width:' + pc.toFixed(1) + '%"></div></div></div>';
    }).join("");
    docs.sort(function (p, q) { return q.d.localeCompare(p.d); });
    var tag = { fr: "FATO RELEVANTE", cm: "COMUNICADO", av: "AVISO", rl: "RELATÓRIO", as: "ASSEMBLEIA" };
    $("cart-docs").innerHTML = docs.length ? docs.slice(0, 25).map(function (d) {
      return '<li><span class="dt">' + fD(d.d) + '</span><a href="' + d.u + '"><strong>' + d.tk + '</strong></a><span class="tag ' + (d.c === "fr" ? "fr" : d.c === "av" ? "av" : "cm") + '">' +
        (tag[d.c] || "DOCUMENTO") + '</span><a class="tit" href="' + esc(d.l) + '" rel="nofollow noopener" target="_blank">' + esc(d.t) + '</a></li>';
    }).join("") : '<li>Nenhum documento novo dos seus papéis nos últimos dias.</li>';
  }

  $("cart-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var tk = $("cart-tk").value, q = numero($("cart-q").value);
    var erro = por(tk, q); msg(erro);
    if (!erro) { gravar(); desenhar(); $("cart-tk").value = ""; $("cart-q").value = ""; $("cart-tk").focus(); }
  });
  $("cart-pos").addEventListener("change", function (e) {
    var t = e.target; if (!t.classList.contains("cart-qtd")) return;
    msg(por(t.dataset.tk, numero(t.value))); gravar(); desenhar();
  });
  $("cart-pos").addEventListener("click", function (e) {
    var t = e.target.closest(".cart-tirar"); if (!t) return;
    por(t.dataset.tk, 0); gravar(); desenhar();
  });
  $("cart-texto").addEventListener("input", function () { textoEditado = true; });
  $("cart-importar").addEventListener("click", function () {
    var erros = [], novo = [];
    $("cart-texto").value.split(/\n+/).forEach(function (l) {
      var m = l.trim().match(/^([A-Za-z0-9]{4,8})[\s;,\t]+([\d.,]+)/); if (!m) { if (l.trim()) erros.push(l.trim()); return; }
      var tk = m[1].toUpperCase(), q = numero(m[2]);
      if (DADOS && !DADOS.ativos[tk]) { erros.push(tk); return; }
      if (q > 0) novo.push({ tk: tk, q: q });
    });
    if (!novo.length) { msg("Nenhum papel reconhecido na lista; a carteira continua como estava."); return; }
    cart = novo; textoEditado = false; gravar(); desenhar();
    msg(erros.length ? "Não reconhecidos: " + erros.join(", ") : "Carteira atualizada.");
  });
  $("cart-copiar").addEventListener("click", function () {
    var t = $("cart-texto").value;
    if (navigator.clipboard) navigator.clipboard.writeText(t).then(function () { msg("Lista copiada."); }, function () { $("cart-texto").select(); });
    else $("cart-texto").select();
  });
  function link() {
    return location.origin + "/carteira/#c=" + cart.map(function (x) { return x.tk + ":" + x.q; }).join(",");
  }
  $("cart-link").addEventListener("click", function () {
    if (!cart.length) { msg("A carteira está vazia."); return; }
    var u = link();
    if (navigator.share) { navigator.share({ title: "Minha carteira", url: u }).catch(function () {}); return; }
    if (navigator.clipboard) navigator.clipboard.writeText(u).then(function () { msg("Link copiado. Salve nos favoritos ou mande para você mesmo: ao abrir, a carteira volta."); });
    else prompt("Copie o link da sua carteira:", u);
  });
  $("cart-limpar").addEventListener("click", function () {
    if (!cart.length) return;
    if (!window.confirm("Apagar toda a carteira deste navegador?")) return;
    cart = []; textoEditado = false; gravar(); desenhar(); msg("Carteira apagada deste navegador.");
  });

  fetch("/dados/carteira.json").then(function (r) { return r.json(); }).then(function (d) {
    DADOS = d;
    var ops = Object.keys(d.ativos).sort().map(function (tk) { return '<option value="' + tk + '">' + esc(d.ativos[tk].n) + '</option>'; });
    $("cart-lista").innerHTML = ops.join("");
    var h = location.hash.match(/^#c=([A-Za-z0-9:.,]+)/);   // carteira vinda de um link guardado
    if (h) {
      var nova = h[1].split(",").map(function (i) { var z = i.split(":"); return { tk: z[0].toUpperCase(), q: parseFloat(z[1]) }; })
        .filter(function (x) { return x.tk && x.q > 0; });
      if (nova.length) { cart = nova; gravar(); msg("Carteira carregada do link (" + nova.length + " papéis)."); }
      try { history.replaceState(null, "", location.pathname + location.search); } catch (e) {}
    }
    var p = new URLSearchParams(location.search).get("adicionar");  // botão "Adicionar à minha carteira" das páginas de cada papel
    if (p) { $("cart-tk").value = p.toUpperCase(); $("cart-q").focus(); }
    desenhar();
  }).catch(function () { msg("Não foi possível carregar os dados. Recarregue a página."); });
})();
