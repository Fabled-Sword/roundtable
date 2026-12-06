import type { Notification } from "../api/notifications";

// What a notification says, in one place.
//
// The bell and the notifications page each had their own copy of this switch,
// and they had already drifted: the bell fell through to "sent you a
// notification" for every group and handle notification the page spelled out.
// Two maps, one of them quietly wrong, is what a third one adding "photo_tag"
// would have made permanent.
//
// Kinds are the server's `NOTIFICATION_KINDS` (models/notification.py). Reads as
// "<Actor> <phrase>", except where the phrase is a whole sentence.
export function notificationPhrase(kind: string): string {
  switch (kind) {
    case "mention":
      return "mentioned you";
    // Nothing sends this kind; rows that already carry it still render.
    case "comment_on_post":
      return "commented on your post";
    // Never sent, by design. Replying notifies nobody: a reply is how a
    // conversation threads, so notifying per
    // reply turns a busy exchange into a notification per message. Promotion is
    // the verb for reaching somebody who is not watching. The case stays because
    // the kind is whitelisted, so reversing that is a change at the emitter and
    // nowhere else.
    case "reply":
      return "replied to you";
    case "report":
      return "reported content for review";
    case "appeal":
      return "appealed their suspension";
    case "achievement":
      return "You earned a new badge 🏅";
    case "level_up":
      return "You reached a new level ⭐";
    case "handle_request":
      return "requested a handle change";
    case "handle_approved":
      return "approved your handle change";
    case "handle_rejected":
      return "declined your handle change";
    // Historical only — nothing writes this since invitations replaced adds.
    case "group_added":
      return "added you to a group";
    case "group_invite":
      return "invited you to a group";
    case "group_join_request":
      return "asked to join your group";
    case "group_join_approved":
      return "let you into their group";
    case "group_submitted":
      return "proposed a group for review";
    case "group_approved":
      return "approved your group";
    case "group_rejected":
      return "didn't approve your group";
    // Ownership. The `revoked` half only ever arrives when an INSTANCE ADMIN
    // moved the space — an owner who handed theirs on is not told what they
    // just did — so the phrasing can say plainly that it happened to them.
    case "group_owner_granted":
      return "made you the owner of a space";
    case "group_owner_revoked":
      return "moved your space to a new owner";
    // Avoids the word "tag": `tags` already means the purpose labels on threads,
    // and this is a claim about a person, not a label on a thing.
    case "photo_tag":
      return "said you're in a photo";
    // What happened is that a stretch of conversation became a thread — so it
    // names the act, not the message, and lands on the post rather than on any
    // one thing somebody said.
    case "promoted":
      return "promoted a conversation you were in";
    // No emoji in the phrase: the notification list shows one line per item and
    // WHICH emoji is a detail you get by following it, while WHO reacted is the
    // part that decides whether you bother.
    case "reaction":
      return "reacted to what you wrote";
    // Its own line because it is the rare one — a few a month at most — and
    // folding it into "reacted" would bury the thing meant to stand out.
    case "gold_star":
      return "gave you a gold star 🌟";
    // Membership. Each names the CAUSE, and the detail — which channels opened
    // or closed — is a second line the caller renders from `context`, so a role
    // that opens four channels stays ONE notification rather than four.
    case "role_granted":
      return "gave you a new role";
    case "role_revoked":
      return "removed one of your roles";
    case "room_added":
      return "added you to a conversation";
    // Actorless: nobody did it, the pledge did. A whole sentence, like
    // `achievement`; which space or role is the detail line.
    case "pledge_granted":
      return "Your Patreon pledge gave you access";
    case "pledge_lapsed":
      return "Your Patreon pledge has ended";
    default:
      return "sent you a notification";
  }
}

/** Kinds that read as a complete sentence, so the actor's name shouldn't
 *  precede them. */
export function isSelfContained(kind: string): boolean {
  return kind === "achievement" || kind === "level_up" || kind === "pledge_granted" || kind === "pledge_lapsed";
}

/**
 * The second line: the noun the phrase leaves out.
 *
 * Separate from the phrase because the phrase is per KIND (a push over the
 * socket is a kind and a name, not a fetched row), and this is per ROW.
 * - For a membership change it is the nested half. "You're now a Moderator" is
 *   the event, "that opens #mods and #staff" is the consequence, and the point
 *   of one notification per cause is that the reader gets both without four
 *   alerts.
 * - For a badge or a level it is the whole point. "You earned a new badge"
 *   with no name left the reader not knowing what they had achieved.
 *
 * Returns null when there is nothing to add, which is ordinary: a role can open
 * no channels at all and still be worth being told about.
 */
export function notificationDetail(n: Notification): string | null {
  const context = n.context;
  if (!context) return null;
  if (n.kind === "achievement" && context.badge) {
    const { icon, name, description } = context.badge;
    return description ? `${icon} ${name} — ${description}` : `${icon} ${name}`;
  }
  // "Now", because it IS now: the server knows the level the member holds, not
  // the one this particular notification was sent for.
  if (n.kind === "level_up" && context.level) {
    return `You're level ${context.level} now`;
  }
  const role = context.role?.name ?? "That role";
  const names = (context.rooms ?? [])
    .map((r) => `#${r.name ?? "untitled"}`)
    .join(", ");
  if (n.kind === "pledge_granted" || n.kind === "pledge_lapsed") {
    const granted = n.kind === "pledge_granted";
    if (context.space) {
      return granted ? context.space.name : `${context.space.name} — no longer one of your spaces`;
    }
    if (n.source_type !== "role") return null;
    if (granted) return names ? `${role} — opens ${names}` : role;
    return names ? `${role} — ${names} no longer in your channels` : role;
  }
  if (n.kind === "role_granted") {
    return names ? `${role} — opens ${names}` : role;
  }
  if (n.kind === "role_revoked") {
    // Said in the past tense and about the ROOMS, because what the reader
    // noticed is a channel missing from their rail, not a title missing from
    // their profile.
    return names ? `${role} — ${names} no longer in your channels` : role;
  }
  if (n.kind === "room_added" && context.room) {
    return `#${context.room.name ?? "untitled"}`;
  }
  return null;
}
