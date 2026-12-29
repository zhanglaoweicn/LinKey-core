// Local to one chat workspace. Do not serialize large photos, persist data, or merge edits.
type Photo = {type:string; filename?:string; mime_type?:string; url?:string; base64?:string};
type Call = [string, Photo[]?, ...unknown[]];
function same(a:Call,b:Call) {
  if (a[0] !== b[0] || a.length !== b.length) return false;
  const x = a[1] ?? [], y = b[1] ?? [];
  if (x.length !== y.length || !x.every((p,i) => {
    const q = y[i];
    return p.type === "image" && p.type === q.type && p.mime_type === q.mime_type &&
      p.filename === q.filename && p.url === q.url && p.base64 === q.base64 &&
      Boolean(p.base64 || p.url?.startsWith("data:image/"));
  })) return false;
  // Only the tutor follow-up methods use this wrapper. Their config and options are JSON.
  return JSON.stringify(a.slice(2)) === JSON.stringify(b.slice(2));
}

export function guardFollowups<T extends Call>(send:(...args:T)=>unknown) {
  const pending = new Set<Call>();
  return (...args:T) => {
    for (const existing of pending) if (same(existing,args)) return;
    pending.add(args);
    const release = () => { pending.delete(args); };
    try {
      // The adapter returns a delivery promise even though its public callback is typed void.
      // On accepted delivery bridge the gap until React commits isStreaming.
      return Promise.resolve(send(...args)).then(accepted => {
        if (accepted === false) release();
        else setTimeout(release, 450);
        return accepted;
      }, error => { release(); throw error; });
    } catch (error) {
      release();
      throw error;
    }
  };
}
