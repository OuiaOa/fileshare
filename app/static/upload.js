const CHUNK_SIZE = 10*1024*1024;
let uploadFiles = [];
let shareFiles = [];
let uploadUploading = false;
let shareUploading = false;

function setMode(mode) {
  document.getElementById("uploadPanel").classList.toggle("active", mode==="upload");
  document.getElementById("sharePanel").classList.toggle("active", mode==="share");
  document.getElementById("tabUpload").classList.toggle("active", mode==="upload");
  document.getElementById("tabShare").classList.toggle("active", mode==="share");
}

["dragenter","dragover","dragleave","drop"].forEach(e => document.addEventListener(e, ev => ev.preventDefault()));

function setupDrop(zoneId, handler) {
  const z = document.getElementById(zoneId);
  z.addEventListener("dragenter", e => { e.preventDefault(); z.classList.add("drag-over"); });
  z.addEventListener("dragover",  e => { e.preventDefault(); z.classList.add("drag-over"); });
  z.addEventListener("dragleave", e => { e.preventDefault(); if (!z.contains(e.relatedTarget)) z.classList.remove("drag-over"); });
  z.addEventListener("drop", async e => { e.preventDefault(); z.classList.remove("drag-over"); await handler(e.dataTransfer); });
}
setupDrop("uploadDrop", async dt => { if (uploadUploading) return; const files = await collectFromDT(dt); uploadAddFiles(files); });
setupDrop("shareDrop",  async dt => { if (shareUploading) return; const files = await collectFromDT(dt); if (files.length>0) shareAddFiles(files); });

document.getElementById("fileInput").addEventListener("change", function() { uploadAddFiles(Array.from(this.files).map(f=>({file:f,relativePath:f.name}))); this.value=""; });
document.getElementById("folderInput").addEventListener("change", function() { uploadAddFiles(Array.from(this.files).map(f=>({file:f,relativePath:f.webkitRelativePath||f.name}))); this.value=""; });
document.getElementById("shareFileInput").addEventListener("change", function() { if(this.files.length) shareAddFiles(Array.from(this.files)); this.value=""; });

async function collectFromDT(dt) {
  const items = dt.items ? Array.from(dt.items) : null;
  if (items && items.length && items[0].webkitGetAsEntry) {
    const files = [];
    for (const e of items.map(i=>i.webkitGetAsEntry()).filter(Boolean)) await traverseEntry(e,"",files);
    return files;
  }
  return Array.from(dt.files).map(f=>({file:f,relativePath:f.name}));
}

async function traverseEntry(entry, path, files) {
  if (entry.isFile) {
    await new Promise(r => entry.file(f => { files.push({file:f,relativePath:path?path+"/"+f.name:f.name}); r(); }, r));
  } else if (entry.isDirectory) {
    const dp = path ? path+"/"+entry.name : entry.name;
    const reader = entry.createReader(); let all=[];
    await new Promise(r => { function rb(){reader.readEntries(async b=>{if(!b.length){r();return;}all=all.concat(Array.from(b));rb();},r);} rb(); });
    for (const c of all) await traverseEntry(c,dp,files);
  }
}

function getIcon(name) {
  const e=name.split(".").pop().toLowerCase();
  const icons={pdf:"\u{1F4C4}",doc:"\u{1F4DD}",docx:"\u{1F4DD}",xls:"\u{1F4CA}",xlsx:"\u{1F4CA}",zip:"\u{1F5C2}",rar:"\u{1F5C2}",jpg:"\u{1F5BC}",jpeg:"\u{1F5BC}",png:"\u{1F5BC}",gif:"\u{1F5BC}",mp4:"\u{1F39E}",mov:"\u{1F39E}",mkv:"\u{1F39E}",avi:"\u{1F39E}",mp3:"\u{1F3B5}",wav:"\u{1F3B5}",flac:"\u{1F3B5}",m4b:"\u{1F3B5}",m4a:"\u{1F3B5}",txt:"\u{1F4C3}",csv:"\u{1F4CA}",apk:"\u{1F4F1}",exe:"\u2699",dmg:"\u{1F4BD}",iso:"\u{1F4BD}"};
  return icons[e]||"\u{1F4CE}";
}
function humanSize(b){const u=["B","KB","MB","GB","TB"];let i=0;while(b>=1024&&i<u.length-1){b/=1024;i++;}return b.toFixed(1)+" "+u[i];}
function uploadAddFiles(newFiles){
  newFiles.forEach(({file,relativePath})=>{
    const key=(relativePath||file.name)+":"+file.size;
    if(!uploadFiles.find(sf=>(sf.relativePath||sf.file.name)+":"+sf.file.size===key))
      uploadFiles.push({file,relativePath:relativePath||file.name,status:"pending",progress:0});
  });
  uploadRender();
  document.getElementById("uploadResult").className="result-msg";
}

function uploadRender(){
  const el=document.getElementById("uploadFileList"); el.innerHTML="";
  uploadFiles.forEach((item,i)=>{
    const parts=item.relativePath.split("/"), name=parts[parts.length-1], dir=parts.length>1?parts.slice(0,-1).join("/"):"";
    const sc={pending:"s-pending",uploading:"s-uploading",done:"s-done",error:"s-error"}[item.status];
    const st={pending:"Ready",uploading:item.progress+"%",done:"Done",error:"Failed"}[item.status];
    const d=document.createElement("div"); d.className="file-item";
    d.innerHTML="<div class=\"file-icon\">"+getIcon(name)+"</div>"
      +"<div class=\"file-info\"><div class=\"file-name\">"+name+"</div>"
      +(dir?"<div class=\"file-path\">&\#128193; "+dir+"</div>":"")
      +"<div class=\"file-sz\">"+humanSize(item.file.size)+"</div>"
      +"<div class=\"progress-bar\"><div class=\"progress-fill pf-upload\" id=\"fp"+i+"\" style=\"width:"+item.progress+"%\"></div></div></div>"
      +"<span class=\"file-status "+sc+"\" id=\"fs"+i+"\">"+st+"</span>"
      +(!uploadUploading||item.status==="done"||item.status==="error"?"<button class=\"remove-btn\" onclick=\"uploadRemove("+i+")\">&#x2715;</button>":"");
    el.appendChild(d);
  });
  const tot=uploadFiles.length, tsz=uploadFiles.reduce((s,f)=>s+f.file.size,0);
  document.getElementById("uploadSummary").textContent=tot?tot+" file"+(tot!==1?"s":"")+" \u2014 "+humanSize(tsz)+" total":"";
  document.getElementById("uploadUploadBtn").className="upload-btn upload"+(tot&&!uploadUploading?" show":"");
  document.getElementById("uploadClearBtn").className="clear-btn"+(tot&&!uploadUploading?" show":"");
}

function uploadRemove(i){if(uploadUploading)return;uploadFiles.splice(i,1);uploadRender();}
function uploadClearAll(){if(uploadUploading)return;uploadFiles=[];uploadRender();document.getElementById("uploadResult").className="result-msg";}
let _overallTotalBytes=0,_overallDoneBytes=0;
function showOverall(label,pct,color){
  const el=document.getElementById("overallProgress");
  if(!el)return;
  el.className="overall-progress show";
  if(color) el.style.borderColor=color;
  document.getElementById("overallLabel").textContent=label;
  document.getElementById("overallPct").textContent=pct+"%";
  document.getElementById("overallFill").style.width=pct+"%";
}
function hideOverall(delay){
  setTimeout(()=>{
    const el=document.getElementById("overallProgress");
    if(el){el.className="overall-progress";el.style.borderColor="";}
  },delay);
}
function showShareOverall(label,pct){
  var el=document.getElementById("shareOverallProgress"); if(!el)return;
  el.className="overall-progress show";
  document.getElementById("shareOverallLabel").textContent=label;
  document.getElementById("shareOverallPct").textContent=pct+"%";
  document.getElementById("shareOverallFill").style.width=pct+"%";
}
function hideShareOverall(){
  var el=document.getElementById("shareOverallProgress"); if(el) el.className="overall-progress";
}

async function startUpload(){
  if(!uploadFiles.length||uploadUploading)return;
  uploadUploading=true;
  const btn=document.getElementById("uploadUploadBtn");
  btn.disabled=true; btn.textContent="Uploading...";
  document.getElementById("uploadResult").className="result-msg";
  document.getElementById("uploadClearBtn").className="clear-btn";
  const pending=uploadFiles.filter(f=>f.status!=="done");
  _overallTotalBytes=pending.reduce((s,f)=>s+f.file.size,0);
  _overallDoneBytes=0;
  const totalFiles=pending.length;
  let fileNum=0,ok=0,err=0;
  for(let i=0;i<uploadFiles.length;i++){
    const item=uploadFiles[i];
    if(item.status==="done"){ok++;continue;}
    fileNum++;
    item.status="uploading"; uploadRender();
    const bytesBefore=_overallDoneBytes;
    showOverall(`Uploading file ${fileNum} of ${totalFiles}`,_overallTotalBytes>0?Math.round(_overallDoneBytes/_overallTotalBytes*100):0);
    try{
      await uploadChunked(item,i,"upload","/upload/chunk",null,null,null,
        loaded=>{ showOverall(`Uploading file ${fileNum} of ${totalFiles}`,_overallTotalBytes>0?Math.round((bytesBefore+loaded)/_overallTotalBytes*100):0); }
      );
      _overallDoneBytes=bytesBefore+item.file.size;
      item.status="done"; item.progress=100; ok++;
    }catch(e){ item.status="error"; err++; }
    uploadRender();
  }
  uploadUploading=false; btn.disabled=false; btn.textContent="⬆ Upload All";
  document.getElementById("uploadClearBtn").className="clear-btn show";
  const res=document.getElementById("uploadResult");
  if(err===0){
    res.className="result-msg success"; res.textContent="✅ "+ok+" file"+(ok!==1?"s":"")+" uploaded successfully!";
    showOverall("✅ All files uploaded!",100,"rgba(34,197,94,.4)");
    hideOverall(4000);
  }else{
    res.className="result-msg error"; res.textContent="⚠️ "+ok+" uploaded, "+err+" failed.";
    showOverall(ok+" uploaded, "+err+" failed",Math.round(ok/totalFiles*100),"rgba(239,68,68,.4)");
    hideOverall(6000);
  }
}

function shareAddFiles(fileItems){
  const r=document.getElementById("shareResult");
  let added=0;
  for(const item of fileItems){
    const f=item.file||item;
    const rp=item.relativePath||f.name;
    if(f.size>5*1024*1024*1024){ r.className="result-msg error"; r.textContent="❌ "+f.name+" exceeds 5 GB, skipped."; continue; }
    shareFiles.push({file:f,relativePath:rp,status:"pending",progress:0}); added++;
  }
  if(added) r.className="result-msg";
  shareRender();
}
function shareSetFile(item){ shareAddFiles([item]); }
function shareRender(){
  const el=document.getElementById("shareFileList"); el.innerHTML="";
  if(!shareFiles.length){
    document.getElementById("shareSummary").textContent="";
    document.getElementById("shareUploadBtn").className="upload-btn share";
    document.getElementById("shareClearBtn").className="clear-btn"; return;
  }
  let totalSize=0;
  shareFiles.forEach((item,i)=>{
    totalSize+=item.file.size;
    const sc={pending:"s-pending",uploading:"s-uploading-s",done:"s-done",error:"s-error"}[item.status]||"s-pending";
    const st={pending:"Ready",uploading:item.progress+"%",done:"Done",error:"Failed"}[item.status]||"Ready";
    const d=document.createElement("div"); d.className="file-item";
    d.innerHTML="<div class=\"file-icon\">"+getIcon(item.file.name)+"</div>"
      +"<div class=\"file-info\"><div class=\"file-name\">"+item.file.name+"</div>"
      +"<div class=\"file-sz\">"+humanSize(item.file.size)+"</div>"
      +"<div class=\"progress-bar\"><div class=\"progress-fill pf-share\" id=\"sfp"+i+"\" style=\"width:"+item.progress+"%\"></div></div></div>"
      +"<span class=\"file-status "+sc+"\" id=\"sfs"+i+"\">"+st+"</span>"
      +(!shareUploading?"<button class=\"remove-btn\" onclick=\"shareRemove("+i+")\">&times;</button>":"");
    el.appendChild(d);
  });
  document.getElementById("shareSummary").textContent=shareFiles.length+" file"+(shareFiles.length!==1?"s":"")+" — "+humanSize(totalSize);
  const show=shareFiles.length>0&&!shareUploading;
  document.getElementById("shareUploadBtn").className="upload-btn share"+(show?" show":"");
  document.getElementById("shareClearBtn").className="clear-btn"+(show?" show":"");
}
function shareRenderFile(){ shareRender(); }
function shareRemove(i){ if(shareUploading)return; shareFiles.splice(i,1); shareRender(); }

function shareClearAll(){if(shareUploading)return;shareFiles=[];shareRender();document.getElementById("shareResult").className="result-msg";document.getElementById("shareLinkBox").className="share-link-box";}
async function startShareUpload(){
  if(!shareFiles.length||shareUploading)return;
  shareUploading=true;
  const btn=document.getElementById("shareUploadBtn");
  btn.disabled=true; btn.textContent="Uploading...";
  document.getElementById("shareResult").className="result-msg";
  document.getElementById("shareClearBtn").className="clear-btn";
  document.getElementById("shareLinkBox").className="share-link-box";
  const expiryVal=document.getElementById("expirySelect").value;
  const oneTime=expiryVal==="0"?"1":"0";
  const expiryLabels={"0":"⏱ One-time (deletes after download)","1":"⏱ Expires in 1 hour",
    "6":"⏱ Expires in 6 hours","12":"⏱ Expires in 12 hours","24":"⏱ Expires in 24 hours",
    "48":"⏱ Expires in 2 days","72":"⏱ Expires in 3 days","168":"⏱ Expires in 7 days"};
  const expiryLabel=expiryLabels[expiryVal]||"⏱ Link expires";
  const batchId="b"+Date.now()+Math.random().toString(36).substr(2,6);
  const pending=shareFiles.filter(f=>f.status!=="done");
  const totalBytes=pending.reduce((s,f)=>s+f.file.size,0);
  let doneBytes=0;
  const totalFiles=pending.length;
  let fileNum=0, ok=0, err=0;
  // Upload all files sequentially, 90% of progress
  for(let i=0;i<shareFiles.length;i++){
    const item=shareFiles[i];
    if(item.status==="done")continue;
    fileNum++;
    item.status="uploading"; shareRender();
    showShareOverall("Uploading file "+fileNum+" of "+totalFiles+" — "+Math.round(doneBytes/Math.max(totalBytes,1)*90)+"%",
      Math.round(doneBytes/Math.max(totalBytes,1)*90));
    const bytesBefore=doneBytes;
    try{
      await uploadChunked(item,i,"share","/share/upload/chunk",item.file.size,expiryVal,oneTime,
        loaded=>{ showShareOverall("Uploading file "+fileNum+" of "+totalFiles,
          Math.round((bytesBefore+loaded)/Math.max(totalBytes,1)*90)); },
        batchId,
        {file_index: i}
      );
      doneBytes=bytesBefore+item.file.size;
      item.status="done"; item.progress=100; shareRender();
      ok++;
    }catch(e){
      item.status="error"; shareRender(); err++;
    }
  }
  if(err>0){
    shareUploading=false; btn.disabled=false; btn.textContent="⬆ Upload & Get Link";
    document.getElementById("shareClearBtn").className="clear-btn show";
    document.getElementById("shareResult").className="result-msg error";
    document.getElementById("shareResult").textContent="⚠️ "+ok+" uploaded, "+err+" failed.";
    hideShareOverall();
    return;
  }
  // Finalize: zip + encrypt, get single token
  showShareOverall("Finalizing & encrypting...",92);
  try{
    const filenames=shareFiles.filter(f=>f.status==="done").map(f=>f.file.name);
    const resp=await fetch("/share/finalize",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({upload_id:batchId,filenames,expiry_hours:parseInt(expiryVal),one_time:oneTime==="1"})
    });
    const result=await resp.json();
    if(!resp.ok||result.error) throw new Error(result.error||"Finalize failed");
    showShareOverall("✅ Done!",100);
    const url=window.location.origin+"/get/"+result.token+"?k="+result.key;
    document.getElementById("shareLinkInput").value=url;
    document.getElementById("shareLinkBox").className="share-link-box show";
    document.getElementById("shareExpiryNote").textContent=expiryLabel;
    document.getElementById("shareResult").className="result-msg success";
    document.getElementById("shareResult").textContent="✅ "+ok+" file"+(ok!==1?"s":"")+" shared! Link ready.";
  }catch(e){
    document.getElementById("shareResult").className="result-msg error";
    document.getElementById("shareResult").textContent="❌ Finalize failed: "+(e.message||e);
  }
  setTimeout(()=>hideShareOverall(),4000);
  shareUploading=false; btn.disabled=false; btn.textContent="⬆ Upload & Get Link";
  document.getElementById("shareClearBtn").className="clear-btn show";
}

async function uploadChunked(item, idx, mode, endpoint, fileSize, expiryHours, oneTime, onOverallProgress, uploadIdOverride, extraFields) {
  const file=item.file;
  const totalChunks=Math.max(1,Math.ceil(file.size/CHUNK_SIZE));
  const uploadId=uploadIdOverride||"u"+Date.now()+Math.random().toString(36).substr(2,6);
  let lastResult=null;
  let bytesUploadedInFile=0;
  for(let c=0;c<totalChunks;c++){
    const start=c*CHUNK_SIZE, end=Math.min(start+CHUNK_SIZE,file.size);
    const chunk=file.slice(start,end);
    const fd=new FormData();
    fd.append("chunk",chunk,file.name);
    fd.append("upload_id",uploadId);
    fd.append("chunk_index",c);
    fd.append("total_chunks",totalChunks);
    fd.append("filename",file.name);
    fd.append("relative_path",item.relativePath||file.name);
    if(fileSize!=null) fd.append("file_size",fileSize);
    if(expiryHours!=null) fd.append("expiry_hours",expiryHours);
    if(oneTime!=null) fd.append("one_time",oneTime);
    if(extraFields){ for(const [k,v] of Object.entries(extraFields)) fd.append(k,v); }
    lastResult=await sendChunkWithRetry(fd,item,idx,c,totalChunks,mode,endpoint,3,
      (loaded)=>{ if(onOverallProgress) onOverallProgress(bytesUploadedInFile+loaded); }
    );
    bytesUploadedInFile+=(end-start);
  }
  return lastResult;
}

async function sendChunkWithRetry(fd,item,idx,c,totalChunks,mode,endpoint,retries=3,onChunkProgress){
  const progId=mode==="share"?"sfp"+idx:"fp"+idx;
  const statId=mode==="share"?"sfs"+idx:"fs"+idx;
  for(let attempt=0;attempt<retries;attempt++){
    try{
      const result=await new Promise((resolve,reject)=>{
        const xhr=new XMLHttpRequest();
        xhr.open("POST",endpoint);
        xhr.timeout=120000;
        xhr.upload.onprogress=e=>{
          if(e.lengthComputable){
            const p=Math.round(((c+(e.loaded/e.total))/totalChunks)*100);
            item.progress=p;
            const pg=document.getElementById(progId); if(pg) pg.style.width=p+"%";
            const st=document.getElementById(statId); if(st) st.textContent=p+"%";
            if(onChunkProgress) onChunkProgress(e.loaded);
          }
        };
        xhr.onload=()=>{
          if(xhr.status===200){
            const p=Math.round(((c+1)/totalChunks)*100);
            item.progress=p;
            const pg=document.getElementById(progId); if(pg) pg.style.width=p+"%";
            const st=document.getElementById(statId); if(st) st.textContent=p+"%";
            try{resolve(JSON.parse(xhr.responseText));}catch(e){resolve({});}
          } else {reject(new Error("HTTP "+xhr.status));}
        };
        xhr.onerror=()=>reject(new Error("Network error"));
        xhr.ontimeout=()=>reject(new Error("Timeout"));
        xhr.send(fd);
      });
      return result;
    }catch(e){
      if(attempt<retries-1){
        const st=document.getElementById(statId); if(st) st.textContent="Retrying...";
        await new Promise(r=>setTimeout(r,2000*(attempt+1)));
      } else { throw e; }
    }
  }
}

function copyShareLink(){
  const inp=document.getElementById('shareLinkInput');
  if(!inp||!inp.value)return;
  navigator.clipboard.writeText(inp.value).then(function(){
    const btns=document.querySelectorAll('.copy-btn');
    btns.forEach(function(btn){ const o=btn.textContent; btn.textContent='✅ Copied!'; setTimeout(function(){btn.textContent=o;},1500); });
  }).catch(function(){ inp.select(); document.execCommand('copy'); });
}
