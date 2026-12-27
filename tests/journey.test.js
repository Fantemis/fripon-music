'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {Ledger,DAY_CAP,PREFIX,weekKeys}=require('../stemlab/static/journey.js');
const storage=()=>{const map=new Map();return {getItem:k=>map.get(k)||null,setItem:(k,v)=>map.set(k,v),map}};
const feed=(ledger,seconds,flags={})=>{let xp=0;for(let i=0;i<seconds*4;i++)xp+=ledger.record(250,flags).xp;return xp};
const clock=()=>new Date(2026,11,28,12);
test('XP from actual practice and one export after 30 seconds',()=>{
  const ledger=new Ledger(storage(),'demo',clock);
  assert.equal(ledger.summary().xp,0);assert.equal(ledger.export().xp,0);
  assert.equal(feed(ledger,15,{solo:true,slow:true}),30);assert.equal(feed(ledger,5,{loop:true}),0);assert.equal(feed(ledger,10,{loop:true}),10);assert.equal(feed(ledger,5,{loop:true}),15);
  assert.equal(ledger.export().xp,10);assert.equal(ledger.export().xp,0);assert.equal(feed(ledger,25),25);
  assert.equal(ledger.summary().xp,90);assert.equal(ledger.summary().streak,1);assert.ok(ledger.summary().badges.includes('start'));
});
test('caps sampling intervals, credits, and repeated events without duplicated XP',()=>{
  const ledger=new Ledger(storage(),'demo',clock);ledger.record(5000,{solo:true});assert.equal(ledger.summary().d.ms,500);
  assert.equal(ledger.record(NaN).xp,0);feed(ledger,1200,{solo:true,loop:true,slow:true});assert.equal(ledger.summary().d.ms,DAY_CAP);
  ledger.export();const xp=ledger.summary().xp;feed(ledger,300,{solo:true});assert.equal(ledger.summary().xp,xp);assert.equal(xp,135);
});
test('weekly challenge, day rollover, streak pauses and preserved XP',()=>{
  let date=clock();const ledger=new Ledger(storage(),'local',()=>date);
  assert.deepEqual(weekKeys('2026-12-28'),['2026-12-28','2026-12-29','2026-12-30','2026-12-31','2027-01-01','2027-01-02','2027-01-03']);
  for(let i=0;i<3;i++){date=new Date(2026,11,28+i,12);feed(ledger,60)}
  let view=ledger.summary();assert.equal(view.weekCount,3);assert.equal(view.streak,3);assert.equal(view.xp,135);assert.ok(view.badges.includes('streak'));assert.ok(view.badges.includes('week'));
  date=new Date(2026,11,31,12);feed(ledger,60);view=ledger.summary();assert.equal(view.xp,170);assert.equal(view.streak,4);
  date=new Date(2027,0,3,12);view=ledger.summary();assert.equal(view.streak,0);assert.equal(view.bestStreak,4);assert.equal(view.xp,170);
  date=new Date(2027,0,4,12);assert.equal(ledger.summary().weekCount,0);assert.equal(ledger.summary().d.ms,0);
});
test('profiles isolate and persist across reload, reset only selected profile',()=>{
  const store=storage(),ledger=new Ledger(store,'local',clock);feed(ledger,60);ledger.save();
  ledger.setMode('demo');assert.equal(ledger.summary().xp,0);feed(ledger,30);ledger.save();
  const reload=new Ledger(store,'demo',clock);assert.equal(reload.summary().xp,10);reload.reset();assert.equal(reload.summary().xp,0);
  reload.setMode('local');assert.equal(reload.summary().xp,35);assert.equal(JSON.parse(store.map.get(PREFIX+'local')).totalMs,60000);
});
test('corrupt and hostile stored values fail closed with bounded schema',()=>{
  const store=storage();store.setItem(PREFIX+'demo','not-json');assert.equal(new Ledger(store,'demo',clock).summary().xp,0);
  store.setItem(PREFIX+'demo','{"version":1,"xp":"<script>","totalMs":-99,"bestStreak":-1,"badges":["start","<img>"],"days":{"2026-12-28":{"ms":1000000000,"solo":1e100,"loop":-12,"slow":"wrong","exported":true},"2026-02-31":{"ms":99},"2099-01-01":{"ms":1},"__proto__":{"evil":true}}}');
  const view=new Ledger(store,'demo',clock).summary();assert.equal(view.xp,0);assert.equal(view.totalMs,0);assert.equal(view.d.ms,DAY_CAP);assert.equal(view.d.solo,DAY_CAP);assert.equal(view.d.loop,0);assert.deepEqual(view.badges,['start']);assert.equal({}.evil,undefined);
});
test('storage-denied keeps in-memory progress and exposes unavailable state',()=>{
  const deny={getItem(){throw Error('disabled')},setItem(){throw Error('disabled')}};
  const ledger=new Ledger(deny,'demo',clock);feed(ledger,30);assert.equal(ledger.save(),false);assert.equal(ledger.available,false);assert.equal(ledger.summary().xp,10);ledger.setMode('local');assert.equal(ledger.summary().xp,0);ledger.setMode('demo');assert.equal(ledger.summary().xp,10);
});
