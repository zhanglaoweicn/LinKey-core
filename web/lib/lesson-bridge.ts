const key="linkey.lesson.bridge.v1";
export function leaveLesson(owner:string,turn:string,step:number,text:string){
 try{
   if(!owner||!turn||!Number.isSafeInteger(step)||step<1||!text.trim())return "";
   const token=crypto.randomUUID();
   sessionStorage.setItem(key,JSON.stringify({owner,turn,step,text:text.slice(0,4000),token,at:Date.now()}));
   return token;
 }catch{return ""}
}
export function takeLesson(owner:string,token:string){
 try{
   const r=JSON.parse(sessionStorage.getItem(key)||"null");
   if(!r||!token||r.token!==token)return null;
   sessionStorage.removeItem(key);
   const age=Date.now()-r.at;
   if(!owner||owner!==r.owner||!Number.isSafeInteger(r.at)||age<0||age>120000||
      !Number.isSafeInteger(r.step)||r.step<1||typeof r.turn!=="string"||!r.turn||
      typeof r.text!=="string"||!r.text.trim()||r.text.length>4000)return null;
   return {owner,text:String(r.text),step:Number(r.step),href:"/tutor/courseware/player?turn="+encodeURIComponent(r.turn)+"&step="+r.step};
 }catch{return null}
}