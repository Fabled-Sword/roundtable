import type { RoleBadgeData } from "../api/roles";

/**
 * Who a room is for, as one word.
 *
 * The server stores the answer in two fields — `auto_join` and `auto_role_ids` —
 * and the combination is not self-explaining: `auto_join` with no roles and
 * `auto_join` with roles are opposite kinds of room, and "no roles picked" looks
 * exactly like "not configured yet" in a set of unticked boxes. That ambiguity
 * is how somebody publishes a room they meant to restrict, so every surface that
 * shows or edits an audience reads the answer from here rather than deciding for
 * itself.
 */
export type AudienceKind = "everyone" | "roles" | "chosen";

export function audienceKind(autoJoin: boolean, roleIds: string[]): AudienceKind {
  // `auto_join` off is the only hand-managed case, and it is checked FIRST: a
  // hand-managed room may still carry stale role ids, and reading those would
  // describe it as something it is not.
  if (!autoJoin) return "chosen";
  return roleIds.length > 0 ? "roles" : "everyone";
}

/**
 * The chip on a collapsed row: "Everyone", "Moderator, Curator", or
 * "Chosen members".
 *
 * Named roles in badge order — the same order they are drawn in everywhere
 * else — so somebody scanning the list is not asked to re-learn an ordering.
 */
export function audienceLabel(
  autoJoin: boolean,
  roleIds: string[],
  roles: RoleBadgeData[],
): string {
  const kind = audienceKind(autoJoin, roleIds);
  if (kind === "chosen") return "Chosen members";
  if (kind === "everyone") return "Everyone";
  const named = [...roles]
    .sort((a, b) => b.position - a.position || a.name.localeCompare(b.name))
    .filter((r) => roleIds.includes(r.id))
    .map((r) => r.name);
  // A room whose roles have all been deleted is turned hand-managed by the
  // server before the delete lands, so this should not happen — but a chip that
  // renders empty would read as "Everyone", which is the one wrong answer that
  // matters.
  return named.length ? named.join(", ") : "Selected roles";
}
