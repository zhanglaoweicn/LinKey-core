/** Restore only an image stored by this session, within the same workspace. */
export async function readLessonImage(source:string, session:string, workspace:string, signal:AbortSignal) {
  const url=new URL(source,window.location.origin);
  const scope=url.searchParams.getAll("dt_workspace");
  if (!session || url.origin!==window.location.origin || url.username || url.password ||
      !url.pathname.startsWith("/files/attachments/"+encodeURIComponent(session)+"/") ||
      scope.length>1 || (scope.length && scope[0]!==workspace)) throw Error("attachment scope");
  url.searchParams.set("dt_workspace",workspace);
  const response=await fetch(url.toString(),{signal,redirect:"error",credentials:"same-origin"});
  if (!response.ok) throw Error("attachment missing");
  const file=await response.blob();
  if (!["image/png","image/jpeg","image/webp"].includes(file.type) || !file.size || file.size>12*1024*1024)
    throw Error("attachment format");
  const base64=await new Promise<string>((resolve,reject)=>{
    const reader=new FileReader();
    reader.onerror=()=>reject(reader.error);
    reader.onload=()=>resolve(String(reader.result).split(",")[1]);
    reader.readAsDataURL(file);
  });
  if(signal.aborted || !base64) throw Error("attachment cancelled");
  return {base64,mime_type:file.type};
}
