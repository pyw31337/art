// 평문 링크화: 정확 1건 상세, 동명 검색, 모호 평문(SDK 규칙)
(function(){
 var SDK='https://pyw31337.github.io/lets-sdk/sdk/lets-entity.js?v=20261230';
 var RULES=[['[data-artist],.artist-name','art_artist'],['[data-museum],.museum-name','art_museum'],['[data-artwork],.artwork-title,.work-title','artwork']];
 var NAMES={art_artist:['김환기','박수근','이중섭','천경자','백남준'],art_museum:['국립현대미술관','서울시립미술관','리움미술관','국립중앙박물관']};
 function mark(){
  RULES.forEach(function(r){document.querySelectorAll(r[0]).forEach(function(el){if(el.dataset.letsEntity||el.closest('a'))return;var n=(el.getAttribute('data-law')||el.getAttribute('data-statute')||el.getAttribute('data-case')||el.getAttribute('data-bill')||el.getAttribute('data-person')||el.getAttribute('data-org')||el.textContent||'').trim();if(n&&n.length<=80){el.dataset.letsEntity=r[1];el.dataset.name=n;}});});
  Object.keys(NAMES).forEach(function(kind){NAMES[kind].forEach(function(name){var walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);var nodes=[];while(walker.nextNode()){var node=walker.currentNode;if(node.nodeValue&&node.nodeValue.indexOf(name)>=0&&!node.parentElement.closest('a,button,script,style,[data-lets-entity]'))nodes.push(node);}nodes.slice(0,30).forEach(function(node){var i=node.nodeValue.indexOf(name);var span=document.createElement('span');span.dataset.letsEntity=kind;span.dataset.name=name;span.textContent=name;var after=node.splitText(i);after.nodeValue=after.nodeValue.slice(name.length);node.parentNode.insertBefore(span,after);});});});
  if(window.LetsEntity&&typeof window.LetsEntity.enhance==='function')window.LetsEntity.enhance(document);
 }
 function load(){if(window.LetsEntity){mark();return;}var s=document.createElement('script');s.src=SDK;s.defer=true;s.onload=mark;document.head.appendChild(s);}
 var mo=new MutationObserver(function(){mark();});
 function start(){load();mark();mo.observe(document.body,{childList:true,subtree:true});setTimeout(function(){mo.disconnect();},15000);}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
