import { ApiError } from "../api/client";

// Why an add was refused, in words.
//
// Pure and separate from the component because these four refusals are the
// feature's whole surface — a tag that can't happen has to explain itself well
// enough that nobody tries again, especially the permanent one.
//
// Note what is deliberately NOT said: the server answers `cannot_add` both for
// "no such person" and for "they can't see this photo", and this copy keeps
// them together. Told apart, the endpoint would answer membership questions
// about private rooms one name at a time.
export function addPersonMessage(err: unknown): string {
  // Normalized to an object first: a non-ApiError (a fetch TypeError, say) has
  // no body at all, and ApiError.body is `unknown` — it is whatever the server
  // sent, which on a 502 from a proxy is not JSON.
  const body =
    err instanceof ApiError && err.body && typeof err.body === "object"
      ? (err.body as Record<string, unknown>)
      : {};
  const code = typeof body.error === "string" ? body.error : "";
  switch (code) {
    case "removed_from_photo":
      // The one refusal that is permanent, so it says which kind it is: "they
      // took themselves out" and "someone took them out" call for different
      // things next — an apology, or a word with the photo's owner.
      return body.self_removed
        ? "They took themselves out of this photo, so they can’t be added back."
        : "They were removed from this photo, so they can’t be added back.";
    case "already_added":
      return "They’re already in this photo.";
    case "cannot_add":
      return "They can’t be added to this photo.";
    default:
      return "Couldn’t add them. Try again.";
  }
}

/** The warning shown before a removal, which is permanent either way. */
export function removalWarning(self: boolean): string {
  return self
    ? "You won’t be able to be added back to this photo — not by anyone."
    : "They won’t be able to be added back to this photo — not by anyone, including you.";
}
