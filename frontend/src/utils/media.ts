/**
 * A stored media relpath as something an `<img>` can load.
 *
 * The server hands back relpaths (`2026/08/abc.webp`) rather than URLs, because
 * where they are served from is the server's business and not a thing to bake
 * into every stored row. Anything already absolute is passed through untouched,
 * so a full URL from somewhere else still works.
 *
 * Extracted from UserAvatar, which carried a note that this resolution "used to
 * be copy-pasted across every card, rail, and menu" — true again the moment a
 * space got a picture of its own, since a space is not a member and does not
 * render through UserAvatar.
 */
export function mediaUrl(path: string | null | undefined): string | null {
  if (!path) return null;
  return path.startsWith("/") ? path : `/media/${path}`;
}
