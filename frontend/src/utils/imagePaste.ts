// Image paste / drag-drop for the TipTap composers. Without this, a pasted
// image falls through to ProseMirror's default paste — which turns the
// clipboard's <img src="blob:…"> into an image node the server later drops
// (only /media sources render), producing an empty message. So we intercept
// image files, push them through the real upload pipeline, and insert a proper
// /media image node with its mediaId.
// `@tiptap/core`, not `@tiptap/vue-3`: the vue binding's Editor extends this
// one, so the wider type accepts both — and `onCreate` hands back the core one.
import type { Editor } from "@tiptap/core";
import { uploadMedia } from "../api/media";
import { watchHeldImages } from "./transcodeWatch";

// Pull image files out of a paste/drop. clipboardData.files covers most cases;
// some platforms only expose them as DataTransferItems, so fall back to that.
export function imageFilesFrom(dt: DataTransfer | null | undefined): File[] {
  if (!dt) return [];
  const out: File[] = [];
  for (const f of Array.from(dt.files ?? [])) {
    if (f.type.startsWith("image/")) out.push(f);
  }
  if (out.length === 0) {
    for (const item of Array.from(dt.items ?? [])) {
      if (item.kind === "file" && item.type.startsWith("image/")) {
        const f = item.getAsFile();
        if (f) out.push(f);
      }
    }
  }
  return out;
}

/**
 * Whether a drag is carrying files at all.
 *
 * Cheap, and readable during `dragover` — where `dataTransfer.files` is
 * deliberately empty until the drop, so a target that waited for it would never
 * light up. Also what the editor asks before standing aside for the container's
 * drop handler.
 */
export function dragHasFiles(dt: DataTransfer | null | undefined): boolean {
  return Array.from(dt?.types ?? []).includes("Files");
}

// Upload each image and insert it as a /media image node (mediaId set so the
// server's media materialization + render accept it). Best-effort per file.
export async function uploadAndInsertImages(editor: Editor, files: File[]): Promise<void> {
  for (const file of files) {
    try {
      const asset = await uploadMedia(file);
      const src = asset.renditions["1600"] ?? Object.values(asset.renditions)[0];
      if (!src) continue;
      // An animation whose conversion has not finished is HELD, here as well as
      // in a sent body: the still exists and would draw perfectly, and that is
      // the problem — a photograph in the box says the upload worked, and this
      // one may be about to fail. Watching your own picture appear and then
      // turn into a failure when you press send is the confusion this avoids.
      //
      // `src` is carried anyway. It is what the picture becomes the moment the
      // conversion lands, and holding it here means that transition costs
      // nothing but clearing a flag.
      const held = asset.animated === true && asset.transcode_state !== "ready";
      // mediaId and transcode are our custom Image attrs; setImage's type
      // doesn't know either.
      editor
        .chain()
        .focus()
        .setImage({
          src,
          alt: file.name,
          mediaId: asset.id,
          transcode: held ? "pending" : null,
        } as never)
        .run();
      if (held) watchHeldImages(editor);
    } catch {
      // A failed image upload shouldn't break the paste/drop or lose other files.
    }
  }
}
