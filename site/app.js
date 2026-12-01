(function(){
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
  // minha carteira (salva no navegador)
  function cart(){try{return JSON.parse(localStorage.getItem('carteira')||'[]')}catch(e){return []}}
  function salva(c){try{localStorage.setItem('carteira',JSON.stringify(c))}catch(e){}}
  document.querySelectorAll('[data-carteira]').forEach(function(b){
    var tk=b.getAttribute('data-carteira');function pinta(){var on=cart().indexOf(tk)>=0;b.classList.toggle('on',on);b.textContent=on?'✓ Na minha carteira':'+ Minha carteira'}
    pinta();b.addEventListener('click',function(){var c=cart(),i=c.indexOf(tk);if(i>=0)c.splice(i,1);else c.push(tk);salva(c);pinta()});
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
