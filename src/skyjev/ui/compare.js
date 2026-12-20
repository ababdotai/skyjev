'use strict';
const $=id=>document.getElementById(id);
const d=JSON.parse($('data').textContent);
const {policies,frames,steps,images}=d;
let step=0,selected=0,tab='image';
function el(tag,text,cls){
  const item=document.createElement(tag);
  item.textContent=text;
  if(cls) item.className=cls;
  return item;
}
const ms=v=>Math.round(v)+' ms';
const pct=v=>v>0&&v<.0005?'<0.1%':(v*100).toFixed(1)+'%';
const letter=i=>String.fromCharCode(65+i);
const name=p=>{
  if(p.provider==='mlx')return 'MLX';
  if(p.provider==='systemone'&&p.model==='kev-latest')return 'Kev';
  return ({systemone:'SystemOne',jev:'Jev',decisions:'Decisions',startlux:'StartLux',openai:'OpenAI'})[p.provider]||p.provider;
};
const model=p=>p.provider==='mlx'&&p.model==='0e7ffd5c629ef7719d4cbc04069232580bfa9d9c'?'Qwen3.5 4B · 4bit':p.model;
$('case').textContent=d.key+'  /  '+(d.split==='dev'?'开发集':'留出集');
$('goal').textContent=d.goal;
$('records').textContent='对齐摘要 '+d.alignment_sha256+'\n'+policies.map(p=>name(p)+' · '+p.model+'\n'+p.trace_sha256).join('\n');
policies.forEach((p,i)=>{
  const b=el('button','');
  b.append(el('b',name(p)),el('span',model(p)+' · '+(p.vision?'图文':'结构化文本')),
    el('strong','回合 '+(p.wall_ms/1000).toFixed(2)+' s'),el('i',p.success?'正确完成':'未通过',p.success?'':'failed'),
    el('span','决策中位数 '+ms(p.decision_ms.p50).replace(' ','\u00a0')));
  b.onclick=()=>{selected=i;render()};
  $('summary').append(b);
});
steps.forEach((s,i)=>{
  const b=el('button',i+1);
  b.setAttribute('aria-label','第 '+(i+1)+' 步');
  b.onclick=()=>{step=i;render()};
  $('steps').append(b);
});
function render(){
  const s=steps[step], p=policies[selected], pick=p.steps[step].selected;
  const frame=frames[tab==='after'?(s.after??s.before):s.before];
  const text=tab==='tree'||tab==='text';
  $('prev').disabled=step===0;$('next').disabled=step===steps.length-1;
  $('stepnum').textContent=(step+1)+' / '+steps.length;
  [...$('steps').children].forEach((b,i)=>b.setAttribute('aria-current',String(i===step)));
  [...$('summary').children].forEach((b,i)=>b.setAttribute('aria-pressed',String(i===selected)));
  for(const b of $('tabs').children)b.setAttribute('aria-pressed',String(tab===b.dataset.tab));
  $('screen').hidden=text;$('extract').hidden=!text;
  $('screen').src='data:image/png;base64,'+images[frame.img];
  $('extract').textContent=text?frame[tab]:'';
  const node=frame.nodes.find(n=>n.ref===s.refs[pick]);
  $('mark').hidden=!(node&&tab==='image');
  if(node&&tab==='image'){
    const [x,y,w,h]=node.box;
    Object.assign($('mark').style,{left:x/6.4+'%',top:y/4.16+'%',width:w/6.4+'%',height:h/4.16+'%'});
  }
  const note={image:node?'橙框为回放标注。':'本步无需定位控件。',tree:'可访问结构包含禁用状态与字段值。',text:'页面纯文本可能看不到输入框值或禁用状态。',after:s.before===s.after?'停止动作无新画面。':'动作执行后重新观察。'};
  $('legend').textContent=note[tab]+(p.vision?'':' 当前后端未接收图片。');
  const table=el('table',''),head=el('tr','');
  head.append(el('th','动作'),...policies.map(p=>el('th',name(p))));
  table.append(head);
  s.choices.forEach((choice,k)=>{
    const tr=el('tr','');
    tr.append(el('td',letter(k)+' · '+choice));
    policies.forEach((policy,i)=>{
      const item=policy.steps[step];
      const active=k===item.selected;
      const cell=el('td',pct(item.scores[k]),active?'picked'+(i===selected?' outline':''):'');
      const original=item.reported?.[letter(k)]??item.scores[k];
      cell.title=(active?'已选 · ':'')+'原始分数 '+original;
      cell.setAttribute('aria-label',cell.title);
      tr.append(cell);
    });
    table.append(tr);
  });
  const time=el('tr','');time.append(el('td','决策耗时'),...policies.map(p=>el('td',ms(p.steps[step].decision_ms))));
  table.append(time);$('matrix').replaceChildren(table);
  $('action').textContent=name(p)+' 选择 '+letter(pick)+' · '+s.choices[pick]+
    (policies.every(u=>u.steps[step].selected===pick)?'　所有后端选择一致。':'');
  $('prompt').textContent=s.question+'\n\n'+(s.history.join(' → ')||'本回合第一步。');
}
function advance(delta){if(step+delta>=0&&step+delta<steps.length){step+=delta;render()}}
$('prev').onclick=()=>advance(-1);$('next').onclick=()=>advance(1);
for(const b of $('tabs').children)b.onclick=()=>{tab=b.dataset.tab;render()};
document.addEventListener('keydown',e=>{
  if(e.altKey||e.ctrlKey||e.metaKey)return;
  if(e.key==='ArrowLeft')advance(-1);
  if(e.key==='ArrowRight')advance(1);
});
render();
