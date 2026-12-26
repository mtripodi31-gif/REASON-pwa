const $=s=>document.querySelector(s), text=(s,v)=>{$(s).textContent=v}, esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=n=>n==null?'—':new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(Number(n));
let auth,user,state;
const embeddedBrowser=()=>/\b(CriOS|FxiOS)\b/.test(navigator.userAgent)?false:/(ChatGPT|FBAN|FBAV|Instagram|Line\/|GSA\/)/i.test(navigator.userAgent);
const ios=()=>/iPad|iPhone|iPod/.test(navigator.userAgent);


const ageSeconds=at=>{const ms=Date.parse(at||'');return Number.isFinite(ms)?Math.max(0,Math.floor((Date.now()-ms)/1000)):null};
function operationalAlerts(s){
  if(s.operational_health?.incidents)return s.operational_health.incidents.map(i=>({level:i.severity,message:i.message,id:i.dedupe_key}));
  const alerts=[],age=ageSeconds(s.snapshot?.at),heartbeat=ageSeconds(s.worker?.at);
  if(!s.credentials_configured)alerts.push({level:'critical',message:'Paper broker credentials are missing. Refresh and orders cannot operate.'});
  if(!s.worker_running)alerts.push({level:'critical',message:'Worker stopped or stale. Broker-held exits may remain active; conditional entries are not assured.'});
  if(s.worker_running&&heartbeat!==null&&heartbeat>25)alerts.push({level:'warning',message:'Worker heartbeat is aging ('+heartbeat+' seconds).'});
  if(age===null)alerts.push({level:'warning',message:'No broker snapshot available. Holdings and cash cannot be verified.'});
  else if(age>120)alerts.push({level:'warning',message:'Account snapshot is '+Math.floor(age/60)+' minutes old. Refresh before making decisions.'});
  if(s.control?.entries_paused!==false)alerts.push({level:'info',message:'New entries are paused; this does not cancel protective exits.'});
  if(s.control?.close_all)alerts.push({level:'warning',message:'Close-all was requested. Verify remaining positions and orders at the broker.'});
  if((s.errors||[]).some(e=>e.order_uncertain))alerts.push({level:'critical',message:'ORDER UNCERTAIN recorded. Reconcile the Alpaca client order ID before resuming.'});
  const last=(s.errors||[])[0];if(last)alerts.push({level:'warning',message:'Most recent recorded error: '+String(last.message||'Unknown error')});
  return alerts;
}
function drawOperations(s){
  const alerts=operationalAlerts(s);
  const h=s.operational_health||{};
  text('#desk-freshness','Server checked '+(h.server_time?new Date(h.server_time).toLocaleTimeString():new Date().toLocaleTimeString())+' · Worker heartbeat '+(h.worker_age_seconds??'unknown')+'s old · Snapshot '+(h.snapshot_age_seconds??'unknown')+'s old');
  $('#operational-alerts').innerHTML=alerts.map(a=>'<div class="row alert-'+esc(a.level)+'"><strong>'+esc(a.level.toUpperCase())+'</strong> · '+esc(a.message)+'</div>').join('')||'<p class="empty">No alerts detected in the latest server status. This does not guarantee broker or market availability.</p>';
}

function toast(v){text('#toast',v);$('#toast').hidden=false;setTimeout(()=>$('#toast').hidden=true,5000)}
async function api(path,body){if(!navigator.onLine)throw Error('Phone offline. Command was not sent.');if(!user)throw Error('Sign in first');const token=user.passkey?null:await timeout(user.getIdToken());const r=await fetch('/api/'+path,{signal:AbortSignal.timeout(30000),method:body===undefined?'GET':'POST',cache:'no-store',headers:{'X-Reason':'desk',...(token?{Authorization:'Bearer '+token}:{}),'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});const d=await r.json();if(r.status===401&&user?.passkey){user=null;state=null;$('#desk').hidden=true;$('#login').hidden=false;location.reload()}if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:JSON.stringify(d.detail||d));return d}
async function copy(d){const v=typeof d==='string'?d:JSON.stringify(d,null,2);try{await navigator.clipboard.writeText(v);toast('Copied')}catch{$('#card-input').value=v;$('#card-input').focus();$('#card-input').select();toast('Clipboard unavailable; text selected in the card field.')}}
function draw(s){
const active=s.active_card?.card;
text('#strategy',active&&Date.parse(active.expires_at)>Date.now()?'External card '+active.card_id+' until '+new Date(active.expires_at).toLocaleString():s.worker?.momentum_enabled?'Quantitative momentum · flat accounts only':'Momentum off · waiting for a card');
state=s;drawOperations(s);const snap=s.snapshot,a=snap?.account,paused=s.control?.entries_paused!==false;text('#connection',s.credentials_configured?'Paper credentials configured and bound to this account.':'Alpaca paper credentials are not configured.');text('#worker-status',s.worker_running?'Worker running':'WORKER STOPPED / STALE');text('#entry-status',paused?'New entries paused':'New entries enabled');text('#snapshot-time',snap?'Snapshot: '+new Date(snap.at).toLocaleString():'No account snapshot');text('#equity',money(a?.equity));text('#cash',money(a?.cash));text('#buying',a?.last_equity&&a.equity?money(a.equity-a.last_equity):'—');const pos=snap?.positions||[];$('#empty-holdings').hidden=pos.length>0;$('#holdings').innerHTML=pos.map(p=>`<tr><td>${esc(p.symbol)}</td><td>${esc(p.qty)}</td><td>${money(p.avg_entry_price)}</td><td>${money(p.market_value)}</td><td>${money(p.unrealized_pl)}</td></tr>`).join('');$('#orders').innerHTML=(snap?.orders||[]).map(o=>`<div class="row">${esc(o.side)} ${esc(o.qty)} ${esc(o.symbol)} · ${esc(o.status)}<small>${esc(o.client_order_id||'external order')} · ${esc(o.id)}</small></div>`).join('')||'<p class="empty">No orders in the last snapshot</p>';$('#fills').innerHTML=(s.fills||[]).map(f=>`<div class="row">${esc(String(f.side).toUpperCase())} ${esc(f.qty)} ${esc(f.symbol)} ${f.price?'@ '+money(f.price):''}<small>${esc(new Date(f.at).toLocaleString())} · ${esc(f.broker_order_id)}</small></div>`).join('')||'<p class="empty">No REASON fills recorded</p>';$('#drafts').innerHTML=(s.cards||[]).map(c=>`<div class="row"><strong>${esc(c.card.card_id)}</strong><small>${esc(c.status)} · ${esc(new Date(c.at).toLocaleString())}</small>${esc(c.card.assessment)}</div>`).join('')||'<p class="empty">No Trade Cards saved</p>';$('#events').innerHTML=(s.events||[]).map(e=>`<div class="row">${esc(e.message)}<small>${esc(new Date(e.at).toLocaleString())} · ${esc(e.kind)}</small></div>`).join('')||'<p class="empty">No worker activity recorded</p>';$('#errors').innerHTML=(s.errors||[]).map(e=>`<div class="row">${esc(e.message)}<small>${esc(e.at)} · ${esc(e.id)}${e.order_uncertain?' · ORDER UNCERTAIN':''}</small></div>`).join('')||'<p class="empty">No recorded connection errors</p>';text('#network',s.worker_running?'Signed in · Worker online':'Signed in · Worker offline')}
async function load(){draw(await api('status'))}
const commandIds=['refresh','packet','save','pause','resume','close-all'];
function networkControls(){const offline=!navigator.onLine;for(const id of commandIds){const el=$('#'+id);if(el){el.disabled=offline;el.title=offline?'Unavailable offline':''}}document.body.classList.toggle('data-stale',offline)}
// Poll server status only while the authenticated desk is visible. Never enqueue or replay commands.
setInterval(()=>{if(user&&!document.hidden&&navigator.onLine)load().catch(()=>{document.body.classList.add('data-stale');text('#desk-freshness','Status refresh failed · displayed data is stale');text('#network','Connection degraded · data is stale')})},30000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&user&&navigator.onLine)load().catch(()=>text('#desk-freshness','Status refresh failed · data may be stale'))});
$('#check-now').onclick=()=>action($('#check-now'),async()=>{await load()});
async function action(button,fn){button.disabled=true;button.setAttribute('aria-busy','true');try{await fn()}catch(e){toast(e.message)}finally{button.removeAttribute('aria-busy');button.disabled=!navigator.onLine}}
$('#refresh').onclick=()=>action($('#refresh'),async()=>{await api('refresh',{});await load()});
$('#packet').onclick=()=>action($('#packet'),async()=>{
  // Start the clipboard write during the tap, before Safari expires user activation.
  const packet=api('packet',{});
  if(window.ClipboardItem && navigator.clipboard?.write){
    const contents=packet.then(p=>new Blob([JSON.stringify(p)],{type:'text/plain'}));
    try{
      const item=new ClipboardItem({'text/plain':contents});
      await Promise.all([contents,navigator.clipboard.write([item])]);
      toast('Private packet copied')
    }catch{
      await contents;
      await copy(await packet)
    }
  }else await copy(await packet)
});
$('#save').onclick=()=>action($('#save'),async()=>{try{const r=await api('cards',JSON.parse($('#card-input').value));text('#result',r.status==='test_only'?'Test passed. No changes.':r.status.startsWith('duplicate')?'This exact card was already received.':'Card '+r.status+'. The paper worker will reconcile it.');await load()}catch(e){text('#result',e.message)}});

$('#pause').onclick=()=>action($('#pause'),async()=>{await api('control/pause',{});await load()});
$('#resume').onclick=()=>action($('#resume'),async()=>{await api('control/resume',{});await load()});
$('#close-all').onclick=()=>action($('#close-all'),async()=>{if(!confirm('Close every paper position and cancel REASON-owned orders? External/manual orders will not be canceled.'))return;await api('control/close-all',{});await load()});
$('#diagnostics').onclick=()=>copy({at:new Date().toISOString(),mode:'paper',worker_running:state?.worker_running,worker:state?.worker,control:state?.control,snapshot_at:state?.snapshot?.at,active_card:state?.active_card?.card?.card_id,errors:state?.errors||[]});

window.addEventListener('offline',()=>{text('#network','Phone offline · Data is stale');networkControls()});
window.addEventListener('online',()=>{networkControls();if(user)load().catch(e=>toast(e.message))});
function timeout(promise){
  let timer;
  return Promise.race([promise,new Promise((_,reject)=>{
    timer=setTimeout(()=>reject(Error('Connection timed out. Check your network and reload.')),15000)
  })]).finally(()=>clearTimeout(timer))
}
function failed(e){
  text('#network','Connection failed');
  text('#login-error',e.message+' Open directly in Safari and reload.');
}
async function start(){
  const [{initializeApp},sdk,r]=await Promise.all([
    import('https://www.gstatic.com/firebasejs/12.19.0/firebase-app.js'),
    import('https://www.gstatic.com/firebasejs/12.19.0/firebase-auth.js'),
    fetch('/api/config',{cache:'no-store'})
  ]);
  if(!r.ok)throw Error('REASON configuration unavailable.');
  const c=await r.json();
  auth=sdk.getAuth(initializeApp(c.firebase));
  try{await sdk.setPersistence(auth,sdk.browserLocalPersistence)}
  catch{try{await sdk.setPersistence(auth,sdk.browserSessionPersistence)}
    catch{await sdk.setPersistence(auth,sdk.inMemoryPersistence)}}
  googleSDK=sdk;
  $('#signin').onclick=()=>action($('#signin'),async()=>{
    if(embeddedBrowser())return failed(Error('Google blocks embedded sign-in.'));
    text('#login-error','');
    try{await sdk.signInWithPopup(auth,new sdk.GoogleAuthProvider())}
    catch(e){failed(Error(e.code||'Google sign-in failed. Allow popups.'))}
  });
  // Keep the boot deadline active through the first Firebase notification.
  let ready;
  const initialState=new Promise(resolve=>{ready=resolve});
  sdk.onAuthStateChanged(auth,async u=>{
    ready();
    user=u;
    if(!u){
      state=null;$('#desk').hidden=true;$('#login').hidden=false;
      text('#network',navigator.onLine?'Ready to sign in':'Phone offline');
      $('#signin').disabled=!navigator.onLine;
      return
    }
    try{
      text('#network','Checking private access…');
      const me=await api('me');
      await load();
      if(user!==u)return;
      text('#identity',me.email+' · Private paper account');
      $('#desk').hidden=false;$('#login').hidden=true;text('#login-error','')
    }catch(e){failed(e);$('#signin').disabled=false}
  },e=>{ready();failed(e)});
  await initialState
}
const deviceUser={passkey:true};
function decode(v){
  const b=atob(v.replace(/-/g,'+').replace(/_/g,'/'));
  return Uint8Array.from(b,c=>c.charCodeAt(0))
}
function encode(v){
  return btoa(String.fromCharCode(...new Uint8Array(v))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'')
}
async function keyRequest(path,body={}){
  const headers={'X-Reason':'desk','Content-Type':'application/json'};
  if(path==='enroll'||path==='remove')headers.Authorization='Bearer '+await timeout(user.getIdToken());
  const r=await fetch('/api/passkey/'+path,{method:'POST',headers,body:JSON.stringify(body),signal:AbortSignal.timeout(15000)});
  const data=await r.json();
  if(!r.ok)throw Error(data.detail||'Passkey request failed');
  return data
}
async function useKey(path){
  const opts=await keyRequest(path);
  const challenge=opts.challenge;
  opts.challenge=decode(challenge);
  if(opts.user)opts.user.id=decode(opts.user.id);
  const key=await navigator.credentials[path==='enroll'?'create':'get']({publicKey:opts});
  const response={clientDataJSON:encode(key.response.clientDataJSON)};
  for(const field of ['attestationObject','authenticatorData','signature','userHandle']){
    if(key.response[field])response[field]=encode(key.response[field])
  }
  const credential={id:key.id,rawId:encode(key.rawId),type:key.type,response,clientExtensionResults:{}};
  await keyRequest(path,{challenge,credential})
}
async function openDevice(){
  user=deviceUser;
  try{
    const me=await api('me');
    await load();
    text('#identity',me.email+' · Passkey');
    $('#manage-key').hidden=true;
    $('#desk').hidden=false;$('#login').hidden=true
  }catch(e){user=null;throw e}
}
$('#device-login').hidden=!window.PublicKeyCredential;
$('#device-login').onclick=()=>action($('#device-login'),async()=>{
  try{await useKey('login');location.reload()}
  catch(e){text('#login-error',e.name==='NotAllowedError'?'Canceled or no passkey. Use Google to set one up.':e.message)}
});
$('#enroll').onclick=()=>action($('#enroll'),async()=>{
  if(!confirm('Set up a passkey? This replaces the previous passkey and ends its session.'))return;
  await useKey('enroll');toast('Passkey ready. Sign out to try it.')
});
$('#remove-key').onclick=()=>action($('#remove-key'),async()=>{
  if(!confirm('Remove the REASON passkey and end its session?'))return;
  await keyRequest('remove');toast('Passkey removed')
});
$('#signout').onclick=()=>action($('#signout'),async()=>{
  if(user?.passkey)await keyRequest('logout');
  else await googleSDK.signOut(auth);
  location.reload()
});
let googleSDK;
async function boot(){
  try{
    const probe=await fetch('/api/me',{headers:{'X-Reason':'desk'},cache:'no-store',signal:AbortSignal.timeout(5000)});
    if(probe.ok){await openDevice();return}
  }catch{}
  await start()
}
timeout(boot()).catch(failed);

window.addEventListener('online',()=>{if(auth&&!user)$('#signin').disabled=false});
if('serviceWorker'in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});
networkControls();

// Session persistence uses durable local storage when available for Safari/PWA continuity; private API still re-verifies every token.
