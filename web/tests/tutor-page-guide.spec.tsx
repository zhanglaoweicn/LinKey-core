import React from "react";
import fs from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { PageGuide } from "@/components/tutor/PageGuide";

it("gives each shell route its own two-step guide and a valid independent destination", () => {
  const root = path.resolve("app/tutor");
  const pages = fs.readdirSync(root, {recursive:true, encoding:"utf8"})
    .filter(file => path.basename(file) === "page.tsx")
    .map(file => "/tutor" + (path.dirname(file) === "." ? "" : "/" + path.dirname(file).replaceAll("\\", "/")));
  for (const page of pages) {
    const route = page.replace(/\[.+?\]/g,"test-record");
    const view = render(<PageGuide path={route}/>);
    if (route === "/tutor/profiles" || route === "/tutor/lock") {
      expect(view.container).toBeEmptyDOMElement();
    } else {
      expect(screen.getByRole("button",{name:"这页怎么用"})).toBeDefined();
      const dialog = view.container.querySelector("dialog")!;
      dialog.showModal = () => dialog.setAttribute("open", "");
      fireEvent.click(screen.getByRole("button",{name:"这页怎么用"}));
      expect(dialog.querySelectorAll("li")).toHaveLength(2);
      expect(within(dialog).getByText("知道了")).toBeDefined();
      const next = dialog.querySelector("a")!.getAttribute("href");
      expect(pages).toContain(next);
      expect(next).not.toBe(route);
    }
    cleanup();
  }
});
