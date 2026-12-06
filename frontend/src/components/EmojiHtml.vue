<template>
  <component
    :is="tag"
    ref="root"
    :class="['rt-body', { 'rt-jumbo': jumbo }]"
    v-html="rendered"
    @click="onClick"
    @keydown="onKeyDown"
  ></component>
</template>

<script setup lang="ts">
// Renders sanitized body HTML with :shortcode: custom emoji resolved to
// images via the app-wide registry. Reactive: emoji light up when the
// registry loads / an admin adds one. Click-to-load: an embeddable link card
// (data-embed) loads its sandboxed player inline instead of navigating.
//
// Kept out of the template on purpose: a comment before the root element
// makes this component multi-root, and Vue cannot auto-inherit fallthrough
// attributes onto a fragment — so a `class` from the call site is silently
// dropped. Several call sites pass one.
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { useImageViewer } from "../composables/useImageViewer";
import { useEmojiStore } from "../stores/emoji";
import { bodyText, jumboEmojiCount, substituteEmoji } from "../utils/emojiHtml";
import { fetchLinkEmbed } from "../api/links";
import { transcodeApi } from "../api/media";

const props = withDefaults(
  defineProps<{
    html: string | null;
    tag?: string;
    /** Whether the viewer wrote this body.
     *
     * It has to be told from outside: `body_html` is rendered once and read by
     * everyone, so it cannot say whose it is. Only the author is offered
     * anything to DO about an upload that failed to convert, and only the
     * author is shown WHY — the reason is a separate, owner-only fetch for
     * exactly that reason. Everyone else sees that it failed, which is honest
     * and needs no controls.
     */
    own?: boolean;
    /** Whether this body's animations may start themselves.
     *
     * Decided by the transcript, not here: the rule is about a message's
     * POSITION among its neighbours (utils/autoplayWindow.ts), and a component
     * rendering one body cannot see the others. Default false, so every surface
     * that shows a body without opting in — a reply thread, a forward preview,
     * a search result — gets the badge and waits to be pressed.
     */
    autoplay?: boolean;
  }>(),
  { tag: "div", own: false, autoplay: false },
);
const root = ref<HTMLElement | { $el: HTMLElement } | null>(null);
// One viewer for the whole app, not one per message — see useImageViewer.
const viewer = useImageViewer();
const store = useEmojiStore();
const router = useRouter();
const rendered = computed(() => substituteEmoji(props.html ?? "", store.byShortcode));
// An emoji-only body renders large. Tested against the body's TEXT, not its
// HTML — a body arrives wrapped in tags, and every one of them would fail the
// "is this an emoji" check.
const jumbo = computed(() => jumboEmojiCount(bodyText(props.html ?? ""), store.byShortcode) !== null);

/**
 * Whether this picture is still under a spoiler cover.
 *
 * The cover is on the `<img>`; the play button would be its sibling inside the
 * wrapper, which is exactly why this needs asking. A control that sits OUTSIDE
 * the covered element can be clicked without uncovering it, and starting an
 * animation somebody has not agreed to see is the one thing a spoiler exists to
 * prevent — blurred or not, it would be moving.
 */
function covered(wrap: HTMLElement): boolean {
  const img = wrap.querySelector("img");
  return !!img?.classList.contains("spoiler") && !img.classList.contains("revealed");
}

/**
 * Start one paused animation. Returns whether there was one to start.
 *
 * Swapping `src`, not adding an element: the still stays on screen until the
 * animation has decoded, so the picture never blinks out — and the browser
 * keeps the layout box it already measured, so nothing below it jumps.
 *
 * One function for both routes in, because a tap and an autoplay must leave the
 * DOM in the same state. They did not, at first: only the click path removed
 * the play button, so an autoplayed GIF kept a button offering to start what
 * was already running.
 */
function play(wrap: HTMLElement): boolean {
  if (wrap.classList.contains("is-playing") || covered(wrap)) return false;
  const img = wrap.querySelector("img");
  const moving = img?.dataset.animated;
  if (!img || !moving) return false;
  img.src = moving;
  wrap.classList.add("is-playing");
  // The invitation has been accepted; leaving it on screen over a moving
  // picture would be offering something that has already happened.
  wrap.querySelector(".rt-anim-play")?.remove();
  return true;
}

/** Run one of the owner's controls, and reflect the answer in place.
 *
 * The button is disabled while in flight and its label carries the outcome —
 * a control that silently does nothing is the failure this whole feature is
 * about, and it would be a poor joke to reproduce it here.
 */
async function runAnimAction(btn: HTMLButtonElement): Promise<void> {
  const id = btn.dataset.mediaId;
  const wrap = btn.closest(".rt-hold") as HTMLElement | null;
  if (!id || !wrap || btn.disabled) return;
  const was = btn.textContent;
  btn.disabled = true;
  try {
    if (btn.dataset.animAction === "retry") {
      await transcodeApi.retry(id);
      // The worker re-renders the body when it finishes, and the realtime
      // message_edited that follows repaints this. Until then, say so — the
      // placeholder becomes the spinner it was before it failed.
      wrap.dataset.transcode = "pending";
      const label = wrap.querySelector(".rt-hold-label");
      if (label) label.textContent = "Preparing this animation…";
      wrap.querySelector(".rt-anim-actions")?.remove();
      wrap.querySelector(".rt-hold-why")?.remove();
      delete wrap.dataset.actions;
    } else {
      await transcodeApi.discard(id);
      // The upload is gone. The re-render that follows drops the node from the
      // body entirely; removing the placeholder now is what the member sees.
      wrap.remove();
    }
  } catch {
    // The two 409s (already retried, source swept) and any network failure land
    // here. One honest label beats a toast the reader has to connect back to
    // the upload it came from.
    btn.textContent = "Couldn't";
    window.setTimeout(() => {
      btn.textContent = was;
      btn.disabled = false;
    }, 2000);
  }
}

/** The rendered root, whether `tag` resolved to an element or a component. */
function rootEl(): HTMLElement | null {
  const r = root.value;
  if (!r) return null;
  return r instanceof HTMLElement ? r : (r.$el as HTMLElement | null);
}

/**
 * Everything about this body that the server could not render.
 *
 * All three passes are client-side for the same underlying reason: `body_html`
 * is rendered once and read by everyone, so it cannot know who is looking or
 * where in the transcript it landed. Ownership, autoplay position, and the
 * reader's motion preference are all per viewer.
 *
 * Order is deliberate. Autoplay runs first so the play button is never injected
 * into a picture that is about to start on its own — cheaper than adding it and
 * removing it a line later, and it means a reader never sees the button flash.
 *
 * Runs after every render and marks what it has touched, so a repaint (an edit,
 * an emoji registry load) does not stack duplicates.
 */
function decorate(): void {
  const el = rootEl();
  if (!el) return;
  if (props.autoplay) {
    el.querySelectorAll<HTMLElement>(".rt-anim[data-animated]").forEach(play);
  }
  addPlayButtons(el);
  if (props.own) addOwnerActions(el);
}

/**
 * Give every still-paused animation a real button to start it.
 *
 * A CSS badge said "▶ GIF" here first, and looked right — but a pseudo-element
 * is not focusable, carries no accessible name, and cannot be reached without a
 * pointer. The picture is doing something on click, so the thing that says so
 * has to be a control: tab order, focus ring, and a label that names the
 * subject ("Play this animation") rather than repeating the glyph.
 *
 * The badge text stays visual — `aria-hidden` on the glyph — because "▶ GIF"
 * read aloud is noise next to the label that already says it.
 */
function addPlayButtons(el: HTMLElement): void {
  const paused = el.querySelectorAll<HTMLElement>(
    ".rt-anim[data-animated]:not(.is-playing):not([data-play])",
  );
  paused.forEach((wrap) => {
    // Left unmarked, not skipped permanently: uncovering re-runs this pass, and
    // the button appears then.
    if (covered(wrap)) return;
    wrap.dataset.play = "1";
    const b = document.createElement("button");
    b.type = "button";
    b.className = "rt-anim-play";
    b.setAttribute("aria-label", "Play this animation");
    const glyph = document.createElement("span");
    glyph.setAttribute("aria-hidden", "true");
    glyph.textContent = "▶ GIF";
    b.appendChild(glyph);
    wrap.appendChild(b);
  });
}

/**
 * Give an owned, failed upload its reason and its two ways out.
 *
 * The reason is FETCHED, one request per failed upload on screen, because it is
 * the one thing about this that cannot ride in the body: `body_html` is built
 * once and read by the whole room, and a decoder's complaint about somebody's
 * file — or a number naming the operator's ceiling — is not the room's.
 *
 * Marked before the request rather than after, so a repaint mid-flight does not
 * fire a second one for the same picture.
 */
function addOwnerActions(el: HTMLElement): void {
  const targets = el.querySelectorAll<HTMLElement>(
    '.rt-hold[data-transcode="failed"]:not([data-actions])',
  );
  targets.forEach((wrap) => {
    const id = wrap.dataset.mediaId;
    if (!id) return;
    wrap.dataset.actions = "1";
    void addReason(wrap, id);
    const bar = document.createElement("div");
    bar.className = "rt-anim-actions";
    bar.appendChild(button("Try again", "retry", id));
    bar.appendChild(button("Remove", "discard", id));
    wrap.appendChild(bar);
  });
}

/**
 * The expandable "why", under the owner's failed upload.
 *
 * Collapsed by default and never a modal: the member already knows the upload
 * failed — the placeholder says so — and what is behind this is a decoder
 * message that is useful to some people and noise to the rest. Whoever it means
 * nothing to gets the sentence that follows it, which is the actionable half.
 *
 * A failed fetch adds nothing at all rather than an apology about an
 * explanation. The controls beside it still work, which is what the member
 * needs; a second failure notice about the first would only be noise.
 */
async function addReason(wrap: HTMLElement, id: string): Promise<void> {
  let reason: string | null = null;
  try {
    const { data } = await transcodeApi.reason(id);
    reason = data?.error ?? null;
  } catch {
    return;
  }
  // `parentNode`, not `isConnected`: the condition being guarded is that a
  // repaint replaced this subtree while the request was in flight, and setting
  // v-html detaches the old nodes — which is exactly what nulls a parent.
  // `isConnected` additionally demands being in the live document, which is a
  // different question and one a detached render answers wrongly.
  if (!reason || !wrap.parentNode) return;
  const why = document.createElement("details");
  why.className = "rt-hold-why";
  const summary = document.createElement("summary");
  summary.textContent = "What went wrong";
  const detail = document.createElement("p");
  detail.className = "rt-hold-reason";
  // textContent, not innerHTML: this string comes back from the server but
  // quotes a decoder's message about a member's file, and a body is the last
  // place to start trusting one.
  detail.textContent = reason;
  const advice = document.createElement("p");
  advice.textContent =
    "If that doesn't tell you how to fix it, ask an admin — some of the limits it can hit are theirs to raise.";
  why.append(summary, detail, advice);
  // Above the buttons: read the reason, then choose what to do about it.
  wrap.insertBefore(why, wrap.querySelector(".rt-anim-actions"));
}

function button(label: string, action: string, id: string): HTMLButtonElement {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = label;
  b.dataset.animAction = action;
  b.dataset.mediaId = id;
  // The placeholder says what happened; the button says what it does. Together
  // they are the whole sentence a screen reader needs.
  b.setAttribute(
    "aria-label",
    action === "retry"
      ? "Try converting this upload again"
      : "Remove this upload, which did not convert",
  );
  return b;
}

onMounted(decorate);
watch(rendered, () => void nextTick(decorate));
watch(() => props.own, () => void nextTick(decorate));
// Autoplay only ever STARTS things. A message drifts out of the newest-ten
// window as others arrive, and stopping it then would be jarring — the reader
// is watching it. So this fires on the way in and does nothing on the way out,
// which is also why `play` is idempotent.
watch(() => props.autoplay, () => void nextTick(decorate));

/**
 * Uncover a spoiler.
 *
 * Handled here rather than per surface because this component IS the surface:
 * every body_html in the app is rendered by it, and the covered markup comes
 * from the server renderer, so there are no component instances to attach to.
 *
 * One-way and per element on purpose. There is no "cover it again" — you can't
 * unsee it, and a control offering to would be a lie — and one click uncovers
 * one thing rather than the whole message, so a reader who wanted the first
 * spoiler doesn't get the second for free.
 */
function revealSpoiler(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false;
  // `closest`, because the click usually lands on something INSIDE the cover:
  // a <strong>, a link, an emoji image.
  const el = target.closest(".spoiler");
  if (!el || el.classList.contains("revealed")) return false;
  el.classList.add("revealed");
  return true;
}

function onKeyDown(e: KeyboardEvent) {
  if (e.key !== "Enter" && e.key !== " ") return;
  if (!revealSpoiler(e.target)) return;
  e.preventDefault();
  // An uncovered animation earns its play button now — see addPlayButtons.
  decorate();
}

// Intercept clicks on an embeddable pebbling card: fetch the sandboxed player
// and swap it in, so video/audio plays inline and no third-party iframe loads
// until the member opts in. Non-embeddable cards keep their normal link behavior.
async function onClick(e: MouseEvent) {
  // A cover comes first: a spoiler wrapping a link must not follow the link on
  // the click that uncovers it — the reader asked to see it, not to leave.
  if (revealSpoiler(e.target)) {
    e.preventDefault();
    decorate();
    return;
  }
  const target = e.target as HTMLElement | null;

  // A picture in the transcript draws capped (`.rt-body img` in theme.css), so
  // tapping it is how you see the whole thing. Emoji and link-card thumbnails
  // are excluded: an emoji is punctuation, and a card's thumbnail belongs to the
  // card — clicking that should follow the link, which is what it already does.
  // The owner's retry / dismiss, before the picture handler — these sit ON TOP
  // of the image, so without this every tap would open the viewer instead.
  const action = target?.closest?.("[data-anim-action]") as HTMLButtonElement | null;
  if (action) {
    e.preventDefault();
    await runAnimAction(action);
    return;
  }

  // One picture, two gestures, and this line is the rule between them:
  //
  //   paused  -> the whole picture plays it
  //   playing -> the whole picture opens the viewer
  //
  // Resolved this way round because on a phone the badge is a ~60px target
  // inside a much larger one, and "I tapped the GIF and it opened full-size
  // instead of playing" is the worse miss of the two — the reader can see it
  // is offering to move. The button is not the only way to play, it is the
  // LABELLED, focusable way, which is what a pointerless reader needs and what
  // makes the gesture discoverable for everyone else.
  //
  // The cost is that expanding a paused animation takes two taps: play, then
  // tap again. That is the right cost, because the second tap now opens
  // something that moves rather than a frozen first frame.
  const anim = target?.closest?.(".rt-anim[data-animated]") as HTMLElement | null;
  if (anim && play(anim)) {
    e.preventDefault();
    return;
  }

  const picture = target?.closest?.(
    ".rt-body img:not(.rt-emoji):not(.link-card-thumb)",
  ) as HTMLImageElement | null;
  if (picture) {
    // A covered picture is not openable until it has been uncovered. The reveal
    // above returns early, so reaching here with .spoiler still set means this
    // click landed on something the reader has not asked to see.
    if (picture.classList.contains("spoiler") && !picture.classList.contains("revealed")) return;
    e.preventDefault();
    // A picture that is MOVING opens moving. `data-full` is a still — the
    // biggest rendition of the first frame — so preferring it here would freeze
    // an animation the reader was watching at the moment they asked to see it
    // bigger, which reads as the viewer being broken.
    //
    // Only when it is already playing: a paused one never reaches here (the
    // gesture rule above claims that tap), and the animation is capped well
    // below the still's full width anyway, so it is not the better source until
    // the reader has chosen motion over detail.
    const moving = picture.closest(".rt-anim.is-playing") ? picture.dataset.animated : null;
    // `data-full` is the full-resolution rendition; `src` is the smaller one
    // the transcript draws with. Falling back to src covers a body written
    // before the server sent both, and one whose source was too small to have
    // a second size — in either case src IS the full picture.
    const full = picture.dataset.full;
    viewer.open(moving || full || picture.currentSrc || picture.src, picture.alt ?? "");
    return;
  }

  // A forwarded message links back to where it was said. Routed rather than
  // followed, because body_html is raw markup and a plain <a> to an in-app path
  // reloads the whole application — and clicking through IS what a forward card
  // is for, so it is the one internal link in a body worth intercepting.
  // (Mentions still reload; that predates this and is left alone deliberately.)
  const forward = target?.closest?.("a.forward-card") as HTMLAnchorElement | null;
  if (forward) {
    const href = forward.getAttribute("href");
    if (href?.startsWith("/")) {
      e.preventDefault();
      void router.push(href);
    }
    return;
  }

  const card = target?.closest?.("a.link-card[data-embed]") as HTMLAnchorElement | null;
  if (!card) return;
  e.preventDefault();
  if (card.dataset.embedState) return; // already loading or loaded
  const url = card.getAttribute("data-card-url");
  if (!url) return;
  // Named for the card, not just "play": a `const play` here is in scope for
  // the WHOLE handler, so it shadowed the play() above and put the animation
  // branch in its temporal dead zone — a ReferenceError on the first click on
  // any body. Caught by vue-tsc; the rename is what stops it recurring.
  const cardPlay = card.querySelector(".link-card-play");
  card.dataset.embedState = "loading";
  cardPlay?.classList.add("is-loading");
  try {
    const { data } = await fetchLinkEmbed(url);
    if (data?.html) {
      const wrap = document.createElement("div");
      wrap.className = "link-card-embed";
      wrap.innerHTML = data.html; // server-sanitized: our own sandboxed iframe
      // Keep the host + title below the player (textContent, never HTML) so the
      // card still reads as itself after the thumbnail swaps for the video.
      const host = card.querySelector(".link-card-host")?.textContent?.trim();
      const title = card.querySelector(".link-card-title")?.textContent?.trim();
      if (host || title) {
        const cap = document.createElement("a");
        cap.className = "link-card-embed-cap";
        cap.href = card.getAttribute("href") ?? url;
        cap.target = "_blank";
        cap.rel = "noopener noreferrer nofollow";
        for (const [text, klass] of [[host, "link-card-host"], [title, "link-card-title"]] as const) {
          if (!text) continue;
          const span = document.createElement("span");
          span.className = klass;
          span.textContent = text;
          cap.appendChild(span);
        }
        wrap.appendChild(cap);
      }
      card.replaceWith(wrap);
    } else {
      card.dataset.embedState = "";
      cardPlay?.classList.remove("is-loading");
    }
  } catch {
    card.dataset.embedState = "";
    cardPlay?.classList.remove("is-loading");
  }
}
</script>
