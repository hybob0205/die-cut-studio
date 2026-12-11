/* Sequential queue keeps large print images from competing for memory. */
const dieCutQuick=(()=>{
  const get=id=>document.getElementById('dc-quick-'+id),form=get('form'),status=get('status');
  let items=[],busy=false,epoch=0,compact=false;
  function selectionSummary(){const count=items.filter(item=>item.selected).length;get('selected').textContent=`已选 ${count} 张`;get('remove-selected').disabled=busy||!count;}
  function draw(){
    get('list').replaceChildren();
    for(const item of items){
      const card=document.createElement('article');card.className='dc-quick-item';if(item.newlyAdded){card.classList.add('dc-quick-arrive');item.newlyAdded=false;}
      const checkbox=document.createElement('input');checkbox.type='checkbox';checkbox.checked=!!item.selected;checkbox.disabled=busy;checkbox.setAttribute('aria-label','选择 '+item.file.name);checkbox.onchange=()=>{item.selected=checkbox.checked;selectionSummary();};
      const img=document.createElement('img');img.src=item.output?.url||item.url;img.alt=item.file.name;
      const name=document.createElement('strong');name.textContent=item.file.name;
      const info=document.createElement('p');info.textContent=item.message||'待处理';
      card.append(checkbox,img,name,info);
      if(item.output){const link=document.createElement('a');link.href=item.output.url+'?download=1';link.download=item.file.name;link.textContent='下载原文件名';card.append(link);}
      const remove=document.createElement('button');remove.type='button';remove.className='text-button';remove.textContent='移除';remove.disabled=busy;
      remove.onclick=()=>{URL.revokeObjectURL(item.url);items=items.filter(v=>v!==item);status.textContent=items.length?`剩余 ${items.length} 张。`:'等待添加图片（每张不超过 8 MB）。';draw();};card.append(remove);get('list').append(card);
    }
    for(const el of form.querySelectorAll('input,select,button'))el.disabled=busy;
    form.elements.tab_width.disabled=form.elements.tab_height.disabled=busy||form.elements.tab_enabled.value==='false';
    form.elements.gap.disabled=busy||form.elements.sides.value==='single';
    get('queue').hidden=!items.length;get('count').textContent=`图片队列 · ${items.length} 张`;get('list').classList.toggle('is-compact',compact);get('toggle').textContent=compact?'展开预览':'收起预览';get('toggle').setAttribute('aria-pressed',String(compact));
    get('run').disabled=busy||!items.length;get('download').disabled=busy||!items.some(v=>v.output);selectionSummary();
  }
  function clear(){epoch++;busy=false;compact=false;items.forEach(v=>URL.revokeObjectURL(v.url));items=[];form.reset();status.textContent='等待添加图片（每张不超过 8 MB）。';draw();}
  function add(files){
    if(busy)return;
    const errors=[];
    for(const file of files){
      if(items.length>=100){errors.push('每批最多 100 张，其余未添加。');break;}
      if(!/\.(png|jpe?g|webp)$/i.test(file.name)||!['image/png','image/jpeg','image/webp'].includes(file.type)){errors.push(file.name+'：请选择 PNG、JPG 或 WebP。');continue;}
      if(file.size>8*1024*1024||file.name.length>180){errors.push(file.name+'：超过 8 MB 或文件名超过 180 字符。');continue;}
      if(items.some(v=>v.file.name===file.name)){errors.push(file.name+'：同批文件不能重名，请分批处理。');continue;}
      items.push({file,url:URL.createObjectURL(file),newlyAdded:true});
    }
    get('files').value='';status.textContent=errors.join(' ')||`已添加 ${items.length} / 100 张，可开始批量描边。`;draw();
  }
  get('files').onchange=e=>add([...e.target.files]);
  const drop=get('drop');
  for(const type of ['dragenter','dragover'])drop.addEventListener(type,e=>{e.preventDefault();if(!busy)drop.classList.add('dragging');});
  drop.addEventListener('dragleave',e=>{e.preventDefault();if(!e.relatedTarget||!drop.contains(e.relatedTarget))drop.classList.remove('dragging');});
  drop.addEventListener('drop',e=>{e.preventDefault();drop.classList.remove('dragging');});
  drop.addEventListener('drop',e=>add([...e.dataTransfer.files]));
  form.addEventListener('change',e=>{if(e.target===get('files')||e.target.type==='checkbox')return;for(const item of items){delete item.output;item.message='参数已更改，待重新描边';}draw();});
  get('clear').onclick=clear;
  get('toggle').onclick=()=>{compact=!compact;draw();};
  get('select-all').onclick=()=>{for(const item of items)item.selected=true;draw();};
  get('invert').onclick=()=>{for(const item of items)item.selected=!item.selected;draw();};
  get('remove-selected').onclick=()=>{
    if(busy)return;const removed=items.filter(item=>item.selected);if(!removed.length)return;
    removed.forEach(item=>URL.revokeObjectURL(item.url));items=items.filter(item=>!item.selected);
    status.textContent=items.length?`已移除 ${removed.length} 张，剩余 ${items.length} 张。`:`已移除 ${removed.length} 张，等待添加图片。`;draw();
  };
  form.onsubmit=async e=>{
    e.preventDefault();if(busy||!items.length||!form.reportValidity())return;
    const params={};for(const key of ['inches','dpi','border','stroke','smooth','margin','gap','tab_width','tab_height'])params[key]=Number(form.elements[key].value);
    params.tab_enabled=form.elements.tab_enabled.value==='true';params.background=form.elements.background.value;params.sides=form.elements.sides.value;
    const token=epoch;busy=true;draw();
    for(const [index,item] of items.entries()){
      if(token!==epoch)return;
      if(item.output)continue;
      status.textContent=`正在处理 ${index+1} / ${items.length}：${item.file.name}`;item.message='正在上传 / 描边…';draw();
      try{
        if(!item.asset){const value=await api('upload',await readFile(item.file));if(token!==epoch)return;item.asset=value;}
        const result=await api('die-cut/quick',{...params,image:item.asset.id});if(token!==epoch)return;
        item.output=result.output;item.message=`已完成 · ${result.output.width} × ${result.output.height} px`+(result.warnings.length?' · '+result.warnings.join(' '):'');
      }catch(err){if(token!==epoch)return;item.message='失败：'+err.message;}
      draw();
    }
    if(token!==epoch)return;busy=false;const done=items.filter(v=>v.output).length;status.textContent=`完成 ${done} / ${items.length} 张。`+(done<items.length?'再次点击批量描边可重试失败项。':'可以逐张下载或打包下载。');draw();
  };
  get('download').onclick=async()=>{
    if(busy)return;const token=epoch;busy=true;draw();status.textContent='正在打包已完成图片…';
    try{
      await sessionReady;const response=await fetch('/api/die-cut/quick-bundle',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify({images:items.filter(v=>v.output).map(v=>v.output.id)})});
      if(!response.ok)throw Error((await response.json()).error||'打包失败');
      const blob=await response.blob();if(token!==epoch)return;
      const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='异形描边批量.zip';a.click();setTimeout(()=>URL.revokeObjectURL(url),60000);status.textContent='已开始下载 ZIP，包内保留每张图片的原文件名。';
    }catch(err){if(token===epoch)status.textContent=err.message;}
    finally{if(token===epoch){busy=false;draw();}}
  };
  draw();return {clear};
})();
