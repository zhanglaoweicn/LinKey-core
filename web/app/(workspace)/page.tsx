import { redirect } from "next/navigation";

/**
 * The workspace root now lands on the LinkTutor student product (收敛成一:
 * tutor 新学习台为学生产品唯一形态). `next.config.js` redirects `/` before
 * routing, so this page is only a fallback — it stays so links to `/` still
 * resolve to a real page.
 */
export default function WorkspaceRootPage() {
  redirect("/tutor");
}
