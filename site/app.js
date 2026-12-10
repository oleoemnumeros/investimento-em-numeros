(function(){
  // menu no celular: rola até a seção atual
  var navA=document.querySelector(".topo nav [aria-current]");if(navA&&navA.parentNode.scrollWidth>navA.parentNode.clientWidth){navA.parentNode.scrollLeft=navA.offsetLeft-navA.parentNode.offsetLeft-16}
  // período do gráfico
  document.querySelectorAll('[data-per]').forEach(function(b){b.addEventListener('click',function(){
    var cd=b.closest('.cd');cd.querySelectorAll('[data-per]').forEach(function(x){x.classList.toggle('on',x===b)});
    cd.querySelectorAll('[data-per-graf]').forEach(function(g){g.hidden=g.getAttribute('data-per-graf')!==b.getAttribute('data-per')});
  })});
  // documentos: 5 mais recentes do filtro escolhido; "Ver mais" abre o resto
  function docs(cd,f,tudo){
    var n=0;cd.querySelectorAll('.docs li').forEach(function(li){
      var ok=!f||li.getAttribute('data-cat')===f;li.hidden=!ok||(!tudo&&n>=5);if(ok)n++});
    var m=cd.querySelector('[data-mais]');if(m)m.hidden=tudo||n<=5;
  }
  document.querySelectorAll('[data-filtro]').forEach(function(b){b.addEventListener('click',function(){
    var cd=b.closest('.cd');cd.querySelectorAll('[data-filtro]').forEach(function(x){x.classList.toggle('on',x===b)});
    docs(cd,b.getAttribute('data-filtro'),false);
  })});
  document.querySelectorAll('[data-mais]').forEach(function(b){b.addEventListener('click',function(){
    var cd=b.closest('.cd'),on=cd.querySelector('[data-filtro].on');docs(cd,on?on.getAttribute('data-filtro'):'',true)})});
  // barras: toque mostra o valor
  document.querySelectorAll('[data-dica]').forEach(function(p){var cd=p.closest('.cd');
    cd.querySelectorAll('svg.graf rect').forEach(function(r){r.style.cursor='pointer';r.addEventListener('click',function(){
      cd.querySelectorAll('svg.graf rect.sel').forEach(function(x){x.classList.remove('sel')});r.classList.add('sel');
      var t=r.querySelector('title');p.textContent=t?t.textContent:''})})});
  // calculadoras (Bazin e Graham): recalcula a cada número digitado
  function numBR(t){t=(t||'').trim().replace(/\s/g,'');if(!t)return null;if(t.indexOf(',')>=0)t=t.replace(/\./g,'').replace(',','.');var v=parseFloat(t);return isNaN(v)?null:v}
  function brl(v){return 'R$ '+v.toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2})}
  document.querySelectorAll('[data-calc]').forEach(function(c){
    var preco=parseFloat(c.getAttribute('data-preco')),tipo=c.getAttribute('data-calc');
    var get=function(k){var i=c.querySelector('[data-c="'+k+'"]');return i?numBR(i.value):null};
    function calc(){
      var v=null;
      var pc=get('preco');if(pc!==null)preco=pc;   // na /calculadoras/ o preço também é um campo
      if(tipo==='bazin'){var d=get('d'),t=get('t');if(d!==null&&t)v=d/(t/100)}
      else{var l=get('l'),p=get('p'),f=get('f');if(l>0&&p>0&&f>0)v=Math.sqrt(f*l*p)}
      var rv=c.querySelector('[data-r="v"]'),rm=c.querySelector('[data-r="m"]');
      if(v===null||!isFinite(v)){rv.textContent=tipo==='graham'?'não se aplica (LPA ou VPA ≤ 0)':'–';rm.textContent='–';rm.className='';return}
      if(!(preco>0)){rv.textContent=brl(v);rm.textContent='–';rm.className='';return}
      var m=(v/preco-1)*100;rv.textContent=brl(v);
      rm.textContent=(m>0?'+':m<0?'−':'')+Math.abs(m).toLocaleString('pt-BR',{minimumFractionDigits:1,maximumFractionDigits:1})+'%';
      rm.className=m>0?'up':m<0?'dn':'';
    }
    c.querySelectorAll('input').forEach(function(i){i.addEventListener('input',calc)});calc();
  });
  // /calculadoras/: o código da ação preenche preço, dividendos, LPA e VPA (campos com data-k = posição no calc.json)
  var csel=document.getElementById('calc-sel');
  if(csel){var ctk=document.getElementById('calc-tk'),cnm=document.getElementById('calc-nome'),cdados=null;
    var cfmt=function(v,c){return v===null||v===undefined?'':v.toLocaleString('pt-BR',{minimumFractionDigits:c,maximumFractionDigits:c,useGrouping:false})};
    var caplica=function(){var t=(ctk.value||'').trim().toUpperCase(),x=cdados&&cdados[t];
      if(!x){if(t.length>=5)cnm.textContent='Código não encontrado entre as ações com números para as fórmulas.';return}
      document.querySelectorAll('[data-calc] input[data-k]').forEach(function(i){var k=+i.getAttribute('data-k');i.value=cfmt(x[k],k===1?4:2);i.dispatchEvent(new Event('input'))});
      cnm.textContent=t+': '+x[5]+(x[4]?' (números por unit)':'')+(x[1]===null?' · sem 5 anos de proventos para Bazin':'')+(x[2]===null||x[3]===null?' · sem LPA ou VPA para Graham':'')};
    ctk.addEventListener('input',function(){if(cdados){caplica();return}
      fetch(csel.getAttribute('data-indice')).then(function(r){return r.json()}).then(function(d){cdados=d;caplica()})});}
  // botão "Compartilhar" nas páginas de cada papel: menu do celular (WhatsApp, Telegram...) ou, no computador, WhatsApp e copiar link
  document.querySelectorAll('.acoes-btn').forEach(function(cx){
    var b=document.createElement('button');b.type='button';b.className='btn sec-c';b.textContent='Compartilhar';
    var m=document.createElement('p');m.className='sm cart-rapida-m';m.setAttribute('aria-live','polite');
    cx.appendChild(b);cx.appendChild(m);
    var url=location.origin+location.pathname,tit=document.title.replace(/\s*\|\s*Investimento em Números\s*$/,'');
    b.addEventListener('click',function(){
      if(navigator.share){navigator.share({title:tit,text:tit,url:url}).catch(function(){});return}
      var w='https://wa.me/?text='+encodeURIComponent(tit+' '+url);
      m.innerHTML='<a href="'+w+'" target="_blank" rel="noopener">Enviar no WhatsApp</a> · <a href="#" data-copia>Copiar link</a>';
      m.querySelector('[data-copia]').addEventListener('click',function(e){e.preventDefault();
        var ok=function(){m.textContent='Link copiado.'};
        if(navigator.clipboard)navigator.clipboard.writeText(url).then(ok,function(){prompt('Copie o link:',url)});else prompt('Copie o link:',url)});
    });
  });
  // histórico das ações: Anual | Trimestral
  document.querySelectorAll('[data-hist]').forEach(function(b){b.addEventListener('click',function(){
    var cd=b.closest('.cd'),m=b.getAttribute('data-hist');
    cd.querySelectorAll('[data-hist]').forEach(function(x){x.classList.toggle('on',x===b)});
    cd.querySelectorAll('[data-hist-g],[data-hist-txt]').forEach(function(x){x.hidden=(x.getAttribute('data-hist-g')||x.getAttribute('data-hist-txt'))!==m});
    var d=cd.querySelector('[data-dica]');if(d)d.textContent=''})});
  // tabelas longas, no site inteiro: mostra as 6 primeiras linhas e um botão para ver o resto (até 8 linhas mostra tudo).
  // Linhas destacadas (.hl, .tot) ficam sempre visíveis; com uma linha .atm (grade de opções), mostra a janela em volta dela.
  // Sem JavaScript, a tabela aparece inteira. Tabelas com data-sem-limite ficam como estão.
  function encolhe(t){
    if(!t||t.hasAttribute('data-sem-limite')||!t.tBodies[0])return;
    var rs=[].slice.call(t.tBodies[0].rows),cx=t.closest('.tw')||t,ant=cx.nextElementSibling;
    if(ant&&ant.classList&&ant.classList.contains('tab-mais'))ant.parentNode.removeChild(ant);
    if(rs.length<=8){rs.forEach(function(r){r.hidden=false});return}
    var ini=0;for(var i=0;i<rs.length;i++)if(rs[i].classList.contains('atm')){ini=Math.max(0,Math.min(i-3,rs.length-6));break}
    rs.forEach(function(r,i){r.hidden=(i<ini||i>=ini+6)&&!r.classList.contains('hl')&&!r.classList.contains('tot')});
    var b=document.createElement('button');b.type='button';b.className='btn on mais tab-mais';
    b.textContent='Ver todas as '+rs.length+' linhas';
    b.addEventListener('click',function(){rs.forEach(function(r){r.hidden=false});b.parentNode.removeChild(b)});
    cx.parentNode.insertBefore(b,cx.nextSibling);
  }
  window.encolheTabela=encolhe;
  document.querySelectorAll('table.tb').forEach(encolhe);
  document.querySelectorAll('[data-mais-tab]').forEach(function(b){b.hidden=true});
  // botão "+ Minha carteira" das páginas de cada papel: pede a quantidade e grava na mesma carteira da página /carteira/
  // (chave "carteira-v1" + cópia de segurança; nunca mudar a chave, senão a pessoa perde a carteira)
  var CK='carteira-v1';
  function lerCart(){var v=[];try{v=JSON.parse(localStorage.getItem(CK)||'[]')}catch(e){v=[]}
    if(!Array.isArray(v)||!v.length){try{var c=JSON.parse(localStorage.getItem(CK+'-copia')||'[]');if(Array.isArray(c)&&c.length)v=c}catch(e){}}
    return Array.isArray(v)?v.filter(function(x){return x&&x.tk&&x.q>0}):[]}
  function gravaCart(c){try{localStorage.setItem(CK,JSON.stringify(c));if(c.length)localStorage.setItem(CK+'-copia',JSON.stringify(c));else localStorage.removeItem(CK+'-copia');return true}catch(e){return false}}
  function numQ(t){t=String(t||'').trim();if(/^\d{1,3}(\.\d{3})+$/.test(t))t=t.replace(/\./g,'');return parseFloat(t.replace(',','.'))}
  function fQ(q){return q.toLocaleString('pt-BR',{maximumFractionDigits:4})}
  document.querySelectorAll('[data-carteira]').forEach(function(b){
    var tk=b.getAttribute('data-carteira').toUpperCase(),caixa=b.parentNode;
    var form=document.createElement('form');form.className='cart-rapida';form.hidden=true;
    form.innerHTML='<label>Quantidade de '+tk+' <input type="text" inputmode="decimal" autocomplete="off" required></label>'+
      '<div class="cart-rapida-b"><button type="submit" class="btn">Adicionar</button><button type="button" class="btn sec" data-a="tirar" hidden>Tirar da carteira</button><button type="button" class="lnk" data-a="cancelar">Cancelar</button></div><p class="sm cart-rapida-m" aria-live="polite"></p>';
    var ver=document.createElement('a');ver.href='/carteira/';ver.className='sm cart-ver';ver.textContent='Ver minha carteira →';ver.hidden=true;
    caixa.appendChild(form);caixa.appendChild(ver);
    var inp=form.querySelector('input'),ok=form.querySelector('[type=submit]'),tirar=form.querySelector('[data-a=tirar]'),m=form.querySelector('.cart-rapida-m');
    function item(){var c=lerCart();for(var i=0;i<c.length;i++)if(c[i].tk===tk)return c[i];return null}
    function pinta(){var it=item();b.classList.toggle('on',!!it);b.textContent=it?'✓ Na carteira ('+fQ(it.q)+')':'+ Minha carteira';ver.hidden=!it;b.hidden=false;form.hidden=true}
    function abre(){var it=item();inp.value=it?fQ(it.q):'';ok.textContent=it?'Salvar':'Adicionar';tirar.hidden=!it;m.textContent='';b.hidden=true;ver.hidden=true;form.hidden=false;inp.focus()}
    b.addEventListener('click',abre);
    form.querySelector('[data-a=cancelar]').addEventListener('click',pinta);
    tirar.addEventListener('click',function(){var c=lerCart().filter(function(x){return x.tk!==tk});if(gravaCart(c))pinta();else m.textContent='Não foi possível guardar neste navegador.'});
    form.addEventListener('submit',function(ev){ev.preventDefault();var q=numQ(inp.value);
      if(!(q>0)){m.textContent='Digite a quantidade (ex.: 100).';inp.focus();return}
      var c=lerCart(),achou=false;c.forEach(function(x){if(x.tk===tk){x.q=q;achou=true}});if(!achou)c.push({tk:tk,q:q});
      if(gravaCart(c))pinta();else m.textContent='Não foi possível guardar neste navegador (modo anônimo?).'});
    pinta();
  });
  // busca (a do topo e a caixa grande da página)
  var idx=null;
  function norm(t){return (t||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase()}
  document.querySelectorAll('input[data-indice]').forEach(function(inp){
    var res=document.getElementById(inp.getAttribute('data-res')||'busca-res');
    inp.addEventListener('input',function(){
      var q=norm(inp.value.trim());if(!q){res.innerHTML='';return}
      function mostra(){var r=idx.filter(function(x){return norm(x[0]).indexOf(q)>=0||norm(x[1]).indexOf(q)>=0});
        var so=inp.hasAttribute('data-so-acoes');if(so)r=r.filter(function(x){return x[1]!=='acionista'});
        function peso(x){return (x[1]==='acionista'?2:0)+(norm(x[0]).indexOf(q)===0?0:1)}
        r.sort(function(a,b){return peso(a)-peso(b)});
        res.innerHTML=r.slice(0,8).map(function(x){var a=document.createElement('a');a.href=x[2];a.textContent=x[0]+' · '+x[1];return '<li>'+a.outerHTML+'</li>'}).join('')}
      if(idx)mostra();else fetch(inp.getAttribute('data-indice')).then(function(r){return r.json()}).then(function(d){idx=d;mostra()});
    });
    inp.addEventListener('keydown',function(ev){if(ev.key==='Enter'){var a=res.querySelector('a');if(a)location.href=a.href}});
  });
})();
