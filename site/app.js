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
  // calculadoras (Bazin e Graham): recalcula a cada número digitado
  function numBR(t){t=(t||'').trim().replace(/\s/g,'');if(!t)return null;if(t.indexOf(',')>=0)t=t.replace(/\./g,'').replace(',','.');var v=parseFloat(t);return isNaN(v)?null:v}
  function brl(v){return 'R$ '+v.toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2})}
  document.querySelectorAll('[data-calc]').forEach(function(c){
    var preco=parseFloat(c.getAttribute('data-preco')),tipo=c.getAttribute('data-calc');
    var get=function(k){var i=c.querySelector('[data-c="'+k+'"]');return i?numBR(i.value):null};
    function calc(){
      var v=null;
      if(tipo==='bazin'){var d=get('d'),t=get('t');if(d!==null&&t)v=d/(t/100)}
      else{var l=get('l'),p=get('p'),f=get('f');if(l>0&&p>0&&f>0)v=Math.sqrt(f*l*p)}
      var rv=c.querySelector('[data-r="v"]'),rm=c.querySelector('[data-r="m"]');
      if(v===null||!isFinite(v)){rv.textContent=tipo==='graham'?'não se aplica (LPA ou VPA ≤ 0)':'–';rm.textContent='–';rm.className='';return}
      var m=(v/preco-1)*100;rv.textContent=brl(v);
      rm.textContent=(m>0?'+':m<0?'−':'')+Math.abs(m).toLocaleString('pt-BR',{minimumFractionDigits:1,maximumFractionDigits:1})+'%';
      rm.className=m>0?'up':m<0?'dn':'';
    }
    c.querySelectorAll('input').forEach(function(i){i.addEventListener('input',calc)});calc();
  });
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
