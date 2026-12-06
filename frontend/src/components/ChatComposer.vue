<template>
  <!-- One row: the tools, the field, the hint. It was three stacked bands and
       stood ~5rem tall before a word was typed, which is a lot of the channel
       spent on an empty box. It grows downward from a
       single line as the text wraps — items-end so the tools stay on the last
       line rather than drifting to the middle of a tall field. -->
  <div class="border-t-hairline px-2 py-1.5 compose-surface">
    <!-- Says which mode this is, because the field looks the same in both and
         a rewrite that reads as a new message is how somebody sends their edit
         to the room twice. -->
    <div v-if="isEditing" class="flex items-center gap-2 px-1 pb-1 text-xs">
      <Pencil :size="12" class="text-accent shrink-0" />
      <span class="text-ash">Editing your message</span>
      <button
        type="button"
        class="ml-auto text-ash hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        @click="emit('cancelEdit')"
      >
        Cancel
      </button>
    </div>
    <div class="flex items-end gap-2">
      <div class="flex items-center gap-1 shrink-0">
        <!-- One button for everything that INSERTS. Four permanent icons cost
             the field the width it needs more than they do, and each new one
             took another slice — the app solved this the
             same way when its actions moved into a sheet. The spoiler stays
             out, below: it acts on what you have already typed and has to show
             whether it is on. -->
        <AnchoredPopover v-model:open="menuOpen" class="flex items-center" panel-class="bottom-full mb-1 left-0 w-44 bg-iron border-hairline rounded-lg shadow-lg py-1" panel-role="menu">
          <template #trigger>
            <button
              type="button"
              class="flex items-center p-1 text-ash hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
              :aria-expanded="menuOpen"
              aria-haspopup="menu"
              aria-label="Attach or insert"
              title="Attach or insert"
              @click="toggleMenu"
            >
              <Plus :size="18" />
            </button>
          </template>
          <button
            v-for="item in insertItems"
            :key="item.label"
            type="button"
            role="menuitem"
            class="w-full flex items-center gap-2 px-3 py-1.5 text-sm text-vellum hover:text-parchment hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            @click="item.run()"
          >
            <component :is="item.icon" :size="15" />
            <span>{{ item.label }}</span>
          </button>
        </AnchoredPopover>
        <input ref="fileInput" type="file" accept="image/*" class="hidden" @change="onImagePicked" />
        <!-- No accept filter: the server's allowlist is the authority, and a
             filter here would quietly disagree with it the moment an operator
             changed theirs. -->
        <input ref="anyFileInput" type="file" class="hidden" @change="onFilePicked" />
        <!-- Cover the selection (or the selected picture) until a reader asks
             for it. Pressed state matters here: what's under a spoiler is
             invisible by design, so the toolbar is the only place the author
             can confirm they actually marked it — which is why this one did not
             move into the menu. -->
        <button
          type="button"
          @click="toggleSpoiler"
          class="flex items-center p-1 rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          :class="spoilerActive ? 'text-accent' : 'text-ash hover:text-vellum'"
          :aria-pressed="spoilerActive"
          aria-label="Mark as spoiler"
          title="Spoiler (Ctrl+Shift+S)"
        >
          <EyeOff :size="18" />
        </button>
        <AnchoredPopover v-model:open="emojiOpen" class="flex items-center" panel-class="bottom-full mb-1 left-0">
          <EmojiPicker @select="insertEmoji" />
        </AnchoredPopover>
      </div>
      <EditorContent v-if="editor" :editor="editor" class="chat-input flex-1 min-w-0" />
      <!-- Only where there's room for it: on a narrow screen the field is worth
           more than the reminder, and there's no hardware Enter to explain. -->
      <span class="hidden lg:block shrink-0 text-ash text-xs whitespace-nowrap">
        {{ hint }}
      </span>
    </div>
    <!-- A refused attachment says so under the field it was refused from, and
         clears itself the moment anything else is attached. -->
    <p v-if="attachError" class="px-1 pt-1 text-error text-xs" role="alert">{{ attachError }}</p>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { EditorContent, useEditor, type Content } from "@tiptap/vue-3";
// The core Editor, which the vue binding's extends — `onCreate` hands back that
// one, and `seed` only reads and replaces the document.
import type { Editor } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import Link from "@tiptap/extension-link";
import Placeholder from "@tiptap/extension-placeholder";
import { EyeOff, ImagePlus, ListChecks, Paperclip, Pencil, Plus, Smile } from "lucide-vue-next";

import {
  FileAttachment,
  LinkCard,
  RoleMention,
  RoundtableImage,
  RoundtableMention,
  Spoiler,
} from "../tiptap/extensions";
import { dragHasFiles, imageFilesFrom, uploadAndInsertImages } from "../utils/imagePaste";
import { watchHeldImages } from "../utils/transcodeWatch";
import { uploadFile } from "../api/media";
import { apiDetail } from "../api/client";
import { useConfigStore } from "../stores/config";
import { createLinkPreviewer, previewLink } from "../utils/linkPreview";
import { docHasContent } from "../utils/docContent";
import { type TipTapDoc } from "../api/posts";
import type { ChatMessage as Msg } from "../api/chat";
import { clearDraft, loadDraft, saveDraft } from "../utils/drafts";
import EmojiPicker from "./EmojiPicker.vue";
import AnchoredPopover from "./AnchoredPopover.vue";

const props = defineProps<{
  roomId: string;
  /**
   * A message being rewritten, or null for the ordinary "say something" case.
   *
   * The composer is reused for this rather than the plain text box that used to
   * do it, because that box could only hold text: an edit through it silently
   * replaced every mention, image, attachment and spoiler in the message with
   * nothing. What CREATES a message and what CHANGES it have to understand the
   * same things, or editing is a way to lose content by accident.
   */
  editing?: Msg | null;
  /** Whether ↑ has anything to reach for — drives the hint, nothing else. The
   *  room's history is the conversation's to know, not the composer's. */
  canEditLast?: boolean;
  /** Where an unsent message is kept, when it isn't the room's own box: a reply
   *  on a post is written in its room but must not share the channel's draft. */
  draftKey?: string;
  /** Leave Poll out of the menu, where a poll has nowhere to pin. */
  noPoll?: boolean;
}>();
const draftKey = computed(() => props.draftKey ?? props.roomId);
const emit = defineEmits<{
  send: [doc: TipTapDoc];
  saveEdit: [doc: TipTapDoc];
  cancelEdit: [];
  // ↑ pressed with nothing typed. The composer doesn't know which message that
  // means — it holds a document, not the room's history — so it says what
  // happened and the conversation decides what to open.
  editLast: [];
  askPoll: [];
}>();

const isEditing = computed(() => !!props.editing);

/**
 * The one line of help beside the field, saying whatever is most use right now.
 *
 * An empty box is the only place ↑ does anything, and it is also the moment
 * "Enter to send" has nothing to send — so the slot is free, and a shortcut
 * nobody can see is a shortcut nobody has. `isEmpty` is reactive here because
 * @tiptap/vue-3 re-triggers the editor ref on every transaction.
 */
const hint = computed(() => {
  if (isEditing.value) return "Enter to save · Esc to cancel";
  if (props.canEditLast && editor.value?.isEmpty) return "↑ to edit your last message";
  return "Enter to send · Shift+Enter for newline";
});
// A second is long enough to coalesce typing, short enough that a crash costs
// at most a sentence.
const DRAFT_SAVE_MS = 800;
const configStore = useConfigStore();
const fileInput = ref<HTMLInputElement | null>(null);
const anyFileInput = ref<HTMLInputElement | null>(null);
const menuOpen = ref(false);
const attachError = ref<string | null>(null);

function toggleMenu() {
  menuOpen.value = !menuOpen.value;
  if (menuOpen.value) emojiOpen.value = false;
}

// What the + offers. A list rather than four hand-written rows: they differ
// only in glyph, word and what they do.
const insertItems = computed(() => [
  { label: "Photo", icon: ImagePlus, run: () => { menuOpen.value = false; triggerImage(); } },
  { label: "File", icon: Paperclip, run: () => { menuOpen.value = false; anyFileInput.value?.click(); } },
  // Not while editing. Asking a poll REPLACES the composer with the poll
  // builder and then sends a new message — there is no such thing as adding a
  // poll to a message that already exists, and offering it here would end an
  // edit by silently discarding it.
  ...(isEditing.value || props.noPoll
    ? []
    : [{ label: "Poll", icon: ListChecks, run: () => { menuOpen.value = false; emit("askPoll"); } }]),
  { label: "Emoji", icon: Smile, run: () => { menuOpen.value = false; emojiOpen.value = true; } },
]);
const emojiOpen = ref(false);

// Whether the caret sits in covered content — drives the button's pressed
// state. `computed` off the editor's own state, so it also tracks a spoiler
// applied by the keyboard shortcut.
const spoilerActive = computed(() => {
  const ed = editor.value;
  if (!ed) return false;
  return ed.isActive("spoiler") || ed.isActive("image", { spoiler: true });
});

// One control for two shapes. A mark can only wrap inline text, so a selected
// picture takes an attribute instead — same word, same button, because "cover
// this" is one idea to the person using it.
function toggleSpoiler() {
  const ed = editor.value;
  if (!ed) return;
  if (ed.isActive("image")) {
    const covered = ed.getAttributes("image").spoiler === true;
    ed.chain().focus().updateAttributes("image", { spoiler: !covered }).run();
    return;
  }
  ed.chain().focus().toggleMark("spoiler").run();
}

// Unicode glyphs insert directly; a custom emoji inserts its :shortcode:, which
// renders inline on display via EmojiHtml.
function insertEmoji(token: string) {
  emojiOpen.value = false;
  editor.value?.chain().focus().insertContent(token).run();
}

// TipTapDoc is our own loose shape for a document on the wire (`content:
// unknown[]`), which is deliberately weaker than TipTap's own JSONContent — the
// server is the authority on what a body may contain, not the editor's types.
// One cast at the boundary rather than tightening a type used by every API
// call.
const asContent = (doc: TipTapDoc) => doc as unknown as Content;

const editor = useEditor({
  extensions: [
    StarterKit.configure({ heading: false }),
    Link.configure({ openOnClick: false }),
    RoundtableImage,
    RoundtableMention,
    // The `@` picker offers both and inserts whichever was chosen, so the
    // schema has to know this node or the insert is silently dropped.
    RoleMention,
    LinkCard,
    FileAttachment,
    Spoiler,
    Placeholder.configure({ placeholder: "Message…" }),
  ],
  editorProps: {
    handleKeyDown: (_view, event) => {
      // Enter sends; Shift+Enter is a newline. When the mention popup is open it
      // consumes Enter first (its plugin runs before this handler).
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        submit();
        return true;
      }
      // ↑ from an empty box rewrites your last message (Discord, Slack, IRC).
      // `isEmpty` rather than the send path's `docHasContent`: a box holding
      // one space counts as empty to that rule, and opening an edit over it
      // would swallow a character somebody had just typed. Nothing typed at
      // all is the only unambiguous case, and it is also the only one where ↑
      // has nothing else to do — there is no line above to move the caret to.
      if (event.key === "ArrowUp" && !props.editing && editor.value?.isEmpty) {
        event.preventDefault();
        emit("editLast");
        return true;
      }
      // Only while editing: Esc in the ordinary composer belongs to whatever
      // popup is open over it, and stealing it would make the emoji picker
      // impossible to dismiss.
      if (event.key === "Escape" && props.editing) {
        event.preventDefault();
        emit("cancelEdit");
        return true;
      }
      return false;
    },
    handlePaste: (_view, event) => {
      const images = imageFilesFrom(event.clipboardData);
      if (images.length && editor.value) {
        void uploadAndInsertImages(editor.value, images);
        return true;
      }
      const text = event.clipboardData?.getData("text/plain")?.trim();
      if (text && /^https?:\/\/\S+$/.test(text)) {
        // Skeleton first, so a pasted URL is visibly THERE while it resolves
        // rather than vanishing from the composer until the fetch returns.
        previewer.attempted.add(text);
        void previewLink(editor.value!, text);
        return true;
      }
      return false;
    },
    // A file dropped ON the editor is claimed here and then done nothing with,
    // on purpose. Returning true is what stops ProseMirror inserting its own
    // `blob:` image node — the node the server later drops, leaving an empty
    // message — while the event still bubbles to the conversation's drop
    // handler, which owns every drop in the room and knows how to attach the
    // kinds of file this one cannot. One owner, or a drop on the composer
    // uploads twice.
    handleDrop: (_view, event) => dragHasFiles((event as DragEvent).dataTransfer),
  },
  // Typed links preview too, not just pasted ones — debounced, appended at the
  // end so the card never lands under the cursor mid-sentence.
  onUpdate: () => {
    previewer.schedule();
    // An edit is not a draft. Saving it under the room's key would overwrite
    // whatever unsent message was waiting there — and then restore the edited
    // text into the composer as if somebody had typed it.
    if (!props.editing) scheduleDraftSave();
  },
  onCreate: ({ editor: created }) => {
    if (props.editing) {
      seed(created, props.editing.body_html ?? "");
      return;
    }
    const saved = loadDraft(draftKey.value);
    if (saved) seed(created, asContent(saved));
  },
});

/**
 * Put content in the box, and pick up watching anything still converting in it.
 *
 * Every route into the composer goes through here — a restored draft, an edit
 * opened over an existing message, a room change — because all three can carry
 * a picture whose animation had not landed when it was written. Without the
 * second half, one of those would restore a spinner that never resolves, which
 * is the failure this whole feature exists to stop rather than reproduce.
 */
function seed(e: Editor, content: Content) {
  e.commands.setContent(content, false);
  watchHeldImages(e);
}

// Keeping an unsent message. Debounced rather than per keystroke: this is a
// JSON serialise plus a synchronous storage write, and a draft that is at most
// a second stale is a draft nobody notices losing.
let draftTimer: ReturnType<typeof setTimeout> | undefined;
function scheduleDraftSave() {
  clearTimeout(draftTimer);
  draftTimer = setTimeout(() => {
    const doc = editor.value?.getJSON() as unknown as TipTapDoc | undefined;
    if (doc) saveDraft(draftKey.value, doc);
  }, DRAFT_SAVE_MS);
}

/** Put the current text away under `key`, now rather than in a moment. */
function flushDraft(key: string) {
  clearTimeout(draftTimer);
  const doc = editor.value?.getJSON() as unknown as TipTapDoc | undefined;
  if (doc) saveDraft(key, doc);
}

// This component is REUSED when the member switches channels — RoomView swaps
// the room id rather than the component — so the outgoing room's text has to be
// put away and the incoming room's fetched, by hand. Without it, switching
// rooms would carry one room's half-written message into another.
watch(draftKey, (nextKey, previousKey) => {
  // An edit belongs to a message in a room; leaving that room abandons it, and
  // the parent clears `editing` — but the draft bookkeeping below must not run
  // in the meantime or the edited text would be filed as the old room's draft.
  if (props.editing) return;
  if (previousKey) flushDraft(previousKey);
  const saved = loadDraft(nextKey);
  if (editor.value) seed(editor.value, saved ? asContent(saved) : "");
});

// Seeded from the message's stored HTML, which TipTap parses back into the real
// doc — every custom node defines parseHTML, so mentions, pictures, attachments
// and spoilers come back as themselves rather than as the text around them.
// `body_json` is not on the wire, so this is the route.
watch(
  () => props.editing?.id,
  (id) => {
    const e = editor.value;
    if (!e) return;
    if (id) {
      seed(e, props.editing?.body_html ?? "");
      e.commands.focus("end");
    } else {
      // Back to the ordinary composer: whatever was half-typed before the edit
      // began is still on disk, so restore it rather than clearing to nothing.
      const saved = loadDraft(draftKey.value);
      seed(e, saved ? asContent(saved) : "");
    }
  },
);

const previewer = createLinkPreviewer(() => editor.value ?? undefined);

function submit() {
  const e = editor.value;
  if (!e) return;
  const doc = e.getJSON() as unknown as TipTapDoc;
  if (props.editing) {
    // Same emptiness rule as a send: an edit down to nothing is a delete, and
    // deleting is its own deliberate action rather than something you can
    // arrive at by holding backspace.
    if (!docHasContent(doc)) return;
    emit("saveEdit", doc);
    return;
  }
  // Not `e.isEmpty`: a doc holding a single space isn't empty by TipTap's
  // definition but renders as a message with nothing in it. This is the same
  // rule the server enforces, so a blank send is a no-op rather than a 400.
  if (!docHasContent(doc)) return;
  // Send immediately — never wait on a link preview. Anything still unresolved
  // is unfurled server-side after the write (links/backfill.py), so being fast
  // costs you nothing.
  e.commands.clearContent();
  previewer.reset();
  // Sent is not saved: the draft dies with the send, not on the next debounce.
  clearTimeout(draftTimer);
  clearDraft(draftKey.value);
  emit("send", doc);
}

function triggerImage() {
  fileInput.value?.click();
}

/**
 * Attach a file that isn't a picture.
 *
 * Checked against the instance's own rules BEFORE the upload starts: a member
 * who watches a 40MB archive upload and then reads "that isn't allowed here"
 * has been told at the worst possible moment. The server checks again — this is
 * courtesy, not enforcement — and its wording wins when it does refuse, because
 * that is the rule that actually applied.
 */
async function attachOne(file: File) {
  const cfg = configStore.config;
  const maxMb = cfg?.attachment_max_mb ?? 0;
  const allowed = cfg?.attachment_extensions ?? [];
  const ext = file.name.includes(".") ? file.name.split(".").pop()!.toLowerCase() : "";
  if (maxMb && file.size > maxMb * 1024 * 1024) {
    attachError.value = `That file is over the ${maxMb}MB limit here.`;
    return;
  }
  if (allowed.length && !allowed.includes(ext)) {
    attachError.value = `${ext ? `.${ext}` : "That kind of"} files aren't allowed here.`;
    return;
  }

  try {
    const asset = await uploadFile(file);
    editor.value
      ?.chain()
      .focus()
      .insertContent({
        type: "fileAttachment",
        attrs: { mediaId: asset.id, filename: asset.filename, byteSize: asset.byte_size },
      })
      .run();
  } catch (err) {
    // The server's wording when it gave one — it knows which rule refused.
    attachError.value = apiDetail(err) ?? "Couldn't attach that. Try again.";
  }
}

async function onFilePicked(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  attachError.value = null;
  await attachOne(file);
}

async function onImagePicked(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file || !editor.value) return;
  await uploadAndInsertImages(editor.value, [file]);
}

/**
 * Take a handful of files however they arrived — the picker, or dropped
 * anywhere on the conversation.
 *
 * The SAME path as the buttons, and that is the point of exposing it rather
 * than teaching the drop target to upload: the size and extension checks are
 * the interesting part of attaching, and a second copy of them is how a drop
 * ends up allowed where a click is refused.
 *
 * Pictures and everything else go different ways because they end up as
 * different nodes — an image renders inline, a file becomes an attachment card.
 */
async function acceptFiles(files: File[]) {
  if (!files.length || !editor.value) return;
  attachError.value = null;
  const images = files.filter((f) => f.type.startsWith("image/"));
  const rest = files.filter((f) => !f.type.startsWith("image/"));
  if (images.length) await uploadAndInsertImages(editor.value, images);
  // Sequential: each one reports its own refusal into the same line, and two
  // uploads racing to write it would leave whichever lost the race unexplained.
  for (const file of rest) await attachOne(file);
  editor.value?.commands.focus("end");
}

// Let parents focus the input when a room opens / is switched to.
function focus() {
  editor.value?.commands.focus("end");
}
defineExpose({ focus, acceptFiles });

// Leaving the view entirely (navigating away, closing the tab) is the other
// half of the same promise as switching rooms.
onBeforeUnmount(() => {
  flushDraft(draftKey.value);
  editor.value?.destroy();
});
</script>

<style scoped>
.chat-input :deep(.ProseMirror) {
  /* One line to start — the row's own padding gives it its height. It was
     2.5rem, which held a two-line box open under a single line of text. */
  min-height: 1.5rem;
  max-height: 8rem;
  overflow-y: auto;
  outline: none;
  color: #e8e4d8;
  font-size: 0.875rem;
  line-height: 1.5;
}
.chat-input :deep(.ProseMirror p.is-editor-empty:first-child::before) {
  content: attr(data-placeholder);
  color: #9c9a92;
  float: left;
  height: 0;
  pointer-events: none;
}
.chat-input :deep(.mention) {
  color: #4a5d7e;
}
/* The composer's role chip is deliberately NOT the role's colour: the editor
   holds a document, and the colour is the server's to apply from the stored
   role when it renders. Painting it here from document attrs would show a
   colour the reader may never see. Shape, not hue, is what says "this is a
   chip". */
.chat-input :deep(.mention--role) {
  background: rgb(var(--fs-slate));
  border-radius: 4px;
  padding: 0 3px;
  font-weight: 600;
}
</style>
