'use strict';
// Local-only ledger; no filename, audio, user account, or external service.
(function(root){
  const PREFIX='fripon-music:journey:v1:',DAY_CAP=1200000,HISTORY=400;
  const QUESTS=[
    ['warmup','Échauffement','Écouter 30 secondes','ms',30000,10,'◷'],
    ['focus','Une piste à la fois','Isoler une piste pendant 15 secondes','solo',15000,15,'◎'],
    ['loop','Dans la boucle','Écouter en boucle A–B pendant 20 secondes','loop',20000,15,'↻'],
    ['slow','À ton rythme','Écouter à vitesse réduite pendant 15 secondes','slow',15000,15,'≋'],
    ['minute','Une minute pour toi','Atteindre une minute d’écoute active','ms',60000,20,'✦'],
    ['export','À emporter','Exporter un mix après 30 s d’écoute','exported',1,10,'↓']
  ].map(([id,name,desc,field,target,xp,icon])=>({id,name,desc,field,target,xp,icon}));
  const RANKS=[['Grain sonore','·',0],['Apprenti mixeur','◉',100],['Explorateur sonore','✺',250],['Architecte du son','◈',500],['Maestro du studio','✦',1000],['Légende Fripon','✶',2000]].map(([name,icon,xp])=>({name,icon,xp}));
  const BADGES=[
    ['start','Premier déclic','1 min d’écoute au total','✦',s=>s.totalMs>=60000],
    ['five','Oreille attentive','5 min d’écoute au total','◎',s=>s.totalMs>=300000],
    ['twenty','Rituel sonore','20 min d’écoute au total','◷',s=>s.totalMs>=1200000],
    ['loop','Maître de la boucle','Terminer la quête de boucle','↻',s=>Object.values(s.days).some(d=>d.loop>=20000)],
    ['solo','Chasseur de pistes','Terminer la quête d’isolation','◈',s=>Object.values(s.days).some(d=>d.solo>=15000)],
    ['slow','En finesse','Terminer la quête vitesse réduite','≋',s=>Object.values(s.days).some(d=>d.slow>=15000)],
    ['export','Mix signé','Exporter après 30 s d’écoute','↓',s=>Object.values(s.days).some(d=>d.exported)],
    ['streak','Triplé studio','3 jours actifs de suite','Ⅲ',s=>s.bestStreak>=3],
    ['week','Tempo de semaine','3 jours actifs dans une semaine','✺',s=>Object.values(s.days).some(d=>d.weekBonus)]
  ].map(([id,name,desc,icon,test])=>({id,name,desc,icon,test}));
  const clamp=(n,max)=>typeof n==='number'&&Number.isFinite(n)?Math.min(max,Math.max(0,Math.floor(n))):0;
  const dayKey=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
  function parseDay(k){if(!/^\d{4}-\d{2}-\d{2}$/.test(k))return null;const d=new Date(k+'T12:00:00');return Number.isNaN(d.getTime())||dayKey(d)!==k?null:d}
  function shift(k,n){const d=parseDay(k);if(!d)return k;d.setDate(d.getDate()+n);return dayKey(d)}
  function weekKeys(k){const d=parseDay(k);if(!d)return [];const monday=shift(k,-((d.getDay()+6)%7));return Array.from({length:7},(_,i)=>shift(monday,i))}
  const blankDay=()=>({ms:0,solo:0,loop:0,slow:0,exported:false,weekBonus:false});
  const empty=()=>({version:1,totalMs:0,xp:0,bestStreak:0,days:{},badges:[]});
  const active=d=>Boolean(d&&d.ms>=60000);
  const completed=d=>QUESTS.filter(q=>Number(d[q.field])>=q.target);
  const dayReward=d=>Math.min(10,Math.floor(d.ms/60000))*5+completed(d).reduce((sum,q)=>sum+q.xp,0)+(d.weekBonus?30:0);
  function streak(s,key){let cur=active(s.days[key])?key:shift(key,-1),n=0;while(n<HISTORY&&active(s.days[cur])){n++;cur=shift(cur,-1)}return n}
  function sanitize(raw,key){
    if(!raw||raw.version!==1||typeof raw!=='object')return empty();const s=empty();
    s.totalMs=clamp(raw.totalMs,Number.MAX_SAFE_INTEGER);s.xp=clamp(raw.xp,Number.MAX_SAFE_INTEGER);s.bestStreak=clamp(raw.bestStreak,100000);
    const oldest=shift(key,1-HISTORY);
    if(raw.days&&typeof raw.days==='object')for(const date of Object.keys(raw.days).filter(d=>d>=oldest&&d<=key&&parseDay(d)).sort().slice(-HISTORY)){
      const d=raw.days[date];if(!d||typeof d!=='object')continue;const ms=clamp(d.ms,DAY_CAP);
      s.days[date]={ms,solo:clamp(d.solo,ms),loop:clamp(d.loop,ms),slow:clamp(d.slow,ms),exported:d.exported===true&&ms>=30000,weekBonus:d.weekBonus===true&&ms>=60000};
    }
    s.badges=Array.isArray(raw.badges)?BADGES.filter(b=>raw.badges.includes(b.id)).map(b=>b.id):[];return s;
  }
  const none=()=>({xp:0,badges:[],quests:[]});
  class Ledger{
    constructor(storage=null,mode='local',clock=()=>new Date()){this.storage=storage;this.available=Boolean(storage);this.memory={};this.clock=clock;this.mode=mode==='demo'?'demo':'local';this.state=this.load()}
    today(){return dayKey(this.clock())}
    load(){if(this.memory[this.mode])return this.memory[this.mode];try{return sanitize(JSON.parse(this.storage?.getItem(PREFIX+this.mode)||'null'),this.today())}catch{this.available=false;return empty()}}
    setMode(mode){mode=mode==='demo'?'demo':'local';if(this.mode===mode)return;this.save();this.mode=mode;this.state=this.load()}
    save(){this.memory[this.mode]=this.state;try{if(!this.storage)return false;this.storage.setItem(PREFIX+this.mode,JSON.stringify(this.state));this.available=true;return true}catch{this.available=false;return false}}
    reset(){this.state=empty();this.save()}
    prune(k){const oldest=shift(k,1-HISTORY);for(const d of Object.keys(this.state.days))if(d<oldest||d>k||!parseDay(d))delete this.state.days[d]}
    record(ms,flags={}){
      const delta=clamp(ms,500);if(!delta)return none();const key=this.today();this.prune(key);
      const s=this.state,d=s.days[key]??(s.days[key]=blankDay()),added=Math.min(delta,DAY_CAP-d.ms);if(!added)return none();
      const before=dayReward(d),prior=completed(d).map(q=>q.id);
      d.ms+=added;s.totalMs=Math.min(Number.MAX_SAFE_INTEGER,s.totalMs+added);
      for(const field of ['solo','loop','slow'])if(flags[field]===true)d[field]+=added;
      return this.finish(key,before,prior);
    }
    export(){
      const key=this.today(),d=this.state.days[key];if(!d||d.ms<30000||d.exported)return none();
      const before=dayReward(d),prior=completed(d).map(q=>q.id);d.exported=true;return this.finish(key,before,prior);
    }
    finish(key,before,prior){
      const s=this.state,d=s.days[key],week=weekKeys(key);
      if(week.filter(k=>active(s.days[k])).length>=3&&!week.some(k=>s.days[k]?.weekBonus))d.weekBonus=true;
      const xp=Math.max(0,dayReward(d)-before);s.xp=Math.min(Number.MAX_SAFE_INTEGER,s.xp+xp);s.bestStreak=Math.max(s.bestStreak,streak(s,key));
      const badges=BADGES.filter(b=>!s.badges.includes(b.id)&&b.test(s)).map(b=>b.id);s.badges.push(...badges);
      return {xp,badges,quests:completed(d).filter(q=>!prior.includes(q.id)).map(q=>q.id)};
    }
    summary(){
      const key=this.today(),s=this.state,d=s.days[key]||blankDay(),week=weekKeys(key);
      let i=0;for(let n=1;n<RANKS.length;n++)if(s.xp>=RANKS[n].xp)i=n;
      const rank=RANKS[i],next=RANKS[i+1]||null;
      return {key,mode:this.mode,d,week:week.map(date=>({date,active:active(s.days[date]),today:date===key})),weekCount:week.filter(k=>active(s.days[k])).length,streak:streak(s,key),bestStreak:s.bestStreak,xp:s.xp,totalMs:s.totalMs,rank,next,level:i+1,badges:[...s.badges],rankPct:next?100*(s.xp-rank.xp)/(next.xp-rank.xp):100};
    }
  }
  const api={Ledger,QUESTS,RANKS,BADGES,dayKey,weekKeys,DAY_CAP,PREFIX};
  if(typeof module==='object'&&module.exports)module.exports=api;else root.FriponJourney=api;
})(typeof globalThis==='undefined'?this:globalThis);
