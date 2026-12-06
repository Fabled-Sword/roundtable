// Strip HTML tags to plain text — for message previews, edit-field seeds, and
// link labels. Shared so every surface renders previews identically.
export function stripHtml(html: string | null | undefined): string {
  if (!html) return "";
  const tmp = document.createElement("div");
  tmp.innerHTML = html;
  // Hidden content stays hidden here too. This is what builds the one-line
  // previews in the rail and the room list — text that someone marked as a
  // spoiler must not arrive unasked in a sidebar, which is the one place
  // nobody chose to look.
  tmp.querySelectorAll(".spoiler").forEach((el) => {
    el.replaceWith(document.createTextNode("spoiler"));
  });
  return tmp.textContent ?? "";
}
