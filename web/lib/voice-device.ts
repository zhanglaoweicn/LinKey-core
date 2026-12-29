export const defaults={mic:'',level:0.035,pause:1.1,echo:true,rate:1}
export type Prefs=typeof defaults
export const key='linkey.voice.device.v1'
export function preferences():Prefs{
 try{
  const p=JSON.parse(localStorage.getItem(key)||'{}')
  return {
   mic:typeof p.mic==='string'?p.mic:'',
   level:[.018,.035,.065].includes(p.level)?p.level:defaults.level,
   pause:[.75,1.1,1.8].includes(p.pause)?p.pause:defaults.pause,
   echo:p.echo!==false,
   rate:[.75,1,1.25,1.5,2].includes(p.rate)?p.rate:1
  }
 }catch{return {...defaults}}
}
export function constraints(p=preferences()):MediaStreamConstraints{
 return {video:false,audio:{...(p.mic?{deviceId:{ideal:p.mic}}:{}),echoCancellation:p.echo,noiseSuppression:true}}
}