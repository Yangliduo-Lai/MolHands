import {spawn} from 'node:child_process';
import {mkdir,writeFile} from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
import path from 'node:path';

const root='/Users/cqmrl/develop/MolHands';
const out=path.join(root,'runs/brief-html-20261117');
await mkdir(out,{recursive:true});
const browser=spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',[
  '--headless','--disable-gpu','--no-first-run','--no-default-browser-check',
  '--remote-debugging-pipe','--allow-file-access-from-files',
  '--user-data-dir=/private/tmp/molhands-brief-cdp'
],{stdio:['ignore','ignore','pipe','pipe','pipe']});
let buffer='',id=0;
const pending=new Map(),listeners=new Set();
browser.stderr.on('data',()=>{});
browser.stdio[4].on('data',data=>{
  buffer+=data.toString();
  while(buffer.includes('\0')){
    const end=buffer.indexOf('\0');const raw=buffer.slice(0,end);buffer=buffer.slice(end+1);
    if(!raw)continue;
    const msg=JSON.parse(raw);
    if(msg.id&&pending.has(msg.id)){
      const {resolve,reject,timer}=pending.get(msg.id);pending.delete(msg.id);clearTimeout(timer);
      msg.error?reject(new Error(JSON.stringify(msg.error))):resolve(msg.result);
    } else for(const listener of listeners)listener(msg);
  }
});
function call(method,params={},sessionId){
  return new Promise((resolve,reject)=>{
    const requestId=++id;
    const timer=setTimeout(()=>{pending.delete(requestId);reject(new Error('Timeout: '+method));},15000);
    pending.set(requestId,{resolve,reject,timer});
    browser.stdio[3].write(JSON.stringify({id:requestId,method,params,...(sessionId?{sessionId}:{})})+'\0');
  });
}
try{
  const {targetId}=await call('Target.createTarget',{url:'about:blank'});
  const {sessionId}=await call('Target.attachToTarget',{targetId,flatten:true});
  await call('Page.enable',{},sessionId);
  const results=[];
  for(const config of [{name:'mobile',width:390,height:900,mobile:true},{name:'desktop',width:1440,height:1000,mobile:false}]){
    await call('Emulation.setDeviceMetricsOverride',{width:config.width,height:config.height,deviceScaleFactor:1,mobile:config.mobile},sessionId);
    const ready=new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>{listeners.delete(listener);reject(new Error('Page load timeout'));},15000);
      const listener=msg=>{if(msg.sessionId===sessionId&&msg.method==='Page.loadEventFired'){clearTimeout(timer);listeners.delete(listener);resolve();}};
      listeners.add(listener);
    });
    await call('Page.navigate',{url:pathToFileURL(path.join(root,'MolHands省流版.html')).href},sessionId);
    await ready;
    const expression=`(() => {
      const headerOverflow=[];
      for(const cell of document.querySelectorAll('.paper-results thead th')){
        const bounds=cell.getBoundingClientRect();
        const walker=document.createTreeWalker(cell,NodeFilter.SHOW_TEXT);
        while(walker.nextNode()){
          const node=walker.currentNode;if(!node.textContent.trim())continue;
          const range=document.createRange();range.selectNodeContents(node);
          for(const rect of range.getClientRects())if(rect.left<bounds.left-0.75||rect.right>bounds.right+0.75||rect.top<bounds.top-0.75||rect.bottom>bounds.bottom+0.75)
            headerOverflow.push({text:cell.textContent,id:cell.id});
        }
      }
      return JSON.stringify({width:innerWidth,scroll:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,headerOverflow,bad:[...document.querySelectorAll('main *')].filter(e=>!e.parentElement?.closest('.paper-table-scroll')).filter(e=>e.getBoundingClientRect().right>innerWidth+1||e.getBoundingClientRect().left< -1).map(e=>({tag:e.tagName,cls:e.className,text:e.textContent.slice(0,50)}))});
    })()`;
    const {result}=await call('Runtime.evaluate',{expression,returnByValue:true},sessionId);
    const layout=JSON.parse(result.value);
    if(layout.scroll>config.width||layout.bad.length||layout.headerOverflow.length)throw new Error(JSON.stringify(layout));
    const capture=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true,clip:{x:0,y:0,width:config.width,height:layout.height,scale:1}},sessionId);
    await writeFile(path.join(out,config.name+'.png'),Buffer.from(capture.data,'base64'));
    if(config.name==='desktop'){
      const clipResult=await call('Runtime.evaluate',{expression:`(() => {const box=document.querySelector('.paper-table-scroll');if(!box)return null;box.scrollLeft=box.scrollWidth;const r=box.getBoundingClientRect();return {x:r.left+scrollX,y:r.top+scrollY,width:r.width,height:r.height,scale:1};})()`,returnByValue:true},sessionId);
      if(clipResult.result.value){
        const right=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true,clip:clipResult.result.value},sessionId);
        await writeFile(path.join(out,'table-right-desktop.png'),Buffer.from(right.data,'base64'));
      }
    }
    results.push({name:config.name,...layout});
  }
  await writeFile(path.join(out,'layout-check.json'),JSON.stringify(results,null,2)+'\n');
  console.log(JSON.stringify(results));
}finally{
  await call('Browser.close').catch(()=>{});
  browser.kill();
}
