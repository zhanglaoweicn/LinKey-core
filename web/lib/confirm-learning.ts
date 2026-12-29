// A modal dialog keeps keyboard focus within the decision and restores it on close.
let pending = false;
export function confirmLearning(message: string, action = "删除"): Promise<boolean> {
  if (typeof document === "undefined" || pending) return Promise.resolve(false);
  const dialog = document.createElement("dialog");
  dialog.className = "lk-confirm";
  if (action === "先收工") dialog.classList.add("lk-finish");
  dialog.setAttribute("aria-labelledby", "lk-confirm-title");
  dialog.setAttribute("aria-describedby", "lk-confirm-message");
  const title = document.createElement("h2");
  title.id = "lk-confirm-title";
  title.textContent = "确认" + action;
  const text = document.createElement("p");
  text.id = "lk-confirm-message";
  text.textContent = message;
  const row = document.createElement("div");
  const cancel = document.createElement("button");
  const accept = document.createElement("button");
  cancel.type = accept.type = "button";
  cancel.textContent = "取消";
  cancel.autofocus = true;
  accept.textContent = action;
  row.append(cancel, accept);
  dialog.append(title, text, row);
  document.body.append(dialog);
  pending = true;
  return new Promise<boolean>((resolve) => {
    const finish = (ok: boolean) => {
      dialog.remove();
      pending = false;
      resolve(ok);
    };
    dialog.onclose = () => finish(dialog.returnValue === "yes");
    cancel.onclick = () => dialog.close();
    accept.onclick = () => dialog.close("yes");
    dialog.onclick = (event) => {
      if (event.target !== dialog) return;
      const r = dialog.getBoundingClientRect();
      if (event.clientX < r.left || event.clientX > r.right ||
          event.clientY < r.top || event.clientY > r.bottom) dialog.close();
    };
    try { dialog.showModal(); cancel.focus(); } catch { finish(false); }
  });
}
