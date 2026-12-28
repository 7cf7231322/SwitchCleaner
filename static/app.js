'use strict';
const $=id=>document.getElementById(id);
const csrf=document.querySelector('meta[name=csrf]').content;
let active='', cursor=0, busy=false, stateBusy=false, outputBusy=false, snapshot=null;
const names={unknown:'Inconnu',cisco2960:'Cisco Catalyst 2960 IOS',cisco:'Cisco',aruba:'HP / HPE / Aruba',dell:'Dell',huawei:'Huawei',juniper:'Juniper',dlink:'D-Link',netgear:'Netgear',tplink:'TP-Link'};
const msg=(text,bad=false)=>{$('message').textContent=text;$('message').className=bad?'danger-text':''};
async function api(url,data){
 const opt=data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(data)};
 const res=await fetch(url,opt);
 if(res.status===401){location.href='/login';throw Error('Session expirée');}
 if(!res.ok){let detail;try{detail=(await res.json()).error;}catch{}throw Error(detail||'Erreur HTTP '+res.status);}
 return res.json();
}
function choose(path){if(path!==active){$('command').value='';$('confirm').value='';}active=path;cursor=0;snapshot=null;$('terminal').textContent='';$('active').textContent=path||'Aucune console sélectionnée';controls();poll();}
function controls(){
 const connected=!!active&&(!snapshot||snapshot.connected);
 $('disconnect').disabled=!active||busy;
 for(const id of ['capture','backup','command','confirm']) $(id).disabled=!connected||busy;
 $('vlan').disabled=$('reload').disabled=!connected||busy||!snapshot?.reset_active;
 $('phrases').textContent=active?['EFFACER','VLAN','REDEMARRER'].map((word,i)=>(i+1)+'. '+word+' '+active).join('\n'):'';
 $('promptHint').textContent=snapshot?.prompt||'';
 $('erase').disabled=!connected||busy||!snapshot?.backup_ok;
 document.querySelectorAll('[data-key],#sendform button').forEach(el=>el.disabled=!connected||busy);
}
async function refresh(){
 if(stateBusy)return;stateBusy=true;
 try{
 const s=await api('/api/state');$('status').textContent='Service en ligne';
 const select=$('port'),old=select.value;
 select.replaceChildren();
 for(const p of s.ports){const opt=document.createElement('option');opt.value=p.path;opt.textContent=p.path+' · '+p.description;select.append(opt);}
 if(s.ports.some(p=>p.path===old))select.value=old;
 $('connect').disabled=!s.ports.length||busy;
 $('consoles').replaceChildren();
 for(const con of s.consoles){const el=document.createElement('button');el.textContent=con.path+' · '+con.baud+' · '+(con.connected?'Connecté':'Hors ligne');if(con.path===active)el.className='selected';el.onclick=()=>choose(con.path);$('consoles').append(el);}
 if(!s.consoles.length)$('consoles').textContent='Aucune console ouverte.';
 if(active&&!s.consoles.some(c=>c.path===active))choose('');
 if(!active&&s.consoles.length)choose(s.consoles[0].path);
 $('backups').replaceChildren();
 for(const name of s.backups){const a=document.createElement('a');a.textContent=name;a.href='/api/backups/'+encodeURIComponent(name);$('backups').append(a);}
 if(!s.backups.length)$('backups').textContent='Aucune sauvegarde.';
 }catch(e){$('status').textContent='Service indisponible';msg(e.message,true);}finally{stateBusy=false;}
}
async function poll(){
 if(!active||outputBusy)return;outputBusy=true;const path=active,from=cursor;
 try{
 const data=await api('/api/output?path='+encodeURIComponent(path)+'&cursor='+from);
 if(active!==path)return;
 snapshot=data;cursor=data.cursor;
 const term=$('terminal'),follow=term.scrollHeight-term.scrollTop-term.clientHeight<80;
 if(data.truncated)term.textContent+='\n[Sortie antérieure tronquée]\n';
 // Text only: never interpret switch output as HTML or browser escape sequences.
 term.textContent+=data.output.replace(/\x1b\[[0-?]*[ -/]*[@-~]/g,'');
 if(term.textContent.length>500000)term.textContent=term.textContent.slice(-500000);
 if(follow)term.scrollTop=term.scrollHeight;
 $('profile').textContent=names[data.profile!=='unknown'?data.profile:data.hint]||'Inconnu';
 $('active').textContent=path+' · '+data.baud+' bauds'+(data.job?' · '+data.job:'');
 if(data.error)msg(data.error,true);
 controls();
 }catch(e){msg(e.message,true);}finally{outputBusy=false;}
}
async function action(callback){
 if(busy)return;busy=true;controls();
 try{await callback();}catch(e){msg(e.message,true);}finally{busy=false;controls();await refresh();await poll();}
}
$('refresh').onclick=refresh;
$('connect').onclick=()=>action(async()=>{const path=$('port').value;await api('/api/connect',{path,baud:Number($('baud').value),framing:$('framing').value});choose(path);msg('Console ouverte. Appuie sur Entrée pour afficher le prompt.');});
$('disconnect').onclick=()=>action(async()=>{await api('/api/disconnect',{path:active});choose('');msg('Console fermée.');});
function send(text){if(!active||busy)return;action(async()=>{await api('/api/send',{path:active,text});msg('');}).then(()=>$('command').focus());}
$('sendform').onsubmit=e=>{e.preventDefault();const x=$('command');send(x.value+($('enter').checked?'\r':''));x.value='';x.focus();};
for(const el of document.querySelectorAll('[data-key]'))el.onclick=()=>{let value=el.dataset.key;try{value=JSON.parse('"'+value+'"');}catch{}send(value);};
$('secret').onchange=()=>{$('command').type=$('secret').checked?'password':'text';};
$('clear').onclick=()=>{$('terminal').textContent='';};
$('capture').onclick=()=>action(async()=>{const r=await api('/api/capture',{path:active});msg('Capture enregistrée : '+r.file);});
$('backup').onclick=()=>action(async()=>{msg('Sauvegarde en cours… Attends le prompt.');const r=await api('/api/cisco-backup',{path:active});msg('Sauvegarde vérifiée : '+r.file);});
for(const step of ['erase','vlan','reload']) $(step).onclick=()=>action(async()=>{const r=await api('/api/erase',{path:active,action:step,confirmation:$('confirm').value});$('confirm').value='';msg(r.message);});
$('logout').onclick=async()=>{try{await api('/api/logout',{});location.href='/login';}catch(e){msg(e.message,true);}};
controls();refresh();setInterval(refresh,3500);setInterval(poll,650);
