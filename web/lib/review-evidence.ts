export type Basis = "仅自评" | "提示后作答" | "独立作答";
export type EvidenceSnapshot = {
  at:number;
  basis:Basis;
  task:"基础"|"迁移";
  comparison:"未比对"|"文本一致"|"待人工核对";
};
export function snapshot(draft:string, reference:string|undefined|null, checked:boolean, helped:boolean, transfer:boolean):EvidenceSnapshot {
  const input=draft.trim();
  return {
    at:Date.now(),
    basis:!input?"仅自评":helped?"提示后作答":"独立作答",
    task:transfer?"迁移":"基础",
    comparison:!input||!checked||!reference?.trim()?"未比对":input===reference.trim()?"文本一致":"待人工核对",
  };
}
// Reconstruct only known fields. Historical ratings never acquire inferred evidence.
export function evidenceOf(value:unknown):EvidenceSnapshot|undefined {
  if(!value||typeof value!=="object")return;
  const {at,basis,task,comparison}=value as EvidenceSnapshot;
  if(!Number.isSafeInteger(at)||at<=0||at>Date.now()||
    !["仅自评","提示后作答","独立作答"].includes(basis)||
    !["基础","迁移"].includes(task)||
    !["未比对","文本一致","待人工核对"].includes(comparison)||
    (basis==="仅自评"&&comparison!=="未比对"))return;
  return {at,basis,task,comparison};
}