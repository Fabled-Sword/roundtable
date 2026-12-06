import type { Editor } from "@tiptap/vue-3";
import { resolveLink, type LinkCardData } from "../api/links";

// Live link previews in the composer, shared by chat and posts.
//
// You should be able to see what a link will look like BEFORE you send it, not
// discover it afterwards — and that has to be true whether you pasted the URL
// or typed it, which is the gap this closes. The card is inserted as a real
// node in the document, so the preview and the result are the same object: if
// you don't want it, delete it, and the server won't put it back.
//
// This is best-effort by design. Sending never waits on it (see
// links/backfill.py) — if you're faster than the fetch, the server appends the
// card after the write instead.

// A URL must look finished before we spend a fetch on it: scheme, a host with a
// dot, and no trailing whitespace. Combined with the debounce below, this keeps
// mid-typing fragments from each firing a request.
const URL_RE = /\bhttps?:\/\/[^\s<>"']*[^\s<>"'.,!?;:)]/gi;
// How long the typing has to stop before we look. Long enough that typing a URL
// character by character costs one request, not twenty.
export const PREVIEW_DEBOUNCE_MS = 700;
// Same ceiling the server applies, so the two agree on when to stop.
const MAX_CARDS = 4;

interface PMNode {
  type?: string;
  text?: string;
  marks?: { type?: string; attrs?: { href?: string } }[];
  attrs?: Record<string, unknown>;
  content?: PMNode[];
}

export function cardAttrs(data: LinkCardData): Record<string, unknown> {
  return {
    url: data.original_url,
    title: data.title ?? data.site_name ?? data.original_url,
    description: data.description,
    thumbnailUrl: data.thumbnail_url,
    trackingRemoved: data.tracking_removed,
  };
}

/** URLs in the doc that don't already have a card and haven't been tried yet. */
export function newUrls(editor: Editor, attempted: Set<string>): string[] {
  const doc = editor.getJSON() as PMNode;
  const urls: string[] = [];
  const carded = new Set<string>();

  const walk = (node?: PMNode): void => {
    if (!node || typeof node !== "object") return;
    if (node.type === "linkCard" && typeof node.attrs?.url === "string") carded.add(node.attrs.url);
    if (node.type === "text" && node.text) {
      for (const mark of node.marks ?? []) {
        if (mark.type === "link" && mark.attrs?.href) urls.push(mark.attrs.href);
      }
      urls.push(...(node.text.match(URL_RE) ?? []));
    }
    for (const child of node.content ?? []) walk(child);
  };
  walk(doc);

  const out: string[] = [];
  for (const url of urls) {
    if (carded.has(url) || attempted.has(url) || out.includes(url)) continue;
    out.push(url);
    if (out.length + carded.size >= MAX_CARDS) break;
  }
  return out;
}

/** Find the in-flight skeleton for a URL, so it can be swapped or removed. */
function skeletonPos(editor: Editor, url: string): number | null {
  let found: number | null = null;
  editor.state.doc.descendants((node, pos) => {
    if (found !== null) return false;
    if (node.type.name === "linkCard" && node.attrs.resolving && node.attrs.url === url) {
      found = pos;
      return false;
    }
    return true;
  });
  return found;
}

/**
 * Show a preview for `url`: a skeleton immediately, swapped for the real card
 * when the resolve lands. `atEnd` appends rather than inserting at the cursor —
 * what you want when the preview was triggered by typing, since inserting a
 * node under someone's cursor mid-sentence is hostile.
 *
 * A resolve that fails leaves the URL as it was rather than showing a dead
 * card. Never throws.
 */
export async function previewLink(editor: Editor, url: string, atEnd = false): Promise<void> {
  const skeleton = { type: "linkCard", attrs: { url, resolving: true } };
  if (atEnd) {
    editor.chain().insertContentAt(editor.state.doc.content.size, skeleton).run();
  } else {
    editor.chain().focus().insertContent(skeleton).run();
  }

  try {
    const { data } = await resolveLink(url);
    const pos = skeletonPos(editor, url);
    if (pos === null) return; // deleted mid-flight — respect that
    if (data.failed) {
      // No preview available. Drop the skeleton; the URL stays as typed.
      editor.chain().deleteRange({ from: pos, to: pos + 1 }).run();
      return;
    }
    editor
      .chain()
      .command(({ tr }) => {
        tr.setNodeMarkup(pos, undefined, { ...cardAttrs(data), resolving: false });
        return true;
      })
      .run();
  } catch {
    const pos = skeletonPos(editor, url);
    if (pos !== null) editor.chain().deleteRange({ from: pos, to: pos + 1 }).run();
  }
}

/**
 * Wire debounced live previews to an editor. Returns a teardown function and
 * the `onUpdate` hook to call from the editor's own update handler.
 */
export function createLinkPreviewer(getEditor: () => Editor | undefined) {
  // Every URL we've already shown a card for or tried and failed. Without this,
  // a failed resolve would be retried on every keystroke after it.
  const attempted = new Set<string>();
  let timer: ReturnType<typeof setTimeout> | undefined;

  function schedule(): void {
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => {
      const editor = getEditor();
      if (!editor) return;
      for (const url of newUrls(editor, attempted)) {
        attempted.add(url);
        void previewLink(editor, url, true);
      }
    }, PREVIEW_DEBOUNCE_MS);
  }

  function reset(): void {
    if (timer) clearTimeout(timer);
    attempted.clear();
  }

  return { schedule, reset, attempted };
}
