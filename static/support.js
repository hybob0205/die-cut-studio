let csrf='';
const sessionReady=fetch('/api/session').then(r=>r.json()).then(v=>csrf=v.csrf);
async function api(path,data){await sessionReady;const r=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(data)});const v=await r.json();if(!r.ok)throw Error(v.error||'操作失败');return v;}
async function readFile(file){return new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve({name:file.name,data:r.result});r.onerror=()=>reject(Error('读取图片失败'));r.readAsDataURL(file);});}
async function getApi(path){const r=await fetch('/api/'+path);const v=await r.json();if(!r.ok)throw Error(v.error||'读取失败');return v;}
