/* One front-face coordinate system shared by the picker, the cut path and both editors. */
const dieCutTabPicker=(()=>{
  const dialog=document.getElementById('dc-tab-picker'),get=q=>dialog.querySelector(q),svg=get('[data-tab-canvas]');
  const x=get('[name=pos_x]'),y=get('[name=pos_y]'),apply=get('[data-tab-apply]'),info=get('[data-tab-info]'),snap=get('[data-tab-snap]');
  const roundPercent=v=>Number((v*100).toFixed(3));
  function label(p){return p?`在图上调整（X ${roundPercent(p.x)}% · Y ${roundPercent(p.y)}%）`:'在图上定位';}
  let serial=0,geometry=null,source=null,params=null,point=null,accept=null,drag=null,held=null;
  function close(){++serial;drag=null;held=null;geometry=null;point=null;source=null;params=null;accept=null;svg.setAttribute('hidden','');get('image').removeAttribute('href');if(dialog.open)dialog.close();}
  function showGuide(g){
    geometry=g;const pad=Math.max(2,Math.round(Math.max(g.width,g.height)*.025));
    svg.setAttribute('viewBox',`${-pad} ${-pad} ${g.width+2*pad} ${g.height+g.rectHeight+2*pad}`);
    const img=get('image');img.setAttribute('href',['data:', 'image/png', ';base64,'].join('')+g.imagePng);img.setAttribute('width',g.width);img.setAttribute('height',g.height);
    get('path').setAttribute('d','M '+g.outline.map(v=>v.join(' ')).join(' L ')+' Z');svg.removeAttribute('hidden');
    x.disabled=y.disabled=snap.disabled=false;draw(false);
  }
  function draw(updateInputs){
    if(!geometry||!point)return;const g=geometry;
    if(updateInputs){x.value=roundPercent(point.x);y.value=roundPercent(point.y);}
    const left=Math.round(point.x*g.width-g.rectWidth/2),top=Math.round(point.y*g.height),r=get('rect');
    for(const [k,v] of Object.entries({x:left,y:top,width:g.rectWidth,height:g.rectHeight}))r.setAttribute(k,v);
    const f=g.floor.slice(left,left+g.rectWidth);
    const hint=left<0||left+g.rectWidth>g.width?'矩形超出左右边界。':Math.min(...f)<top?'上沿可能悬空。请稍向上移动或调小宽度。':Math.max(...f)>=top+g.rectHeight?'下沿尚未伸出主体，或矩形跨过缺口。请换位置。':'';
    r.classList.toggle('dc-invalid',!!hint);info.textContent=hint||'位置可核对，虚线为矩形范围。';apply.disabled=false;
  }
  async function open(load,initial,onApply){
    close();const token=serial;accept=onApply;point=initial?{...initial}:{x:.5,y:1};x.value=roundPercent(point.x);y.value=roundPercent(point.y);snap.checked=true;
    apply.disabled=x.disabled=y.disabled=snap.disabled=true;info.textContent='正在读取正面轮廓…';dialog.showModal();
    try{const v=await load();if(serial!==token)return;source=v.image;params=v.parameters;
      const g=await api('die-cut/tab-preview',{...params,image:source,tab_point:point});if(serial!==token||!dialog.open)return;
      showGuide(g);if(g.problem)info.textContent=g.problem;
    }catch(err){if(serial===token)info.textContent=err.message;}
  }
  function coords(e){const t=svg.getScreenCTM();if(!t||!geometry)return;
    const mouse=new DOMPoint(e.clientX,e.clientY).matrixTransform(t.inverse()),g=geometry;
    if(e.type==='pointerdown')held=e.target===get('rect')?{x:mouse.x-point.x*g.width,y:mouse.y-point.y*g.height}:null;
    const cx=Math.min(1,Math.max(0,(mouse.x-(held?.x||0))/g.width));let cy=Math.min(1,Math.max(0,(mouse.y-(held?.y||0))/g.height));
    if(snap.checked){const a=Math.round(cx*g.width-g.rectWidth/2);if(a>=0&&a+g.rectWidth<=g.width){const edge=Math.min(...g.floor.slice(a,a+g.rectWidth));if(edge>0)cy=edge/g.height;}}
    point={x:cx,y:cy};draw(true);
  }
  svg.addEventListener('pointerdown',e=>{if(!geometry||x.disabled||!e.isPrimary||e.button!==0)return;e.preventDefault();drag=e.pointerId;svg.setPointerCapture(drag);coords(e);});
  svg.addEventListener('pointermove',e=>{if(e.pointerId===drag)coords(e);});
  svg.addEventListener('lostpointercapture',()=>{drag=null;held=null;});
  for(const el of [x,y])el.oninput=()=>{if(!x.validity.valid||!y.validity.valid){apply.disabled=true;info.textContent='横向和纵向均须在 0–100% 之间。';return;}point={x:x.valueAsNumber/100,y:y.valueAsNumber/100};draw(false);};
  apply.onclick=async()=>{if(!geometry||!point)return;const token=serial,p={...point};apply.disabled=x.disabled=y.disabled=snap.disabled=true;info.textContent='正在核对矩形与轮廓的连接…';
    try{const g=await api('die-cut/tab-preview',{...params,image:source,tab_point:p});if(serial!==token||!dialog.open)return;
      if(g.problem){showGuide(g);info.textContent=g.problem;return;}
      const save=accept;close();save(p);
    }catch(err){if(serial===token){apply.disabled=x.disabled=y.disabled=snap.disabled=false;info.textContent=err.message;}}
  };
  get('[data-tab-cancel]').onclick=close;dialog.addEventListener('cancel',e=>{e.preventDefault();close();});
  return {open,close,label};
})();
