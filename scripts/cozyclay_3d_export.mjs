import { chromium } from "playwright";
import { spawn } from "node:child_process";
import { mkdir, writeFile } from "node:fs/promises";
import { setTimeout as delay } from "node:timers/promises";

const OUT = process.env.OUTPUT_DIR || "../visual-qa-3d";
const URL = "http://127.0.0.1:5180/app/";
const FRAMES = 216;
const scene = {
  version: 4,
  activeSceneId: "finance-3d-sample",
  scenes: [{
    id: "finance-3d-sample",
    name: "PAISE KI TAQAT",
    objects: [
      { id:"floor",name:"Studio floor",renderer:"plane",x:0,y:0,z:0,rot:0,rotX:0,rotZ:0,scaleX:18,scaleY:1,scaleZ:18,path:null,color:"#17243a",parent:null,attach:null,hidden:false,footprint:{width:2,depth:2},height:0,supportY:0,material:"clay",finish:"matte" },
      { id:"table",name:"Finance desk",renderer:"cube",x:0,y:0.65,z:0,rot:0,rotX:0,rotZ:0,scaleX:5.8,scaleY:0.22,scaleZ:3.2,path:null,color:"#9a6542",parent:null,attach:null,hidden:false,footprint:{width:1,depth:1},height:1,supportY:1,material:"wood",finish:"matte" },
      { id:"jar",name:"Savings jar",renderer:"cylinder",x:-1.25,y:1.45,z:0,rot:0,rotX:0,rotZ:0,scaleX:0.82,scaleY:1.25,scaleZ:0.82,path:null,color:"#55b9b1",parent:null,attach:null,hidden:false,footprint:{width:1,depth:1},height:1,supportY:1,material:"glass",finish:"gloss" },
      { id:"lid",name:"Jar lid",renderer:"cylinder",x:-1.25,y:2.12,z:0,rot:0,rotX:0,rotZ:0,scaleX:0.9,scaleY:0.12,scaleZ:0.9,path:null,color:"#e6b84e",parent:null,attach:null,hidden:false,footprint:{width:1,depth:1},height:1,supportY:1,material:"metal",finish:"satin" },
      { id:"coin1",name:"Gold coin one",renderer:"cylinder",x:-1.25,y:0.93,z:0.72,rot:0,rotX:0,rotZ:0,scaleX:0.38,scaleY:0.07,scaleZ:0.38,path:null,color:"#f2c14e",parent:null,attach:null,hidden:false,footprint:{width:1,depth:1},height:1,supportY:1,material:"metal",finish:"gloss" },
      { id:"coin2",name:"Gold coin two",renderer:"cylinder",x:-0.75,y:0.94,z:0.72,rot:0,rotX:0,rotZ:0,scaleX:0.38,scaleY:0.07,scaleZ:0.38,path:null,color:"#ffd166",parent:null,attach:null,hidden:false,footprint:{width:1,depth:1},height:1,supportY:1,material:"metal",finish:"gloss" },
      { id:"stack",name:"Cash stack",renderer:"cube",x:1.1,y:1.03,z:0.1,rot:0,rotX:0,rotZ:0,scaleX:1.25,scaleY:0.22,scaleZ:0.82,path:null,color:"#7cbd83",parent:null,attach:null,hidden:false,footprint:{width:1,depth:1},height:1,supportY:1,material:"paper",finish:"matte" },
      { id:"book",name:"Budget ledger",renderer:"cube",x:1.65,y:0.94,z:0.85,rot:0,rotX:0,rotZ:0,scaleX:1.1,scaleY:0.12,scaleZ:0.8,path:null,color:"#d97757",parent:null,attach:null,hidden:false,footprint:{width:1,depth:1},height:1,supportY:1,material:"paper",finish:"matte" },
      { id:"growth1",name:"Growth bar one",renderer:"cube",x:2.25,y:1.18,z:-0.75,rot:0,rotX:0,rotZ:0,scaleX:0.35,scaleY:0.75,scaleZ:0.35,path:null,color:"#4f9d83",parent:null,attach:null,hidden:false,footprint:{width:1,depth:1},height:1,supportY:1,material:"clay",finish:"matte" },
      { id:"growth2",name:"Growth bar two",renderer:"cube",x:2.25,y:1.55,z:-0.15,rot:0,rotX:0,rotZ:0,scaleX:0.35,scaleY:1.5,scaleZ:0.35,path:null,color:"#65b891",parent:null,attach:null,hidden:false,footprint:{width:1,depth:1},height:1,supportY:1,material:"clay",finish:"matte" },
      { id:"growth3",name:"Growth bar three",renderer:"cube",x:2.25,y:1.92,z:0.45,rot:0,rotX:0,rotZ:0,scaleX:0.35,scaleY:2.25,scaleZ:0.35,path:null,color:"#8bd3a7",parent:null,attach:null,hidden:false,footprint:{width:1,depth:1},height:1,supportY:1,material:"clay",finish:"matte" }
    ],
    shotDocument: {
      version: 4,
      frameCount: FRAMES,
      waypoints: [],
      shots: [{
        id:"finance-shot",name:"Savings and compounding",startFrame:0,endFrame:FRAMES-1,
        camera:{mode:"keys"},
        cameraKeys:[
          {id:"camera-start",frame:0,framing:{pos:{x:0.2,y:4.8,z:10.5},yaw:0,pitch:-0.34,fovDeg:43}},
          {id:"camera-end",frame:FRAMES-1,framing:{pos:{x:1.1,y:3.8,z:8.1},yaw:-0.12,pitch:-0.3,fovDeg:39}}
        ]
      }]
    },
    stage:{characters:[],hasCharSheet:false,shotAspect:"16:9"}
  }]
};

const server = spawn(process.execPath, ["node_modules/vite/bin/vite.js","preview","--host","127.0.0.1","--port","5180"], {stdio:"inherit"});
let browser;
try {
  let ready=false;
  for(let i=0;i<90;i++){try{const r=await fetch(URL);if(r.ok){ready=true;break;}}catch{} await delay(1000);}
  if(!ready) throw new Error("CozyClay preview server did not become ready");
  browser=await chromium.launch({headless:true,args:["--no-sandbox","--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--disable-dev-shm-usage"]});
  const context=await browser.newContext({acceptDownloads:true,viewport:{width:1600,height:1000},deviceScaleFactor:1});
  const page=await context.newPage();
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.addInitScript(({doc})=>{
    localStorage.clear();
    localStorage.setItem("cozyclay.locale","en");
    localStorage.setItem("cozyclay.project-session.v1",JSON.stringify({name:"Hindi Finance 3D Sample",updatedAt:Date.now()}));
    localStorage.setItem("cozyclay.shell.agent-pane.v1","folded");
    localStorage.setItem("cozyclay.scenes.v5",JSON.stringify(doc));
  },{doc:scene});
  await page.goto(URL,{waitUntil:"domcontentloaded",timeout:120000});
  await page.waitForFunction("!!window.__cozyclay?.exportShotVideo",{timeout:90000});
  await page.waitForTimeout(2500);
  await mkdir(OUT,{recursive:true});
  await page.screenshot({path:OUT+"/cozyclay-3d-scene.png",fullPage:false});
  const exported=await page.evaluate(async()=>{
    const result=await window.__cozyclay.exportShotVideo({download:false});
    if(!result?.blob) throw new Error("CozyClay export returned no MP4 Blob");
    const bytes=new Uint8Array(await result.blob.arrayBuffer());
    let binary="";
    for(let i=0;i<bytes.length;i+=0x8000) binary+=String.fromCharCode(...bytes.subarray(i,i+0x8000));
    return {frameCount:result.frameCount,blobSize:result.blob.size,mimeType:result.blob.type,base64:btoa(binary)};
  });
  const exportInfo={frameCount:exported.frameCount,blobSize:exported.blobSize,mimeType:exported.mimeType};
  const path=OUT+"/cozyclay-finance-3d-silent.mp4";
  await writeFile(path,Buffer.from(exported.base64,"base64"));
  if(exportInfo.frameCount!==FRAMES) throw new Error("Unexpected 3D export frame count: "+JSON.stringify(exportInfo));
  if(errors.length) throw new Error("Browser errors: "+errors.join(" | "));
  console.log("COZYCLAY_3D_EXPORT="+JSON.stringify({...exportInfo,path}));
  await context.close();
} finally {
  if(browser) await browser.close();
  server.kill("SIGTERM");
}
