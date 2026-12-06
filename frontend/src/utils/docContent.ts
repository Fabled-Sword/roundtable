// Does a TipTap doc render to anything visible?
//
// Mirrors `doc_has_content` in src/roundtable/content/bodies.py — the server
// rejects a blank body outright, and this keeps a composer from offering to
// send one, so the user gets a no-op instead of an error. Keep the two in sync.
//
// TipTap's own `isEmpty` is not enough: a doc holding a single space is not
// empty by its definition, but renders as a message with nothing in it, which
// is how blank messages got sent.

// Nodes that are content on their own, with no text: the image IS the message,
// a card carries its URL in attrs, a mention its label, a rule draws a divider.
const CONTENT_NODE_TYPES = new Set(["image", "linkCard", "mention", "horizontalRule"]);

export function docHasContent(node: unknown): boolean {
  if (typeof node !== "object" || node === null) return false;
  const n = node as { type?: unknown; text?: unknown; content?: unknown };
  if (typeof n.type === "string" && CONTENT_NODE_TYPES.has(n.type)) return true;
  if (typeof n.text === "string" && n.text.trim()) return true;
  return Array.isArray(n.content) && n.content.some(docHasContent);
}
