(function(){
var verdict=document.getElementById('verdict'),all=function(s,o){return [].slice.call((o||document).querySelectorAll(s))};
var points=all('.pt'),settled=all('.st'),strip=all('[data-go]'),record=document.getElementById('record');
var key='pr-report:'+verdict.dataset.repo+':'+verdict.dataset.key,version=verdict.dataset.version,current=0,saved={};
var marks={green:'\u2713',red:'!',open:'?'};
// Storage can be refused (a sandboxed viewer, a private window); the report then forgets on reload, except under
// Lavish, which keeps the fields of a tagged block and puts them back into the next version of the page. The answers
// travel in such fields as a whole, so one whose point the next version no longer has is not lost.
var kept=all('#kept textarea'),lost=false,untold='not kept';
function parse(text){try{var v=JSON.parse(text);if(v&&typeof v==='object')saved=v}catch(x){}}
function load(){try{parse(localStorage.getItem(key))}catch(x){}}
function store(){var text=JSON.stringify(saved);try{localStorage.setItem(key,text)}catch(x){}
 if(!kept.length)return;
 // A record cut off in the middle cannot be read back, so only whole answers travel: first those that hold the
 // approval back, then those with a point here.
 var room=kept.length*2000,part=saved;lost=false;
 if(text.length>room){part={};var rank=function(k){return k===untold?3:held_back(saved[k])?2:document.getElementById(k)?1:0};
  var fill=function(){Object.keys(saved).sort(function(a,b){return rank(b)-rank(a)}).forEach(function(k){part[k]=saved[k];
   if(JSON.stringify(part).length>room){delete part[k];if(rank(k))lost=true;if(rank(k)>1)dropped=true}})};
  var dropped=false;fill();
  // A no that cannot travel leaves a mark that does, so the next version cannot be approved without the person.
  if(dropped&&!saved[untold]){saved[untold]={effect:'open',title:'Answers that hold the approval back, too many to keep',on:new Date().toISOString().slice(0,10)};part={};fill()}
  text=JSON.stringify(part)}
 kept.forEach(function(f,i){f.value=text.substr(i*2000,2000)});
 kept[0].dispatchEvent(new Event('input',{bubbles:true}))}
function entry(el){var s=saved[el.id];return s&&s.fp===el.dataset.fp?s:null}
function held_back(s){return !!s&&(!!s.doubt||s.effect==='red'||s.effect==='open')}
function write(el,change){var s=entry(el)||{fp:el.dataset.fp};for(var k in change)s[k]=change[k];s.title=el.dataset.title;s.on=new Date().toISOString().slice(0,10);s.version=version;saved[el.id]=s;store();draw()}
function show(i){current=Math.max(0,Math.min(points.length-1,i));points.forEach(function(p,k){p.hidden=k!==current});
 strip.forEach(function(b,k){if(k===current)b.setAttribute('aria-current','step');else b.removeAttribute('aria-current')})}
function many(n,one,more){return n+' '+(n===1?one:more)}
function draw(){
 var count={green:0,red:0,open:0},lists={red:[],open:[],green:[]},answered=0;
 // Under the asking page a number can pass to another finding on the same lines. A no or not known given under
 // another title stays its own.
 if(kept.length)points.concat(settled).forEach(function(el){var s=saved[el.id];
  if(held_back(s)&&s.title!==el.dataset.title){saved[el.id+' '+s.title]=s;delete saved[el.id]}});
 points.forEach(function(p,i){
  var s=entry(p),stale=saved[p.id]&&!s,effect=null,text='';
  all('[data-effect]',p).forEach(function(b){var on=!!s&&s.choice===b.dataset.record;b.checked=on;
   b.nextElementSibling.textContent=on?marks[b.dataset.effect]:'';if(on){effect=b.dataset.effect;text=b.dataset.record}});
  // A later report may word its answers differently: a no or not known given to the same lines still counts.
  var earlier=!effect&&s&&s.choice?'You answered this earlier, in other words: \u201c'+s.choice+'\u201d':'';
  if(earlier&&held_back(s)){effect=s.effect;text=s.choice}
  var memo=p.querySelector('.memo');if(document.activeElement!==memo)memo.value=s&&s.note||'';
  var state=earlier?earlier+(effect?' It still counts until you answer again.':' Decide again.'):effect==='red'?'This stops the approval.':effect==='green'?'Settled. You can change your answer at any time.':effect?'Still open.':stale?'This point changed since you answered. Decide again.':'';
  p.querySelector('.state').textContent=state;
  var b=strip[i];if(effect)b.dataset.s=effect;else delete b.dataset.s;b.querySelector('b').textContent=b.dataset.n+(effect?' '+marks[effect]:'');
  if(effect){count[effect]++;answered++}
  var note=s&&s.note?' Note: '+s.note:'';
  if(effect)lists[effect].push('- '+text+note+' ('+s.on+')');
  else lists.open.push('- Not answered: '+p.dataset.title+note);
 });
 var doubted=0;
 settled.forEach(function(el){var s=saved[el.id],on=held_back(s);el.querySelector('input').checked=on;
  el.querySelector('.state').textContent=on&&!s.doubt?'In an earlier report you did not settle this. It stays open. Untick it when it is dealt with.':on&&!entry(el)?'You doubted this before the lines changed.':'';
  if(on){doubted++;lists.open.push('- Doubted: '+el.dataset.title+' ('+s.on+')')}});
 var earlier=document.getElementById('earlier'),list=earlier.querySelector('ul');list.textContent='';
 Object.keys(saved).forEach(function(id){var s=saved[id];if(document.getElementById(id)||!held_back(s))return;
  doubted++;lists.open.push('- From an earlier report: '+(s.title||id)+' ('+s.on+')');
  var li=document.createElement('li'),b=document.createElement('button');li.className='st2';b.type='button';b.dataset.drop=id;
  b.textContent='It is dealt with';li.textContent=(s.title||id)+(id===untold?'. They are not listed here. Find them in your copy of the record. ':s.effect==='red'?': you said it must be fixed. ':': you left it open. ');li.appendChild(b);list.appendChild(li)});
 earlier.hidden=!list.firstChild;
 var open=points.length-count.green-count.red+doubted;
 var v=count.red?'red':open?'open':'green';
 verdict.dataset.v=v;
 document.getElementById('lamp').textContent=marks[v];
 document.getElementById('word').textContent=v==='red'?'Do not approve yet':v==='green'?'You can approve':'Not known yet';
 document.getElementById('sub').textContent=
  v==='red'?many(count.red,'point says','points say')+' something must be fixed.'+(open?' '+many(open,'point is','points are')+' still open.':''):
  v==='green'?'You settled every point and none must be fixed. This is your decision. It does not prove the code is free of faults.':
  answered||doubted?many(open,'point is','points are')+' still open. Nothing has stopped the approval so far.':
  'You have '+many(points.length,'point','points')+' to settle. Start with the first, because it is the most likely to stop the approval.';
 if(saved[untold])document.getElementById('sub').textContent=(v==='red'?document.getElementById('sub').textContent+' ':'')+
  'Some earlier answers that hold the approval back are missing here. It stays held until you say they are dealt with.';
 var out=[];
 if(answered||doubted){
  out.push(document.getElementById('word').textContent+' (version '+version+')');
  [['red','Must be fixed before approval'],['open','Still open'],['green','Settled by you']].forEach(function(g){
   if(lists[g[0]].length)out.push('',g[1],lists[g[0]].join('\n'))});
  if(settled.length-doubted)out.push('','Settled by Claude with proof and not doubted: '+(settled.length-doubted));
 }
 if(lost)out.push('','Not every answer can be kept when this page updates. Copy this record now.');
 record.textContent=out.length?out.join('\n'):'You have answered nothing yet.';
}
var tip=document.createElement('div'),held=null;tip.id='tip';tip.setAttribute('role','tooltip');tip.hidden=true;document.body.appendChild(tip);
function untip(){held=null;tip.hidden=true}
function explain(el){
 if(!el){untip();return}if(el===held)return;held=el;
 tip.textContent=el.getAttribute('data-tip');tip.className=el.hasAttribute('data-code')?'code':'';tip.hidden=false;
 var r=el.getBoundingClientRect(),x=Math.max(8,Math.min(r.left,innerWidth-tip.offsetWidth-8)),y=r.bottom+8;
 if(y+tip.offsetHeight>innerHeight-8)y=Math.max(8,r.top-tip.offsetHeight-8);
 tip.style.left=x+'px';tip.style.top=y+'px'}
function near(ev){return ev.target.closest?ev.target.closest('[data-tip]'):null}
document.addEventListener('mouseover',function(ev){explain(near(ev))});
document.addEventListener('focusin',function(ev){explain(near(ev))});
document.addEventListener('focusout',untip);
addEventListener('scroll',untip,true);
function opened(box){all('details',box).forEach(function(d){d.open=true})}
function jump(el){untip();show(+el.getAttribute('data-jump'));if(el.hasAttribute('data-open'))opened(points[current]);
 document.getElementById('points').scrollIntoView({block:'start'})}
// The part table shows one group of lines at a time, or all of them.
var parts=document.getElementById('parts'),showing=document.getElementById('showing');
function only(g){
 if(g)parts.dataset.show=g;else delete parts.dataset.show;
 all('.pile',parts).forEach(function(b){b.setAttribute('aria-pressed',String(b.dataset.filter===g))});
 var pile=g&&parts.querySelector('.pile[data-filter='+g+']');
 showing.querySelector('span').textContent=pile?pile.dataset.showing:showing.dataset.hint;
 showing.querySelector('button').hidden=!g}
function go(b){untip();var g=b.dataset.filter,to=b.dataset.to;
 if(b.classList.contains('pile')&&b.getAttribute('aria-pressed')==='true')g='';
 only(g);var t=to&&document.getElementById(to);if(!t)return;
 // A part's own count opens its lines too; a file's opens the fold that holds them.
 var box=document.getElementById(to+'-'+g);if(box)opened(box);
 for(var d=t;d;d=d.parentElement)if(d.tagName==='DETAILS')d.open=true;
 t.scrollIntoView({block:'start'})}
document.addEventListener('keydown',function(ev){
 if(ev.key==='Escape')untip();
 var g=ev.target.closest&&ev.target.closest('g[data-jump]');if(g&&(ev.key==='Enter'||ev.key===' ')){ev.preventDefault();jump(g)}
});
document.addEventListener('click',function(ev){
 var j=ev.target.closest('[data-jump]');if(j){jump(j);return}
 var f=ev.target.closest('[data-filter]');if(f){go(f);return}
 // A settled answer lies further down; the link goes there itself, and its lines open on the way.
 var link=ev.target.closest('a[data-open]');if(link){var to=document.getElementById(link.getAttribute('href').slice(1));if(to)opened(to);return}
 // Picking the ticked answer again takes it back.
 if(ev.target.dataset.effect){var a=ev.target,p=a.closest('.pt'),s=entry(p);var off=s&&s.choice===a.dataset.record;write(p,{choice:off?null:a.dataset.record,effect:off?null:a.dataset.effect});return}
 var b=ev.target.closest('button');if(!b)return;
 if(b.dataset.go!==undefined){show(+b.dataset.go)}
 else if(b.dataset.step){show(current+ +b.dataset.step);points[current].scrollIntoView({block:'nearest'})}
 else if(b.dataset.drop){delete saved[b.dataset.drop];store();draw()}
 else if(b.id==='reset'){saved={};store();show(0);draw()}
});
document.addEventListener('input',function(ev){var m=ev.target.closest('.memo');if(m)write(m.closest('.pt'),{note:m.value.slice(0,600)})});
document.addEventListener('change',function(ev){var el=ev.target.closest('.st');if(el&&ev.target.type==='checkbox')write(el,ev.target.checked?{doubt:true}:{doubt:false,choice:null,effect:null})});
// Lavish puts the fields back after the page has loaded, on this same message, so read them one turn later.
addEventListener('message',function(ev){if(ev.source!==parent||!ev.data||ev.data.type!=='lavish:restoreReviewState')return;
 setTimeout(function(){parse(kept.map(function(f){return f.value}).join(''));draw()},0)});
document.getElementById('points').classList.add('one');
load();show(0);draw();
})();
