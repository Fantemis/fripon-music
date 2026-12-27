'use strict';
const $ = id => document.getElementById(id);
const meta = {vocals:['Voix','#c0f66c'],drums:['Batterie','#ffc27e'],bass:['Basse','#83a9ff'],piano:['Piano','#e2a2ff'],guitar:['Guitare','#ff8d97'],other:['Autres','#5cddd0']};
const isDemoSite = document.body.dataset.publicDemo==='true' || location.hostname.endsWith('.github.io') || new URLSearchParams(location.search).has('demo');
const api = '/api/projects';
let ctx, masterNode, tracks = [], currentJob = null, offset = 0, startTime = 0, duration = 0, playing = false, frame, poll, token=0, exporting=false, playRequest=0, wantPlaying=false, rate=1, loopEnabled=false, loopA=0, loopB=0;
const fmt = s => `${Math.floor(Math.max(0,s)/60)}:${String(Math.floor(Math.max(0,s)%60)).padStart(2,'0')}`;
const element = (tag, cls, text) => {const e=document.createElement(tag); if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e};
// Separate local and demo ledgers, updated by the Web Audio transport.
let storage=null;try{storage=window.localStorage}catch{}
const journey=new FriponJourney.Ledger(storage,isDemoSite?'demo':'local');
let lastAudioSample=null,lastJourneyRender=0,journeyTimer=null,journeyDirty=false;
const journeyVisible=()=>!$('journeyPanel').classList.contains('hidden');
function practiceText(ms){const sec=Math.floor(ms/1000);return sec>=60?Math.floor(sec/60)+' min '+String(sec%60).padStart(2,'0')+' s':sec+' s'}
function renderJourney(){
  const view=journey.summary(),d=view.d;
  $('navXp').textContent=view.xp+' XP';$('navRank').textContent='Niv. '+view.level+' · '+view.rank.name;
  if(!journeyVisible())return;
  $('journeyProfile').textContent=view.mode==='demo'?'PARCOURS DÉMO':'PARCOURS LOCAL';
  $('rankIcon').textContent=view.rank.icon;$('rankLevel').textContent=String(view.level).padStart(2,'0');$('rankName').textContent=view.rank.name;$('journeyXp').textContent=view.xp+' XP';
  $('rankNext').textContent=view.next?(view.next.xp-view.xp)+' XP vers '+view.next.name:'Dernier rang atteint';$('rankProgress').value=view.rankPct;
  $('rankHint').textContent=view.next?'Gagne de l’expérience en écoutant, pas en cliquant.':'Tu peux continuer à explorer à ton rythme.';
  $('totalPractice').textContent=practiceText(view.totalMs);$('streakValue').textContent=view.streak+' j';$('bestStreak').textContent='Record : '+view.bestStreak+' j';
  $('todayPractice').textContent=practiceText(d.ms)+' aujourd’hui';
  $('questList').replaceChildren();let done=0;
  for(const q of FriponJourney.QUESTS){
    const value=Math.min(q.target,Number(d[q.field])),complete=value>=q.target;if(complete)done++;
    const card=element('article','quest-row'+(complete?' done':'')),icon=element('span','quest-icon',complete?'✓':q.icon);icon.setAttribute('aria-hidden','true');
    const body=element('div'),progress=element('progress');progress.max=q.target;progress.value=value;progress.setAttribute('aria-label',q.name);
    body.append(element('h4','',q.name),element('p','',q.desc),progress);
    const reward=element('div','quest-reward',complete?'✓ +'+q.xp+' XP':'+'+q.xp+' XP');reward.append(element('small','',q.field==='exported'?(value?'1/1':'0/1'):Math.floor(value/1000)+'/'+q.target/1000+' s'));
    card.append(icon,body,reward);$('questList').append(card);
  }
  $('questCount').textContent=done+'/'+FriponJourney.QUESTS.length;$('weekDays').replaceChildren();
  view.week.forEach((day,i)=>{
    const chip=element('div','week-day'+(day.active?' active':'')+(day.today?' today':''));
    const name=['Lun','Mar','Mer','Jeu','Ven','Sam','Dim'][i];
    chip.append(element('span','',name),element('i','',day.active?'✓':day.date.slice(-2)));
    chip.setAttribute('aria-label',name+' '+day.date+(day.today?' · aujourd’hui':'')+(day.active?' · jour actif':' · non validé'));$('weekDays').append(chip);
  });
  $('weekProgress').value=Math.min(3,view.weekCount);$('weekText').textContent=view.weekCount>=3?'Objectif atteint · +30 XP':view.weekCount+' / 3 jours actifs';
  $('comebackText').textContent=view.streak>0?'Joli rythme ! Une minute d’écoute active valide ta journée.':view.bestStreak>0?'Une pause ne retire aucun XP ni trophée. Prêt pour un nouveau départ ?':'Une minute d’écoute active valide ta journée. Reviens quand tu en as envie.';
  $('badgeList').replaceChildren();
  for(const b of FriponJourney.BADGES){
    const unlocked=view.badges.includes(b.id),card=element('article','trophy'+(unlocked?' unlocked':''));
    const icon=element('span','trophy-icon',b.icon);icon.setAttribute('aria-hidden','true');
    const body=element('div');body.append(element('h4','',b.name),element('p','',b.desc),element('small','',unlocked?'Débloqué ✓':'À débloquer'));
    card.append(icon,body);$('badgeList').append(card);
  }
  $('badgeCount').textContent=view.badges.length+'/'+FriponJourney.BADGES.length;
  $('journeyPrivacy').textContent=(view.mode==='demo'?'Ce parcours démo reste distinct de ton parcours réel. ':'')+(journey.available?'Le parcours est enregistré dans ce navigateur uniquement. ':'Stockage indisponible : la progression reste en mémoire pour cette visite. ')+'Les rangs récompensent l’utilisation du studio et ne mesurent pas ton niveau musical.';
}
function saveJourney(){if(journeyDirty){journey.save();journeyDirty=false}}
function journeyCelebrate(reward,previousRank){
  if(!reward.xp&&!reward.badges.length)return;
  const view=journey.summary(),quest=FriponJourney.QUESTS.find(q=>reward.quests.includes(q.id)),badge=FriponJourney.BADGES.find(b=>reward.badges.includes(b.id));
  const message=(view.rank.name!==previousRank?'Nouveau rang : '+view.rank.name:quest?'Mission réussie : '+quest.name:badge?'Trophée : '+badge.name:'Progression studio')+(reward.xp?' · +'+reward.xp+' XP':'');
  $('journeyToast').textContent=message;$('journeyToast').classList.remove('hidden');clearTimeout(journeyTimer);journeyTimer=setTimeout(()=>$('journeyToast').classList.add('hidden'),4200);saveJourney();renderJourney();
}
function activeTracks(pos){const solo=tracks.some(t=>t.solo);return tracks.filter(t=>t.source&&t.buffer.duration>pos&&!t.muted&&(!solo||t.solo)&&t.volume>0)}
function sampleJourney(force=false){
  if(!playing||!ctx||ctx.state!=='running'||document.visibilityState!=='visible'){lastAudioSample=null;return}
  const now=ctx.currentTime;
  if(lastAudioSample===null){lastAudioSample=Math.max(startTime,now);return}
  const elapsed=now-lastAudioSample;if(!force&&elapsed<.2)return;
  const sampleStart=lastAudioSample;lastAudioSample=Math.max(startTime,now);
  // Long intervals, muted transport and background time are never rewarded.
  if(elapsed<=0||elapsed>.5||+$('masterGain').value<=0)return;
  const midOffset=offset+Math.max(0,((sampleStart+now)/2)-startTime)*rate;
  const mid=loopEnabled&&midOffset>=loopB?loopA+(midOffset-loopB)%(loopB-loopA):midOffset;
  const audible=activeTracks(mid);if(!audible.length)return;
  const prev=journey.summary().rank.name,reward=journey.record(elapsed*1000,{solo:audible.length===1,loop:loopEnabled,slow:rate<1});
  journeyDirty=true;journeyCelebrate(reward,prev);
  if(Date.now()-lastJourneyRender>=1000){lastJourneyRender=Date.now();saveJourney();renderJourney()}
}
function setJourneyMode(mode){saveJourney();journey.setMode(mode);lastAudioSample=null;renderJourney()}
function showJourney(on){
  $('studioLayout').classList.toggle('hidden',on);$('journeyPanel').classList.toggle('hidden',!on);$('openStudio').setAttribute('aria-pressed',String(!on));$('openJourney').setAttribute('aria-pressed',String(on));
  saveJourney();renderJourney();if(on)$('journeyTitle').focus({preventScroll:true});
}
$('openStudio').onclick=()=>showJourney(false);$('openJourney').onclick=()=>showJourney(true);
$('practiceNow').onclick=()=>{showJourney(false);$('openStudio').focus();$('openStudio').scrollIntoView({block:'nearest'})};
$('resetJourney').onclick=()=>{if(confirm('Réinitialiser uniquement ce parcours ? Les projets audio et l’autre parcours ne seront pas modifiés.')){lastAudioSample=null;journey.reset();journeyDirty=false;renderJourney()}};
document.addEventListener('visibilitychange',()=>{lastAudioSample=null;saveJourney();if(document.visibilityState==='visible')renderJourney()});
window.addEventListener('pagehide',saveJourney);
function show(which) {for(const id of ['blank','progressBox','mixer']) $(id).classList.toggle('hidden', id!==which);document.body.classList.toggle('session-open',which!=='blank')}
function report(text) {$('mixInfo').textContent=text}
async function request(url, options) {const r=await fetch(url,options); if(r.status===401&&!isDemoSite){location.assign('/auth/login');throw Error('Session expirée.')} if(!r.ok){const json=await r.json().catch(()=>({})); throw Error(typeof json.detail==='string'?json.detail:`Erreur HTTP ${r.status}`)}return r.status===204?null:r.json()}
function audioContext(){if(!ctx){const AC=window.AudioContext||window.webkitAudioContext;if(!AC)throw Error('Web Audio non disponible sur ce navigateur.');ctx=new AC();masterNode=ctx.createGain();masterNode.gain.value=+$('masterGain').value;masterNode.connect(ctx.destination)}return ctx}
function position(){
  if(!playing)return offset;
  const p=offset+Math.max(0,ctx.currentTime-startTime)*rate;
  return loopEnabled&&p>=loopB?loopA+(p-loopB)%(loopB-loopA):Math.min(duration,p);
}
function loopLimit(){return tracks.length?Math.min(...tracks.map(t=>t.buffer.duration)):duration}
function markerFmt(s){const tenths=Math.floor(s*10);return fmt(tenths/10)+','+(tenths%10)}
function displayLoop(){
  $('timeA').textContent=markerFmt(loopA);$('timeB').textContent=markerFmt(loopB);
  $('loopToggle').setAttribute('aria-pressed',String(loopEnabled));
  $('loopToggle').disabled=loopB-loopA<.25;
  $('seek').style.setProperty('--loop-start',duration?100*loopA/duration+'%':'0%');
  $('seek').style.setProperty('--loop-end',duration?100*loopB/duration+'%':'100%');
  $('seek').classList.toggle('loop-active',loopEnabled);
}
function restartAt(target){
  const was=playing||wantPlaying;pause();offset=Math.min(duration,Math.max(0,target));updateClock();if(was)play();
}
function resetPractice(){
  rate=1;$('speed').value='1';loopEnabled=false;loopA=0;loopB=loopLimit();$('loopHint').textContent='Place la tête de lecture puis fixe A et B.';displayLoop();
}
function stopSources(){for(const t of tracks){if(t.source){try{t.source.stop()}catch{}t.source.disconnect();t.source=null}}}
function pause(){sampleJourney(true);lastAudioSample=null;saveJourney();wantPlaying=false;++playRequest;offset=position();playing=false;stopSources();cancelAnimationFrame(frame);$('play').textContent='▶';$('play').setAttribute('aria-label','Lire');updateClock()}
function updateClock(){cancelAnimationFrame(frame);sampleJourney();const p=position();$('current').textContent=fmt(p);$('seek').value=duration?String(Math.round(p/duration*1000)):'0';for(const t of tracks)draw(t,p);if(playing){if(p>=duration){pause();offset=0;updateClock()}else frame=requestAnimationFrame(updateClock)}}
function applyMix(){
  const solo=tracks.some(t=>t.solo);let count=0;
  for(const t of tracks){
    const audible=!t.muted&&(!solo||t.solo);if(audible&&t.volume>0)count++;
    t.gain.gain.setTargetAtTime(audible?t.volume:0,ctx.currentTime,.012);
    t.row.classList.toggle('dim',!audible);
    t.muteBtn.setAttribute('aria-pressed',String(t.muted));t.soloBtn.setAttribute('aria-pressed',String(t.solo));
    t.gainLabel.textContent=Math.round(t.volume*100)+'%';
  }
  $('audibleCount').textContent=count+' / '+tracks.length+' audibles';
  for(const btn of document.querySelectorAll('[data-preset]')){
    const name=btn.dataset.preset;
    const active=tracks.length>0&&tracks.every(t=>!t.solo&&t.muted===(name==='instrumental'?t.name==='vocals':name==='vocals'?t.name!=='vocals':false));
    btn.setAttribute('aria-pressed',String(active));
  }
}
function setPreset(name){
  for(const t of tracks){t.solo=false;t.muted=name==='instrumental'?t.name==='vocals':name==='vocals'?t.name!=='vocals':false}
  applyMix();
}
async function play(){
  if(!tracks.length||playing||wantPlaying)return;
  wantPlaying=true;const mine=++playRequest;
  try{
    const ac=audioContext();await ac.resume();
    if(mine!==playRequest||!tracks.length)return;
    if(loopEnabled&&(offset<loopA||offset>=loopB))offset=loopA;
    else if(offset>=duration)offset=0;
    startTime=ac.currentTime+.05;
    for(const t of tracks){
      if(offset>=t.buffer.duration)continue;
      const source=ac.createBufferSource();source.buffer=t.buffer;source.playbackRate.value=rate;
      if(loopEnabled){source.loop=true;source.loopStart=loopA;source.loopEnd=loopB}
      source.connect(t.gain);source.start(startTime,offset);t.source=source;
    }
    lastAudioSample=startTime;playing=true;wantPlaying=false;$('play').textContent='Ⅱ';$('play').setAttribute('aria-label','Pause');updateClock();
  }catch(e){if(mine===playRequest){pause();report(e.message)}}
}
function dispose(){pause();for(const t of tracks)t.gain.disconnect();tracks=[];offset=0;duration=0;resetPractice();$('tracks').replaceChildren()}
function peakArray(buffer){const n=128,result=[];const a=buffer.getChannelData(0);const step=Math.max(1,Math.floor(a.length/n));for(let i=0;i<n;i++){let p=0;const end=Math.min(a.length,(i+1)*step);for(let j=i*step;j<end;j+=Math.max(1,Math.floor(step/160)))p=Math.max(p,Math.abs(a[j]));result.push(p)}const max=Math.max(.01,...result);return result.map(x=>Math.max(.05,x/max))}
function draw(t,p){const cv=t.canvas, w=cv.width,h=cv.height,c=cv.getContext('2d');c.clearRect(0,0,w,h);const spacing=w/t.peaks.length;for(let i=0;i<t.peaks.length;i++){c.fillStyle=t.color;c.globalAlpha=(i/t.peaks.length <=p/duration)?1:.35;const size=t.peaks[i]*(h-6);c.fillRect(i*spacing,(h-size)/2,Math.max(1,spacing-1),size)}c.globalAlpha=1}
function action(label,title){const b=element('button','action',label);b.type='button';b.title=title;b.setAttribute('aria-label',title);return b}
function addTrack(name,buffer,download){const [label,color]=meta[name];const ac=audioContext();const row=element('div','track');row.style.setProperty('--track-color',color);
 const nameDiv=element('div','trackname');nameDiv.append(element('i','dot'),element('span','',label));const canvas=element('canvas','wave');canvas.width=400;canvas.height=44;canvas.setAttribute('aria-label',`Forme d'onde : ${label}`);canvas.setAttribute('role','img');canvas.title='Cliquer sur la forme d’onde pour se déplacer';canvas.addEventListener('click',e=>{const rect=canvas.getBoundingClientRect();restartAt((e.clientX-rect.left)/rect.width*duration)});
 const vol=element('div','track-volume');const range=element('input');Object.assign(range,{type:'range',min:'0',max:'1',step:'.01',value:'1'});range.setAttribute('aria-label',`Volume ${label}`);const gainLabel=element('span','gainLabel','100%');vol.append(range,gainLabel);
 const actions=element('div','actions');const soloBtn=action('S',`Solo ${label}`),muteBtn=action('M',`Mute ${label}`),dl=action('↓',`Télécharger ${label}`);soloBtn.setAttribute('aria-pressed','false');muteBtn.setAttribute('aria-pressed','false');actions.append(soloBtn,muteBtn,dl);row.append(nameDiv,canvas,vol,actions);$('tracks').append(row);
 const gain=ac.createGain();gain.connect(masterNode);const t={name,buffer,volume:1,solo:false,muted:false,gain,source:null,row,gainLabel,soloBtn,muteBtn,color,canvas,peaks:peakArray(buffer),range};tracks.push(t);range.oninput=()=>{t.volume=+range.value;applyMix()};soloBtn.onclick=()=>{t.solo=!t.solo;applyMix()};muteBtn.onclick=()=>{t.muted=!t.muted;applyMix()};dl.onclick=()=>download?window.location.assign(download):saveWav(buffer,name+'-test.wav');draw(t,0)}
function wavBlob(buffer){const channels=Math.min(buffer.numberOfChannels,2), bytes=buffer.length*channels*2, arr=new ArrayBuffer(44+bytes),v=new DataView(arr);const str=(i,s)=>{for(let j=0;j<s.length;j++)v.setUint8(i+j,s.charCodeAt(j))};str(0,'RIFF');v.setUint32(4,36+bytes,true);str(8,'WAVE');str(12,'fmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,channels,true);v.setUint32(24,buffer.sampleRate,true);v.setUint32(28,buffer.sampleRate*channels*2,true);v.setUint16(32,channels*2,true);v.setUint16(34,16,true);str(36,'data');v.setUint32(40,bytes,true);const data=Array.from({length:channels},(_,c)=>buffer.getChannelData(c));let p=44;for(let i=0;i<buffer.length;i++)for(let c=0;c<channels;c++){const x=Math.max(-1,Math.min(1,data[c][i]));v.setInt16(p,x<0?x*32768:x*32767,true);p+=2}return new Blob([arr],{type:'audio/wav'})}
function saveWav(buffer,name){const url=URL.createObjectURL(wavBlob(buffer));const a=element('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),60000)}
async function exportMix(){if(!tracks.length||exporting)return;exporting=true;const exportToken=token,exportAudible=+$('masterGain').value>0&&tracks.some(t=>!t.muted&&(!tracks.some(x=>x.solo)||t.solo)&&t.volume>0);$('export').disabled=true;report('Préparation du mix WAV…');try{const solo=tracks.some(t=>t.solo),sr=ctx.sampleRate,offline=new OfflineAudioContext(2,Math.ceil(duration*sr),sr);const master=offline.createGain();master.gain.value=+$('masterGain').value;master.connect(offline.destination);for(const t of tracks){if(t.muted||(solo&&!t.solo))continue;const s=offline.createBufferSource();s.buffer=t.buffer;const g=offline.createGain();g.gain.value=t.volume;s.connect(g).connect(master);s.start()}const mixed=await offline.startRendering();let peak=0;for(let c=0;c<mixed.numberOfChannels;c++){const data=mixed.getChannelData(c);for(let n=0;n<data.length;n++)peak=Math.max(peak,Math.abs(data[n]))}if(peak>1){for(let c=0;c<mixed.numberOfChannels;c++){const data=mixed.getChannelData(c);for(let n=0;n<data.length;n++)data[n]/=peak}}saveWav(mixed,'fripon-music-mix.wav');if(exportToken===token&&exportAudible&&peak>0){const prev=journey.summary().rank.name,reward=journey.export();journeyDirty=true;journeyCelebrate(reward,prev);saveJourney();renderJourney()}report('Mix WAV exporté · durée entière, vitesse originale.')}catch(e){report(`Export impossible : ${e.message}`)}finally{exporting=false;$('export').disabled=false}}
function readyTitle(title,reference){setJourneyMode(currentJob?'local':'demo');$('songTitle').textContent=title;$('sourceLink').classList.add('hidden');if(reference){$('sourceLink').href=reference;$('sourceLink').classList.remove('hidden')}$('duration').textContent=fmt(duration);$('trackBadge').textContent=`${tracks.length} PISTES`;resetPractice();show('mixer');applyMix();updateClock()}
async function loadProject(job){const mine=++token;clearTimeout(poll);dispose();currentJob=job;setJourneyMode('local');
 if(job.status!=='ready'){show('progressBox');$('progressTitle').textContent=job.name;$('progress').value=job.progress;$('progressMessage').textContent=job.message;if(job.status!=='error')poll=setTimeout(async()=>{try{const next=await request(api+'/'+job.id);if(mine===token){await refresh();await loadProject(next)}}catch(e){if(mine===token)$('progressMessage').textContent=e.message}},1200);return}
 show('progressBox');$('progressTitle').textContent=job.name;$('progress').value=0;$('progressMessage').textContent='Chargement des pistes audio…';try{const ac=audioContext();for(const [index,name] of job.stems.entries()){const url=api+'/'+job.id+'/stems/'+name,r=await fetch(url);if(r.status===401){location.replace('/auth/login');throw Error('Session expirée.')}if(!r.ok)throw Error('Piste indisponible : '+name);const buffer=await ac.decodeAudioData(await r.arrayBuffer());if(mine!==token)return;duration=Math.max(duration,buffer.duration);addTrack(name,buffer,url+'?download=true');$('progress').value=(index+1)/job.stems.length*100}if(mine===token){readyTitle(job.name,job.reference);report('Solo / Mute · espace : lecture/pause · ←/→ : ±5 s. Export WAV sur toute la durée, à vitesse originale.')}}catch(e){if(mine===token)$('progressMessage').textContent=e.message}}
async function refresh(){if(isDemoSite)return;try{const jobs=await request(api);const list=$('projects');list.replaceChildren();if(!jobs.length)list.append(element('p','help','Aucun projet pour l’instant.'));for(const j of jobs){const row=element('div','project'),open=element('button','openProject'),name=element('strong','',j.name),info=element('small','',({ready:'Prêt',error:'Erreur',queued:'En attente',processing:'En cours'})[j.status]||j.status);open.append(name,info);open.onclick=()=>loadProject(j);const del=element('button','remove','×');del.title='Supprimer '+j.name;del.setAttribute('aria-label',del.title);del.disabled=['queued','processing'].includes(j.status);del.onclick=async()=>{if(!confirm('Supprimer ce projet et ses fichiers locaux ?'))return;try{await request(api+'/'+j.id,{method:'DELETE'});if(currentJob?.id===j.id){++token;dispose();currentJob=null;setJourneyMode(isDemoSite?'demo':'local');show('blank')}await refresh()}catch(e){$('formError').textContent=e.message}};row.append(open,del);list.append(row)}}catch(e){$('projects').textContent='Serveur local indisponible.'}}
function demo(){++token;clearTimeout(poll);dispose();currentJob=null;const ac=audioContext();duration=8;for(const [index,name] of ['vocals','drums','bass','other'].entries()){const buffer=ac.createBuffer(1,Math.round(duration*ac.sampleRate),ac.sampleRate),a=buffer.getChannelData(0);for(let i=0;i<a.length;i++){const t=i/ac.sampleRate,f=[480,95,110,760][index],phase=t%(index===1?.7:1.6+index*.17),env=Math.min(1,phase*18)*Math.max(0,1-phase/(index===1?.20:.95));a[i]=.14*Math.sin(2*Math.PI*f*t)*env}addTrack(name,buffer,null)}readyTitle('Signaux de test · console','');report('Signaux synthétiques · espace : lecture/pause · ←/→ : ±5 s. Export WAV à vitesse originale, sur toute la durée.') }
$('play').onclick=()=>(playing||wantPlaying)?pause():play();
$('stop').onclick=()=>{pause();offset=0;updateClock()};
$('seek').oninput=()=>restartAt(duration*(+$('seek').value)/1000);
$('speed').onchange=()=>{
  const was=playing||wantPlaying;pause();rate=+$('speed').value;if(was)play();
};
$('loopToggle').onclick=()=>{
  if(loopB-loopA<.25)return;
  const was=playing||wantPlaying;pause();loopEnabled=!loopEnabled;displayLoop();if(was)play();
};
function setMarker(which){
  const was=playing||wantPlaying;pause();const p=Math.min(offset,loopLimit());
  if(which==='A'&&p<=loopB-.25){loopA=p;$('loopHint').textContent='Point A défini.'}
  else if(which==='B'&&p>=loopA+.25){loopB=p;$('loopHint').textContent='Point B défini.'}
  else $('loopHint').textContent='Les points A et B doivent être espacés de 0,25 s minimum.';
  displayLoop();if(was)play();
}
$('markA').onclick=()=>setMarker('A');$('markB').onclick=()=>setMarker('B');
for(const btn of document.querySelectorAll('[data-preset]'))btn.onclick=()=>setPreset(btn.dataset.preset);
document.addEventListener('keydown',e=>{
  if(journeyVisible()||!tracks.length||e.repeat||e.ctrlKey||e.altKey||e.metaKey||e.target.closest('input,textarea,select,button,a,[contenteditable="true"]'))return;
  if(e.code==='Space'){e.preventDefault();(playing||wantPlaying)?pause():play()}
  else if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();restartAt(position()+(e.key==='ArrowLeft'?-5:5))}
});

$('masterGain').oninput=()=>{if(ctx)masterNode.gain.setTargetAtTime(+$('masterGain').value,ctx.currentTime,.015);$('masterPct').textContent=Math.round(+$('masterGain').value*100)+'%'};
$('resetMix').onclick=()=>{for(const t of tracks){t.volume=1;t.range.value='1';t.solo=false;t.muted=false}applyMix();$('masterGain').value='.8';$('masterGain').dispatchEvent(new Event('input'))};
$('export').onclick=exportMix;$('demoButton').onclick=()=>{try{demo()}catch(e){$('formError').textContent=e.message}};
const file=$('file'),drop=$('drop');file.onchange=()=>{$('fileName').textContent=file.files[0]?.name||'Dépose ton audio'};
for(const evt of ['dragenter','dragover'])drop.addEventListener(evt,e=>{e.preventDefault();drop.classList.add('dragover')});
for(const evt of ['dragleave','drop'])drop.addEventListener(evt,e=>{e.preventDefault();drop.classList.remove('dragover')});
drop.addEventListener('drop',e=>{if(isDemoSite)return;if(e.dataTransfer.files.length){file.files=e.dataTransfer.files;file.dispatchEvent(new Event('change'))}});
$('uploadForm').onsubmit=async e=>{e.preventDefault();if(isDemoSite)return;$('formError').textContent='';if(!file.files[0])return;if(file.files[0].size>100*1024*1024){$('formError').textContent='Fichier limité à 100 Mio.';return}$('submit').disabled=true;$('submit').textContent='Import en cours…';try{const data=new FormData(e.target);const job=await request(api,{method:'POST',body:data});e.target.reset();$('fileName').textContent='Dépose ton audio';await refresh();await loadProject(job)}catch(err){$('formError').textContent=err.message}finally{$('submit').disabled=false;$('submit').textContent='Séparer les pistes ↗'}};
$('logoutForm').onsubmit=async e=>{
  e.preventDefault();if(isDemoSite)return;
  pause();
  const button=e.target.querySelector('button');button.disabled=true;
  try{
    // Fetch sends the same-origin Origin header; keep no-referrer on OAuth pages.
    const response=await fetch('/auth/logout',{method:'POST',credentials:'same-origin',redirect:'manual'});
    if(response.type!=='opaqueredirect'&&!response.ok&&response.status!==401)throw Error('Déconnexion impossible.');
    location.replace('/auth/login');
  }catch(err){button.disabled=false;window.alert(err.message);}
};
window.addEventListener('pageshow',e=>{if(e.persisted&&!isDemoSite)location.reload()});
renderJourney();
if(isDemoSite){document.body.classList.add('demo-site');$('demoBanner').classList.remove('hidden');$('demoIntro').classList.remove('hidden');$('uploadForm').classList.add('hidden');$('demoButton').textContent='Recharger la session de test';$('modeBadge').textContent='● DÉMO PUBLIQUE';$('uploadForm').querySelectorAll('input,button').forEach(e=>e.disabled=true);$('submit').textContent='Réservé au propriétaire';$('projects').textContent='La démo ne stocke aucun fichier.';try{demo()}catch{}}else {$('logoutForm').classList.remove('hidden');refresh();}
