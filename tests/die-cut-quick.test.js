const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
function fixture(){
  const nodes=new Map(),calls=[];
  function node(id){if(!nodes.has(id))nodes.set(id,{id,value:'',children:[],listeners:{},setAttribute(k,v){this[k]=v;},classList:{add(){},remove(){},toggle(){}},append(...v){this.children.push(...v);},replaceChildren(){this.children=[];},addEventListener(k,v){this.listeners[k]=v;}});return nodes.get(id);}
  const form=node('form');form.elements={};for(const [k,v] of Object.entries({inches:10,dpi:150,border:200,stroke:6,smooth:6,margin:50,gap:102,sides:'blank',tab_width:570,tab_height:190,tab_enabled:'true',background:'white'}))form.elements[k]=Object.assign(node(k),{value:String(v)});
  form.reportValidity=()=>true;form.querySelectorAll=()=>[...Object.values(form.elements),node('files'),node('run'),node('download')];form.reset=()=>{};
  let fail='';const c=vm.createContext({document:{getElementById:id=>node(id.replace('dc-quick-','')),createElement:tag=>({tag,children:[],setAttribute(k,v){this[k]=v;},classList:{add(){}},append(...v){this.children.push(...v);}})},URL:{createObjectURL:()=> 'blob:preview',revokeObjectURL(){}},readFile:async f=>({name:f.name}),api:async(p,data)=>{calls.push({p,data});if(p==='upload')return {id:data.name};if(data.image===fail)throw Error('test failure');return {output:{id:data.image,url:'/output',width:1600,height:1600},warnings:[]};}});
  vm.runInContext(fs.readFileSync(require.resolve('../static/app.js'),'utf8'),c);
  return {node,form,calls,c,fail:n=>fail=n,add:files=>node('files').onchange({target:{files}}),run:()=>form.onsubmit({preventDefault(){}})};
}
const file=n=>({name:n+'.png',type:'image/png',size:10});
test('batch limit, duplicate names, defaults, and per-file retry',async()=>{
  const f=fixture();f.add([file('a'),file('a'),...Array.from({length:100},(_,i)=>file(String(i)))]);assert.equal(f.node('list').children.length,100);
  f.fail('a.png');await f.run();assert.equal(f.calls.filter(c=>c.p==='die-cut/quick').length,100);assert.match(f.node('status').textContent,/完成 99 \/ 100/);
  const params=f.calls.find(c=>c.p==='die-cut/quick').data;assert.equal(params.tab_enabled,true);assert.equal(params.border,200);assert.equal(params.stroke,6);assert.equal(params.margin,50);
  f.fail('');await f.run();assert.equal(f.calls.filter(c=>c.p==='die-cut/quick').length,101);assert.equal(f.calls.filter(c=>c.p==='upload').length,100);assert.match(f.node('status').textContent,/完成 100 \/ 100/);
});
test('changing parameters invalidates downloads and clear removes queue',async()=>{
  const f=fixture();f.add([file('a')]);await f.run();assert.equal(f.node('download').disabled,false);
  f.form.elements.tab_enabled.value='false';f.form.listeners.change({target:f.form.elements.tab_enabled});assert.equal(f.node('download').disabled,true);assert.equal(f.form.elements.tab_width.disabled,true);
  vm.runInContext('dieCutQuick.clear()',f.c);assert.equal(f.node('list').children.length,0);assert.equal(f.node('run').disabled,true);
});

test('compact list and selected deletion retain unselected results',async()=>{
  const f=fixture();f.add([file('a'),file('b'),file('c')]);await f.run();
  f.node('toggle').onclick();assert.equal(f.node('toggle').textContent,'展开预览');assert.equal(f.node('toggle')['aria-pressed'],'true');
  f.node('select-all').onclick();assert.equal(f.node('selected').textContent,'已选 3 张');
  const checkbox=f.node('list').children[1].children[0];checkbox.checked=false;checkbox.onchange();assert.equal(f.node('selected').textContent,'已选 2 张');
  f.node('invert').onclick();assert.equal(f.node('selected').textContent,'已选 1 张');
  f.node('remove-selected').onclick();assert.equal(f.node('list').children.length,2);assert.equal(f.node('selected').textContent,'已选 0 张');assert.equal(f.node('download').disabled,false);
  assert.equal(f.node('list').children[0].children[2].textContent,'a.png');assert.equal(f.node('list').children[1].children[2].textContent,'c.png');
  f.node('toggle').onclick();assert.equal(f.node('toggle').textContent,'收起预览');
});

test('double-sided settings are sent and invalidate generated results',async()=>{
  const f=fixture();f.form.elements.sides.value='single';f.add([file('a')]);await f.run();assert.equal(f.form.elements.gap.disabled,true);
  f.form.elements.sides.value='blank';f.form.listeners.change({target:f.form.elements.sides});assert.equal(f.form.elements.gap.disabled,false);assert.equal(f.node('download').disabled,true);
  f.form.elements.tab_enabled.value='true';f.form.elements.gap.value='75';await f.run();
  const result=f.calls.filter(c=>c.p==='die-cut/quick').at(-1).data;assert.equal(result.sides,'blank');assert.equal(result.gap,75);assert.equal(result.tab_enabled,true);
});
