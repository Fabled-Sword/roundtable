/**
 * The composer holds an animation back too, and gives it back unharmed.
 *
 * Two separate claims, and the second is the one with teeth.
 *
 * The still exists from the moment of upload, so drawing it in the composer was
 * free — and wrong for the same reason it was wrong in a sent body: a
 * photograph in the box reports that the upload worked, and this one may be
 * about to fail. Watching your own picture appear and then become a failure the
 * instant you press send is the confusion being avoided.
 *
 * The teeth: editing a message goes through `setContent(body_html)` — "body_json
 * is not on the wire, so this is the route" (ChatComposer) — so every node the
 * server can render has to survive a round trip through HTML. Withholding the
 * `<img>` without teaching the schema to read the placeholder back would mean
 * an edit to a message whose animation had not landed silently DELETED the
 * picture. Somebody fixes a typo and loses their upload, with no error.
 *
 * Driven through the schema rather than a mounted Editor: parse and serialize
 * are exactly what `setContent` and the editor's DOM are built from, and they
 * can be asked the question directly.
 */
import { describe, it, expect } from "vitest";
import { getSchema } from "@tiptap/core";
import { DOMParser, DOMSerializer } from "@tiptap/pm/model";
import StarterKit from "@tiptap/starter-kit";
import type { Node as PMNode } from "@tiptap/pm/model";

import { RoundtableImage } from "../extensions";

const schema = getSchema([StarterKit, RoundtableImage]);

/** What the server emits for an animation that has not landed. */
const HELD =
  '<span class="rt-hold" data-transcode="pending" data-media-id="m1">' +
  '<span class="rt-hold-mark" aria-hidden="true"></span>' +
  '<span class="rt-hold-label">Preparing this animation…</span>' +
  "</span>";

function parse(html: string): PMNode {
  const el = document.createElement("div");
  el.innerHTML = html;
  return DOMParser.fromSchema(schema).parse(el);
}

function render(doc: PMNode): string {
  const out = document.createElement("div");
  out.appendChild(DOMSerializer.fromSchema(schema).serializeFragment(doc.content));
  return out.innerHTML;
}

/** Collected rather than assigned through a closure, so the type stays honest
 *  without a cast — TS cannot see an assignment made inside the callback. */
function images(doc: PMNode): PMNode[] {
  const out: PMNode[] = [];
  doc.descendants((node) => {
    if (node.type.name === "image") out.push(node);
  });
  return out;
}

describe("a picture whose animation has not landed", () => {
  it("draws a placeholder, never the still", () => {
    const doc = schema.node("doc", null, [
      schema.node("image", { src: "/media/a_800.webp", mediaId: "m1", transcode: "pending" }),
    ]);

    const html = render(doc);

    expect(html).toContain('class="rt-hold"');
    expect(html).toContain('data-transcode="pending"');
    // The src is CARRIED — it is what the picture becomes the moment the
    // conversion lands — but it must not be drawn.
    expect(html).not.toContain("<img");
    expect(html).not.toContain("a_800.webp");
  });

  it("survives being edited, which is where losing it would be silent", () => {
    const found = images(parse(HELD));

    expect(found, "the placeholder must parse back as a picture, not vanish").toHaveLength(1);
    expect(found[0].attrs.mediaId).toBe("m1");
    expect(found[0].attrs.transcode).toBe("pending");
    // No src, deliberately: the server puts none in the placeholder, and
    // inventing one here would be the still returning through the side door.
    expect(found[0].attrs.src).toBeNull();
  });

  it("becomes an ordinary picture the moment the conversion lands", () => {
    // What the watcher does: clear the hold, and the src it was already
    // carrying is the poster. Nothing is re-fetched to make this happen.
    const doc = schema.node("doc", null, [
      schema.node("image", { src: "/media/a_800.webp", mediaId: "m1", transcode: null }),
    ]);

    const html = render(doc);

    expect(html).toContain("<img");
    expect(html).toContain("a_800.webp");
    expect(html).not.toContain("rt-hold");
  });

  it("leaves an ordinary still alone", () => {
    const still = '<img src="/media/b_800.webp" alt="a hill">';

    expect(images(parse(still))[0].attrs.transcode).toBeNull();
    expect(render(parse(still))).toContain("<img");
  });
});
