import { ref } from "vue";

/**
 * The one picture currently open full-size, app-wide.
 *
 * Module-level rather than per component on purpose. Every body_html in the app
 * renders through EmojiHtml, so a viewer owned by that component would mean one
 * overlay instance per MESSAGE — hundreds of them in a long transcript, all but
 * one idle. There is only ever one picture open, so there is only ever one of
 * these, mounted once in the shell.
 *
 * It also keeps EmojiHtml single-root. Adding the overlay as a sibling there
 * would have made it a fragment, and Vue cannot auto-inherit fallthrough
 * attributes onto a fragment — silently dropping the `class` several call sites
 * pass it.
 */
const src = ref<string | null>(null);
const alt = ref("");

export function useImageViewer() {
  return {
    src,
    alt,
    open(source: string, description = "") {
      src.value = source;
      alt.value = description;
    },
    close() {
      src.value = null;
      alt.value = "";
    },
  };
}
