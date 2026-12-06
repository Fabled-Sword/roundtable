<template>
  <!-- Choosing messages of a channel and naming them, so they get a durable
       home in the stream. The conversation around the message clicked comes
       pre-ticked; the promoter adds or drops any line shown, and titles it. -->
  <BaseModal label="Promote this conversation" size="lg" @close="close">
    <template #header>
      <h2 class="font-display text-lg text-parchment">Promote this conversation</h2>
    </template>

    <div class="flex-1 overflow-y-auto px-4 py-3 space-y-3">
      <p v-if="loading" class="text-ash text-sm">Finding the conversation…</p>
      <p v-else-if="error" class="text-error text-sm" role="alert">
        Couldn’t find the conversation around this message. Try another one.
      </p>

      <template v-else-if="suggestion">
        <!-- What's actually being promoted, so it isn't a leap of faith. -->
        <div class="flex items-center gap-2 text-xs">
          <span class="text-vellum">
            {{ chosenCount }} {{ chosenCount === 1 ? "message" : "messages" }}
          </span>
          <span class="text-ash">·</span>
          <span class="text-vellum">
            {{ participants }} {{ participants === 1 ? "person" : "people" }}
          </span>
        </div>

        <!-- The channel around the conversation, in order. Ticked lines are the
             post; what is said in the channel later never joins it. -->
        <fieldset>
          <legend class="sr-only">Messages to promote</legend>
          <div ref="pickList" class="max-h-72 overflow-y-auto bg-obsidian border-hairline rounded-lg py-1">
            <label
              v-for="m in suggestion.messages"
              :key="m.id"
              :data-chosen="chosen.has(m.id) || undefined"
              class="flex items-start gap-2 px-3 py-1.5 cursor-pointer text-sm"
              :class="chosen.has(m.id) ? 'bg-slate/60' : 'opacity-60 hover:opacity-90'"
            >
              <input
                type="checkbox"
                class="accent-accent mt-1 shrink-0"
                :checked="chosen.has(m.id)"
                @change="toggle(m.id)"
              />
              <span class="min-w-0">
                <span class="text-parchment font-medium">{{ m.author?.display_name ?? "unknown" }}</span>
                <span class="text-ash text-xs ml-1.5">{{ relativeTime(m.created_at) }}</span>
                <span class="block text-vellum break-words">{{ stripHtml(m.body_html ?? "") }}</span>
              </span>
            </label>
          </div>
          <p v-if="!chosenCount" class="text-ash text-[11px] mt-1">Tick at least one message.</p>
        </fieldset>

        <div v-if="suggestion.anchor && chosen.has(suggestion.anchor.id)" class="bg-obsidian border-hairline rounded-lg p-3">
          <p class="text-vellum text-[11px] font-medium uppercase tracking-wide mb-1">Most talked about</p>
          <p class="text-vellum text-xs">
            <span class="text-accent">{{ suggestion.anchor.author?.display_name ?? "unknown" }}:</span>
            {{ stripHtml(suggestion.anchor.body_html) }}
          </p>
        </div>

        <div>
          <label for="promote-title" class="block text-vellum text-xs uppercase tracking-wide mb-1">
            Title
          </label>
          <input
            id="promote-title"
            ref="titleInput"
            v-model="title"
            type="text"
            :maxlength="TITLE_MAX"
            placeholder="What was this about?"
            class="w-full px-3 py-2 rounded-md bg-obsidian border-hairline text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            @keydown.enter.prevent="submit"
          />
          <p class="text-ash text-[11px] mt-1">
            People skim titles in the stream — say what happened, not “chat”.
          </p>
        </div>

        <div>
          <label for="promote-tags" class="block text-vellum text-xs uppercase tracking-wide mb-1">
            Labels <span class="text-ash normal-case">(optional, comma separated)</span>
          </label>
          <input
            id="promote-tags"
            v-model="tagsRaw"
            type="text"
            placeholder="music, plans"
            autocomplete="off"
            class="w-full px-3 py-2 rounded-md bg-obsidian border-hairline text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            @input="onTagInput"
          />
          <!-- Suggestions from labels already in use, so purpose labels
               converge on a shared vocabulary instead of fragmenting into
               near-duplicates. -->
          <p v-if="tagSuggestions.length" class="flex flex-wrap gap-1.5 mt-1.5">
            <button
              v-for="s in tagSuggestions"
              :key="s.label"
              type="button"
              class="text-secondary text-xs bg-slate rounded-full px-2 py-0.5 hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              @click="applySuggestion(s.label)"
            >
              #{{ s.label }} <span class="text-ash">{{ s.count }}</span>
            </button>
          </p>
        </div>

        <!-- The one post that reaches the whole community past membership AND
             mute, so it's offered only where the server would accept it:
             a group-owned channel, to someone holding moderate_content. -->
        <label v-if="canAnnounce" class="flex items-start gap-2 text-vellum text-sm">
          <input v-model="isAnnouncement" type="checkbox" class="accent-accent mt-0.5" />
          <span>
            Announce to everyone
            <span class="block text-ash text-xs">
              Reaches the whole community, past membership and mute.
            </span>
          </span>
        </label>

        <p v-if="submitError" class="text-error text-sm" role="alert">{{ submitError }}</p>
      </template>
    </div>

    <div class="px-4 py-3 border-t-hairline flex justify-end gap-2">
      <BaseButton variant="ghost" type="button" @click="close">Cancel</BaseButton>
      <BaseButton type="button" :disabled="!canSubmit" @click="submit">
        {{ submitting ? "Promoting…" : "Promote" }}
      </BaseButton>
    </div>
  </BaseModal>
</template>

<script setup lang="ts">
import { computed, inject, nextTick, onMounted, ref } from "vue";
import { promotionsApi, type PromotionSuggestion } from "../api/promotions";
import type { ChatMessage } from "../api/chat";
import type { Post } from "../api/posts";
import { CHAT_KEY } from "../composables/useChat";
import { useSessionStore } from "../stores/session";
import { tagsApi, type TagSuggestion } from "../api/tags";
import BaseButton from "./BaseButton.vue";
import { stripHtml } from "../utils/html";
import { relativeTime } from "../utils/time";
import BaseModal from "./BaseModal.vue";

const TITLE_MAX = 140;

const props = defineProps<{ roomId: string; message: ChatMessage }>();
const emit = defineEmits<{ close: []; promoted: [post: Post] }>();

const suggestion = ref<PromotionSuggestion | null>(null);
const loading = ref(true);
const error = ref(false);
const title = ref("");
const tagsRaw = ref("");
const isAnnouncement = ref(false);

// Mirror both of the server's conditions (promotions/routes.py::create_promotion)
// rather than offering a control that 403s. Reaching the whole community is
// INSTANCE-level authority, not ownership of the group or channel.
//
// A room the viewer can read but hasn't joined isn't in their room list, so this
// resolves false and the toggle hides. Conservative in the right direction: the
// server would only accept it for a group-owned room anyway.
const session = useSessionStore();
const chat = inject(CHAT_KEY);
const canAnnounce = computed(
  () => !!chat?.roomById(props.roomId)?.group_id && session.can("moderate_content"),
);
const submitting = ref(false);
const submitError = ref("");
const titleInput = ref<HTMLInputElement | null>(null);
const tagSuggestions = ref<TagSuggestion[]>([]);

// Split on commas, keeping the trailing fragment the user is mid-typing —
// that fragment is what we autocomplete against.
function tagParts(): string[] {
  return tagsRaw.value.split(",");
}

let tagTimer: ReturnType<typeof setTimeout> | undefined;
function onTagInput() {
  if (tagTimer) clearTimeout(tagTimer);
  const typing = (tagParts().pop() ?? "").trim();
  if (!typing) {
    tagSuggestions.value = [];
    return;
  }
  tagTimer = setTimeout(async () => {
    try {
      const res = await tagsApi.autocomplete(typing);
      const chosen = new Set(
        tagParts()
          .slice(0, -1)
          .map((t) => t.trim().toLowerCase()),
      );
      tagSuggestions.value = res.data.items.filter((s) => !chosen.has(s.label));
    } catch {
      tagSuggestions.value = [];
    }
  }, 200);
}

function applySuggestion(label: string) {
  const parts = tagParts();
  parts[parts.length - 1] = ` ${label}`;
  tagsRaw.value = `${parts.join(",").replace(/^\s+/, "")}, `;
  tagSuggestions.value = [];
}

// The messages that will be the post, starting as the suggestion.
const chosen = ref(new Set<string>());
const pickList = ref<HTMLElement | null>(null);
const chosenCount = computed(() => chosen.value.size);
const participants = computed(
  () =>
    new Set(
      (suggestion.value?.messages ?? [])
        .filter((m) => chosen.value.has(m.id))
        .map((m) => m.author?.id ?? "unknown"),
    ).size,
);

function toggle(id: string) {
  const next = new Set(chosen.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  chosen.value = next;
}

const canSubmit = computed(
  () =>
    !!suggestion.value &&
    chosenCount.value > 0 &&
    title.value.trim().length > 0 &&
    !submitting.value,
);

function close() {
  emit("close");
}

onMounted(async () => {
  try {
    const res = await promotionsApi.suggest(props.roomId, props.message.id);
    suggestion.value = res.data;
    chosen.value = new Set(res.data.message_ids);
    // Seed the title from the most-talked-about line — usually the closest
    // thing to a headline the conversation produced on its own.
    const seed = res.data.anchor ? stripHtml(res.data.anchor.body_html) : "";
    title.value = seed.length > 60 ? `${seed.slice(0, 60).trimEnd()}…` : seed;
    await nextTick();
    // Open the list on the conversation, not on the lines before it.
    pickList.value?.querySelector("[data-chosen]")?.scrollIntoView({ block: "nearest" });
    titleInput.value?.focus();
    titleInput.value?.select();
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
});

async function submit() {
  if (!canSubmit.value || !suggestion.value) return;
  submitting.value = true;
  submitError.value = "";
  try {
    const res = await promotionsApi.create({
      room_id: props.roomId,
      // In the order they were said.
      message_ids: suggestion.value.messages.filter((m) => chosen.value.has(m.id)).map((m) => m.id),
      title: title.value.trim(),
      tags: tagsRaw.value
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean),
      is_announcement: isAnnouncement.value,
    });
    emit("promoted", res.data);
    emit("close");
  } catch {
    submitError.value = "Couldn’t promote that. Try again.";
  } finally {
    submitting.value = false;
  }
}
</script>
