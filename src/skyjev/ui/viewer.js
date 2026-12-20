'use strict';
const {meta,episodes,images} = JSON.parse(document.getElementById("data").textContent);
const $ = id => document.getElementById(id);
const label = i => String.fromCharCode(65+i);
const ms = t => t == null ? '—' : t.toFixed(t<1?2:0) + ' ms';
const p50 = values => values.length ? ms(values.sort((a,b)=>a-b)[Math.ceil(values.length/2)-1]) : '—';
function el(tag,text,cls) {
  const node = document.createElement(tag);
  node.textContent=text;
  if(cls) node.className=cls;
  return node;
}
const verdict = row => row.success ? '正确完成' : row.stop === 'done' ? '误报完成' :
  ({blocked:'主动阻塞', step_limit:'步数上限', no_progress:'无进展', timeout:'超时'}[row.stop] || row.stop);
const visibleSplit = row => row.split === 'dev' ? '开发集' : '留出集';
let active = null;
let cursor = 0;
let tab = 'image';
const remote=meta.api?.profile;
const engines = {api: remote ? remote.provider + ' · ' + remote.model + (remote.vision?' · 图文':' · 结构化文本') : '',reference:'参考路径',uniform:'均匀随机',mlx:'MLX · 冻结模型'};
$('source').textContent='SJ-Browser-1   /   ' + engines[meta.engine];
$('provenance').textContent='本地合成任务 · 仅回放已记录的决策，不运行模型。每步可查看图像和结构。在线耗时包括未完成任务。' +
  ' Chromium ' + meta.browser + ' · 运行时代码 ' + meta.source_sha256.slice(0,12) +
  (meta.model ? ' · 本地权重 '+meta.model.directory_name.slice(0,16) : '');
function filter() {
  const query = $('find').value.toLowerCase().trim();
  const rows = episodes.filter(r =>
    (!$('app').value || r.key.startsWith($('app').value+'-')) &&
    (!$('split').value || r.split===$('split').value) &&
    (!$('result').value || ({pass:r.success,fail:!r.success,false:r.stop==='done'&&!r.success})[$('result').value]) &&
    (r.key+' '+r.goal).toLowerCase().includes(query)
  );
  $('stats').replaceChildren();
  const done=rows.filter(r=>r.stop==='done').length;
  const ok=rows.filter(r=>r.success).length;
  const counts=[
    ['正确完成 / 当前任务',ok+' / '+rows.length],
    ['误报 / 自报完成',(done-ok)+' / '+done],
    ['决策耗时 · P50',p50(rows.flatMap(r=>r.steps.map(s=>s.decision)))],
    ['回合耗时 · P50',p50(rows.map(r=>r.wall))]
  ];
  for(const [k,v] of counts) {
    const metric=el('div',k);
    metric.append(el('b',v));
    $('stats').append(metric);
  }
  $('hits').textContent='当前 '+rows.length+' / '+episodes.length+' 条';
  $('cases').replaceChildren();
  for(const row of rows){
    const btn=el('button','');
    btn.dataset.key=row.key;
    const top=el('div','','row');
    top.append(el('b',row.key,'mono'),el('b',verdict(row),row.success?'pass':'fail'));
    btn.append(top,el('span',row.goal));
    btn.onclick=()=>select(row,true);
    $('cases').append(btn);
  }
  $('empty').hidden=rows.length>0;
  $('detail').hidden=!rows.length;
  if(rows.length) select(rows.includes(active)?active:rows[0],false);
  else active=null;
}
function compare(row){
  const reason= row.match ? '业务终态与目标一致。' : '业务终态与目标不符。';
  $('explain').textContent=reason+(row.success?'已正确选择 Done。':
    row.match?'模型没有正确报完成。':row.stop==='done'?'模型过早选择了 Done。':'任务在完成前停止。');
  const diffs=[];
  function walk(a,b,path){
    if(JSON.stringify(a)===JSON.stringify(b)) return;
    if(a && b && typeof a==='object' && typeof b==='object' && !Array.isArray(a)){
      for(const k of Object.keys(b)) walk(a[k],b[k],path+' / '+k);
    } else diffs.push(path+'    目标 '+JSON.stringify(b)+'    实际 '+JSON.stringify(a));
  }
  row.expected.forEach((v,i)=>walk(row.actual[i],v,'记录 '+(i+1)+' · '+v.name));
  $('delta').textContent=diffs.join('\n') || '所有目标字段和非目标记录一致。';
}
function select(row,focus){
  active=row;cursor=0;tab='image';
  for(const b of $('cases').children) b.setAttribute('aria-current',String(b.dataset.key===row.key));
  $('meta').textContent=row.key+'  /  '+visibleSplit(row)+'  /  '+ms(row.wall);
  $('verdict').textContent=verdict(row);
  $('verdict').className=row.success?'pass':'fail';
  $('goal').textContent=row.goal;
  $('judge').open=!row.success;
  compare(row);
  $('steps').replaceChildren();
  row.steps.forEach((_,i)=>{
    const b=el('button',i+1);
    b.setAttribute('aria-label','第 '+(i+1)+' 步');
    b.onclick=()=>step(i);
    $('steps').append(b);
  });
  step(0);
  if(focus && window.innerWidth<760) $('detail').scrollIntoView({block:'start'});
}
function renderFrame(){
  const s=active.steps[cursor];
  const after=tab==='after';
  const f=active.frames[after ? (s.after??s.before) : s.before];
  const textual=tab==='tree'||tab==='text';
  $('screen').hidden=textual;
  $('extract').hidden=!textual;
  for(const b of $('tabs').children) b.setAttribute('aria-pressed',String(tab===b.dataset.tab));
  $('screen').src='data:image/png;base64,'+images[f.img];
  $('extract').textContent=textual ? f[tab] : '';
  const node=f.nodes.find(n=>n.ref===s.refs[s.selected]);
  const show=Boolean(node && tab==='image');
  $('mark').hidden=!show;
  if(show){
    const [x,y,w,h]=node.box;
    Object.assign($('mark').style,{left:x/6.4+'%',top:y/4.16+'%',width:w/6.4+'%',height:h/4.16+'%'});
  }
  const captions={
    image:show?'橙框标出选中的控件。标记仅用于回放。':'本次选择无需定位控件。',
    after:s.after==null?'未提交动作。':s.after===s.before?'本步停止，没有新的操作帧。':'动作提交后重新采集的页面。',
    tree:'Playwright ARIA 快照，包含不可直接点击的控件。',
    text:'来自 main.innerText，可能含视口外文本。'
  };
  $('legend').textContent=captions[tab];
}
function step(index){
  if(!active || index<0 || index>=active.steps.length) return;
  cursor=index;
  const s=active.steps[index];
  $('stepnum').textContent=(index+1)+' / '+active.steps.length;
  $('prev').disabled=index===0;
  $('next').disabled=index===active.steps.length-1;
  [...$('steps').children].forEach((b,i)=>b.setAttribute('aria-current',String(i===index)));
  $('latency').textContent=ms(s.decision);
  $('distribution').replaceChildren();
  s.choices.forEach((name,i)=>{
    const option=el('div','','choice'+(i===s.selected?' chosen':''));
    const bar=el('i','');
    const width=100*(s.scores?.[i]??0);
    bar.style.width=width+'%';
    option.append(bar,el('b',label(i)),el('span',name),el('b',s.scores?width.toFixed(1)+'%':i===s.selected?'✓':''));
    if(s.logits) option.title='logit = '+s.logits[i];
    $('distribution').append(option);
  });
  $('choiceNote').textContent=(s.logits||remote)?'绿色为所选动作。分数在当前候选内归一化，不能当作任务成功率。':
    (s.scores?'均匀采样，绿色为实际抽到的动作。':'参考路径只检查环境可达性，没有模型分数。');
  const timings=['观察 '+ms(active.frames[s.before].capture),'构造 '+ms(s.build),'决策 '+ms(s.decision),
    '校验与执行 '+ms(s.execution)];
  if(s.imageTokens) timings.push('视觉 Token '+s.imageTokens);
  $('timings').textContent=timings.join('   ·   ');
  $('prompt').textContent=s.question+'\n\n'+(s.history.length?s.history.join(' → '):'当前没有历史动作。');
  renderFrame();
}
$('clear').onclick=()=>{
  for(const id of ['split','app','result','find']) $(id).value='';
  filter();
};
for(const id of ['split','app','result','find']) $(id).addEventListener('input',filter);
for(const b of $('tabs').children) b.onclick=()=>{tab=b.dataset.tab;renderFrame()};
$('prev').onclick=()=>step(cursor-1);
$('next').onclick=()=>step(cursor+1);
document.addEventListener('keydown',e=>{
  if(!active||e.altKey||e.ctrlKey||e.metaKey||e.target.matches('select,input')) return;
  if(e.key==='ArrowLeft') step(cursor-1);
  if(e.key==='ArrowRight') step(cursor+1);
});
filter();
