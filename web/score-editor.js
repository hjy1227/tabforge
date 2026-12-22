/* Keyboard entry operates only on explicit user input, never OCR inference. */
let scoreCursor=null,digitBuffer='',lastDigit=0;
const editTools=document.createElement('div');editTools.id='score-tools';editTools.style.cssText='position:sticky;top:0;z-index:4';
editTools.innerHTML='<button id="addBar">追加小节</button> <button id="insertBefore">前插音符</button> <button id="insertAfter">后插音符</button> <button id="removeNote">删除音符</button> 输入时值 <select id="entryDuration"><option value="1">全音符</option><option value="2">二分</option><option selected value="4">四分</option><option value="8">八分</option><option value="16">十六分</option><option value="32">三十二分</option></select> <span id="entryHint">点击品位后输入数字；方向键移动，Delete 删除，Insert 插入</span>';
get('score').before(editTools);get('score').style.position='relative';
const cursorBox=document.createElement('div');cursorBox.style.cssText='position:absolute;pointer-events:none;border:1px solid #c29120;background:#ffe7a060;width:12px;height:16px;z-index:3;display:none';
document.body.append(cursorBox);
get('addBar').onclick=()=>reviewBridge?.addBar();
window.focusReviewNote=(mi,bi,string)=>{
 if(!editModel?.measures[mi]?.beats[bi])return;
 digitBuffer='';
 scoreCursor={mi,bi,string,insert:false};
 drawScoreCursor();
 const bounds=api.boundsLookup?.findMasterBarByIndex(mi)?.realBounds;
 if(!bounds)return;
 const top=get('score').getBoundingClientRect().top+bounds.y;
 const tools=editTools.offsetHeight;
 const offset=Math.max(tools+6,(window.innerHeight+tools-bounds.h)/2);
 window.scrollBy(0,top-offset);
};
function chooseInsert(after){if(!scoreCursor)return;digitBuffer='';scoreCursor.bi+=after?1:0;scoreCursor.insert=true;drawScoreCursor();}
get('insertBefore').onclick=()=>chooseInsert(false);get('insertAfter').onclick=()=>chooseInsert(true);
get('removeNote').onclick=()=>{pauseForEditing();if(scoreCursor&&!scoreCursor.insert)reviewBridge?.deleteNote(scoreCursor.mi,scoreCursor.bi,scoreCursor.string)};
function moveEntryCursor(c,key,count){
 if(key==='ArrowLeft'){
  if(!c.insert)c.insert=true;
  else if(c.bi>0){c.bi--;c.insert=false;}
 }else if(key==='ArrowRight'){
  if(c.insert&&c.bi<count)c.insert=false;
  else if(!c.insert){c.bi=Math.min(count,c.bi+1);c.insert=true;}
 }
}
function tabGeometry(master){
 const n=editModel.tuning.length,spacing=15*api.settings.display.scale;
 // lineAlignedBounds ends on the bottom TAB string, independent of headers.
 return {bottom:master.lineAlignedBounds.y+master.lineAlignedBounds.h,spacing,n};
}
function drawScoreCursor(){
 if(!scoreCursor||!editModel||!api.boundsLookup){cursorBox.style.display='none';return;}
 const count=editModel.measures[scoreCursor.mi]?.beats.length??0;
 scoreCursor.bi=Math.min(scoreCursor.bi,count);if(scoreCursor.bi===count)scoreCursor.insert=true;
 const master=api.boundsLookup.findMasterBarByIndex(scoreCursor.mi);if(!master)return;
 const geo=tabGeometry(master),bar=api.score?.tracks[0]?.staves[0]?.bars[scoreCursor.mi];
 const beat=bar?.voices[0]?.beats[scoreCursor.bi];
 const bounds=beat?api.boundsLookup.findBeat(beat):null;
 let x=bounds?bounds.onNotesX:master.realBounds.x+master.realBounds.w-18;
 if(scoreCursor.insert){
  const previous=bar?.voices[0]?.beats[scoreCursor.bi-1];
  const before=previous?api.boundsLookup.findBeat(previous):null;
  const left=before?.onNotesX??Math.max(master.realBounds.x+12,x-36);
  x=before||bounds?(left+x)/2:x;
 }
 const y=geo.bottom-(geo.n-scoreCursor.string)*geo.spacing;
 const r=get('score').getBoundingClientRect();cursorBox.style.left=(r.x+window.scrollX+x-6)+'px';cursorBox.style.top=(r.y+window.scrollY+y-8)+'px';cursorBox.style.display='block';
 document.body.append(cursorBox);
 get('entryHint').textContent=`第 ${scoreCursor.mi+1} 小节 · ${scoreCursor.string} 弦 · ${scoreCursor.insert?'插入位置：数字新增音符，R 新增休止':'修改音符：数字改品位，左右键移至插入位置'}`;
}
get('score').addEventListener('pointerdown',event=>{
 if(!editModel?.measures.length||!api.boundsLookup)return;
 api.settings.player.scrollMode=alphaTab.ScrollMode.Off;
 const r=get('score').getBoundingClientRect(),x=event.clientX-r.x,y=event.clientY-r.y;
 let master=null;
 for(const system of api.boundsLookup.staffSystems)for(const m of system.bars){const b=m.realBounds;if(x>=b.x&&x<=b.x+b.w&&y>=b.y&&y<=b.y+b.h)master=m;}
 if(!master)return;
 const mi=master.index,original=editModel.measures[mi];if(!original)return;
 const geo=tabGeometry(master),tab=y>=geo.bottom-(geo.n-1)*geo.spacing-10&&y<=geo.bottom+12;
 let beat=api.boundsLookup.getBeatAtPos(x,y),bi=beat?.voice.bar.index===mi?beat.index:0,string=1,ni=0,insert=false;
 const bar=api.score.tracks[0].staves[0].bars[mi];
 if(tab){
  string=Math.max(1,Math.min(geo.n,geo.n-Math.round((geo.bottom-y)/geo.spacing)));
  const positions=bar.voices[0].beats.map(b=>({bi:b.index,x:api.boundsLookup.findBeat(b)?.onNotesX??0}));
  if(positions.length){
   const closest=positions.reduce((a,b)=>Math.abs(a.x-x)<Math.abs(b.x-x)?a:b);
   if(Math.abs(closest.x-x)>12){bi=positions.find(p=>p.x>x)?.bi??original.beats.length;insert=true;}
   else bi=closest.bi;
  }else insert=true;
  ni=original.beats[bi]?.notes.findIndex(n=>n.string===string)??-1;
 }else if(beat){
  const hit=api.boundsLookup.getNoteAtPos(beat,x,y);
  string=hit?geo.n-hit.string+1:original.beats[bi]?.notes[0]?.string||1;
  ni=original.beats[bi]?.notes.findIndex(n=>n.string===string)??-1;
 }
 scoreCursor={mi,bi,string,insert};digitBuffer='';lastDigit=0;
 if(!insert&&bi<original.beats.length)reviewBridge?.editEvent(mi,bi,ni);
 drawScoreCursor();get('score').focus({preventScroll:true});
},true);
get('score').tabIndex=0;
document.addEventListener('keydown',event=>{
 if(/INPUT|SELECT|TEXTAREA/.test(event.target.tagName)||!scoreCursor)return;
 if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='z'){event.preventDefault();reviewBridge?.undoEdit(event.shiftKey);return;}
 if(event.ctrlKey||event.metaKey||event.altKey)return;
 const c=scoreCursor,m=editModel.measures[c.mi];if(!m)return;
 if(/^\d$/.test(event.key)){
  pauseForEditing();
  event.preventDefault();const now=Date.now();let combined=now-lastDigit<700?digitBuffer+event.key:event.key;
  if(Number(combined)>36||combined.length>2)combined=event.key;
  digitBuffer=combined;lastDigit=now;
  reviewBridge?.writeNote(c.mi,c.bi,c.string,Number(combined),Number(get('entryDuration').value),c.insert?'insert':'set');c.insert=false;
 }else if(event.key==='Delete'||event.key==='Backspace'){event.preventDefault();get('removeNote').click();digitBuffer='';}
 else if(event.key==='Insert'){event.preventDefault();chooseInsert(false);}
 else if(event.key.toLowerCase()==='r'){pauseForEditing();event.preventDefault();reviewBridge?.writeNote(c.mi,c.bi,c.string,0,Number(get('entryDuration').value),c.insert?'insert_rest':'rest');c.insert=false;digitBuffer='';}
 else if(event.key.startsWith('Arrow')){
  event.preventDefault();digitBuffer='';
  moveEntryCursor(c,event.key,m.beats.length);
  if(event.key==='ArrowUp')c.string=Math.max(1,c.string-1);
  if(event.key==='ArrowDown')c.string=Math.min(editModel.tuning.length,c.string+1);
  drawScoreCursor();
 }
});
api.renderFinished.on(drawScoreCursor);

window.clearEntryCursor=()=>{scoreCursor=null;digitBuffer='';cursorBox.style.display='none';};
