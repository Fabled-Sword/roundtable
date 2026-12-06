// Slugify a name into a handle the same way the server does (lowercase, accents
// stripped, non-alphanumerics → hyphen, trimmed, capped at 20). Shared by the
// registration form and the profile handle-change request so client previews
// match what the backend will store.
export function slugifyHandle(s: string): string {
  return s
    .normalize("NFKD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "-")
    .replace(/-+/g, "-")
    .replace(/^[-_]+|[-_]+$/g, "")
    .slice(0, 20);
}
