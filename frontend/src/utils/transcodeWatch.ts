// Keeping the composer honest about an animation that has not landed yet.
//
// The composer holds a picture back the same way a sent body does: a spinner
// until the conversion succeeds, never the still. That leaves it with a
// question a sent body does not have — a body is re-rendered by the server when
// the transcode finishes, but a document somebody is still typing into has
// nobody to tell it. So the editor asks.
//
// Owner-only by construction: the endpoint answers the asset's owner and 404s
// everyone else, and the person composing is the person who uploaded it.
// `@tiptap/core`, not `@tiptap/vue-3`: the vue binding's Editor extends this
// one, so the wider type accepts both — and `onCreate` hands back the core one.
import type { Editor } from "@tiptap/core";

import { transcodeApi } from "../api/media";

// Slow enough to be nothing next to the conversion itself, quick enough that a
// short GIF appears while the member is still looking at the box.
const POLL_MS = 2000;
// Past the shipped 60s decode budget plus room for a queue that is busy. A
// conversion still running after this is one the SERVER will resolve on the
// bodies it renders; there is no value in the composer asking forever, and a
// poller that outlived the tab it belonged to would be the leak.
const GIVE_UP_MS = 180_000;

// One poller per picture per editor. Without it, every keystroke-triggered
// rescan would start another loop against the same asset.
const watched = new WeakMap<Editor, Set<string>>();

function pending(editor: Editor): string[] {
  const ids: string[] = [];
  editor.state.doc.descendants((node) => {
    if (node.type.name === "image" && node.attrs.transcode === "pending" && node.attrs.mediaId) {
      ids.push(String(node.attrs.mediaId));
    }
  });
  return ids;
}

/**
 * Write a settled state onto every copy of one picture in the document.
 *
 * Found by walking rather than by a remembered position: the member has been
 * typing since the upload, and a position captured then names a different node
 * now. "Every copy" because a picture can be pasted twice, and a stale spinner
 * beside a resolved one is the sort of thing that reads as the app being
 * broken.
 */
function settle(editor: Editor, mediaId: string, state: string | null): void {
  const { tr } = editor.state;
  let touched = false;
  editor.state.doc.descendants((node, pos) => {
    if (node.type.name !== "image" || String(node.attrs.mediaId ?? "") !== mediaId) return;
    // A node parsed back out of a server-rendered placeholder has no `src` —
    // the placeholder carries none, deliberately. Clearing the state on one of
    // those would leave an <img> with nothing to draw, so it keeps waiting
    // instead: what it is a copy OF gets re-rendered by the server anyway.
    if (state === null && !node.attrs.src) return;
    tr.setNodeMarkup(pos, undefined, { ...node.attrs, transcode: state });
    touched = true;
  });
  if (touched) editor.view.dispatch(tr);
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function poll(editor: Editor, mediaId: string): Promise<void> {
  const deadline = Date.now() + GIVE_UP_MS;
  try {
    while (Date.now() < deadline) {
      await sleep(POLL_MS);
      if (editor.isDestroyed) return;
      let state: string | null;
      try {
        state = (await transcodeApi.reason(mediaId)).data?.state ?? null;
      } catch {
        // A 404 means the asset is gone — removed, or never theirs. Either way
        // there is nothing left to wait for and nothing to correct.
        return;
      }
      if (state === "pending") continue;
      if (editor.isDestroyed) return;
      // `ready` clears the hold and the still becomes the poster it always
      // was; `failed` swaps the spinner for the failure, which is the same
      // thing the reader would see if this were sent right now.
      settle(editor, mediaId, state === "failed" ? "failed" : null);
      return;
    }
  } finally {
    watched.get(editor)?.delete(mediaId);
  }
}

/**
 * Start watching every held picture in this document that isn't watched yet.
 *
 * Safe to call as often as you like — on insert, and after any `setContent`
 * that could restore a draft or open an edit over a message whose animation was
 * still converting when it was written.
 */
export function watchHeldImages(editor: Editor): void {
  let mine = watched.get(editor);
  if (!mine) watched.set(editor, (mine = new Set()));
  for (const id of pending(editor)) {
    if (mine.has(id)) continue;
    mine.add(id);
    void poll(editor, id);
  }
}
