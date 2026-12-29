export type Evidence = "interaction" | "attempt_only" | "self_rating";

// This feed has no answers, session IDs, prompt text or automatic mastery writes.
export function learningEvent(owner:string,kind:string,evidence:Evidence,step=0) {
  try {
    const k="linkey.activity.v1/"+encodeURIComponent(owner);
    const saved=JSON.parse(localStorage.getItem(k)||"[]");
    const rows=Array.isArray(saved)?saved.slice(-99):[];
    rows.push({kind,at:Date.now(),step,evidence});
    localStorage.setItem(k,JSON.stringify(rows));
    window.dispatchEvent(new Event("linkey-activity"));
  } catch { /* Storage may be unavailable. */ }
}
