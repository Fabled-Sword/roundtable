/**
 * Nothing this app draws itself with may come from somebody else's server.
 *
 * Two independent reasons, and the second is why this is a test rather than a
 * note in a file somebody will not read:
 *
 * 1. **Privacy.** A remote asset in the document means every page load hands
 *    that host the member's IP, User-Agent and this instance's hostname —
 *    including on the sign-in page, before anybody has authenticated. This
 *    project fetches link previews server-side and re-hosts their thumbnails
 *    precisely so a browser never touches a third party to draw a card
 *    (links/unwrap.py, docs/privacy-posture.md); a font link in the <head>
 *    quietly gave all of that back.
 * 2. **It fails silently.** An unreachable font host does not error — with
 *    `display=swap` the page renders in the fallback stack and looks merely
 *    wrong, with nothing anywhere saying why. "waiting for something to fail
 *    and our styling to quietly evaporate without an obvious reason".
 *
 * Asserted against the FILES rather than a rendered page, because what is being
 * guarded is that nobody adds one back — a rendered-page check would need the
 * network it is trying to prove we do not use.
 */
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

// Node's own types are not in this project's `types` list (it is a browser
// bundle); `node-shim.d.ts` beside this file declares the two functions used.
//
// Read off disk rather than through an import, and that is not a style choice.
// The first version used Vite's `?raw`, and vitest replaces `.css` modules with
// an EMPTY STRING by default — query and all — so `fontsCss` was "". Two of the
// three assertions below then passed by reading nothing at all: an empty string
// contains no "gstatic" and no remote `url()`. Only the third noticed.
//
// So: fs, which no transform can stub, plus a non-empty guard on each file so a
// future version of this cannot go quiet the same way.
const read = (relative: string): string => {
  const path = fileURLToPath(new URL(relative, import.meta.url));
  const text = readFileSync(path, "utf8");
  // The guard that would have caught the first attempt immediately.
  expect(text.length, `${relative} read as empty — this guard is not reading anything`).toBeGreaterThan(0);
  return text;
};

/** Strip comments, so the prose explaining WHY there is no remote origin does
 *  not read as a remote origin. */
const withoutComments = (s: string) =>
  s.replace(/<!--[\s\S]*?-->/g, "").replace(/\/\*[\s\S]*?\*\//g, "");

describe("the app draws itself entirely from its own origin", () => {
  it("loads nothing remote from the document head", () => {
    const html = withoutComments(read("../../../index.html"));

    expect(html).not.toMatch(/https?:\/\//);
  });

  it("pulls no font from a remote host", () => {
    const css = withoutComments(read("../fonts.css"));

    // Every face resolves to a file in this repo, which Vite fingerprints and
    // serves from our own origin.
    const remote = css.match(/url\((?!['"]?\.\/fonts\/)[^)]*\)/g);
    expect(remote, `remote font sources: ${remote?.join(", ")}`).toBeNull();
    expect(css).not.toMatch(/gstatic|googleapis/);
  });

  it("still declares every family the theme asks for", () => {
    // The failure this catches is a refresh that drops a family: the CSS stays
    // valid, the app keeps rendering, and one of the three faces is silently
    // the fallback stack from then on.
    const css = read("../fonts.css");

    for (const family of ["Space Grotesk", "Inter", "JetBrains Mono"]) {
      expect(css, `no @font-face for ${family}`).toContain(`font-family: '${family}'`);
    }
  });
});
