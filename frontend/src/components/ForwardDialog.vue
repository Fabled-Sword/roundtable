<template>
  <BaseModal label="Forward this message" title="Forward to…" align="top" size="sm" @close="emit('close')">
    <div class="px-4 pt-3 shrink-0">
      <!-- What is being forwarded, shown while choosing. Picking a destination
           for a quotation you can no longer see is guesswork, and the excerpt is
           the whole reason one room is right and another is wrong. -->
      <p class="mb-3 px-3 py-2 rounded-md bg-slate text-vellum text-xs leading-snug line-clamp-3">
        {{ excerpt }}
      </p>
      <!-- No autofocus attribute: BaseInput's fallthrough lands on its wrapping
           div, not the field, so it would be a no-op that reads as intent. -->
      <BaseInput v-model="filter" label="Find a conversation" placeholder="Filter by name" />
    </div>

    <ul class="flex-1 overflow-y-auto px-2 pb-2 mt-2 space-y-0.5">
      <li v-for="room in matches" :key="room.id">
        <button
          type="button"
          class="w-full flex items-center gap-2 px-2 py-1.5 rounded-md text-left text-sm text-vellum hover:bg-slate hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
          :disabled="sending"
          @click="send(room)"
        >
          <UserAvatar
            v-if="room.kind === 'dm'"
            :name="roomTitle(room)"
            :avatar-path="faceOf(room)"
            box="w-5 h-5"
            text="text-[10px]"
          />
          <Hash v-else :size="16" class="shrink-0 text-ash" />
          <span class="truncate">{{ roomTitle(room) }}</span>
        </button>
      </li>
      <li v-if="!matches.length" class="px-3 py-2 text-ash text-xs">
        No conversation by that name.
      </li>
    </ul>

    <p v-if="error" class="px-4 pb-3 text-error text-xs" role="alert">{{ error }}</p>
  </BaseModal>
</template>

<script setup lang="ts">
/**
 * Choose where a message goes.
 *
 * The dialog sends only the message's ID. Everything a reader will see — who
 * said it, where, when, and the words — is filled in by the server from the row
 * (chat/forwards.py), because a quotation a client could compose would be a
 * quotation anyone could forge.
 *
 * Forwarding is the authorisation: the destination's
 * members read it whether or not they can see the room it came from, which is
 * the same bargain as forwarding an email. So the only thing this dialog can
 * offer is rooms the VIEWER is in — and that is exactly the list it shows.
 */
import { computed, inject, ref } from "vue";
import { Hash } from "lucide-vue-next";
import { chatApi, type ChatMessage, type ChatRoom } from "../api/chat";
import { CHAT_KEY, type ChatApi } from "../composables/useChat";
import { stripHtml } from "../utils/html";
import BaseInput from "./BaseInput.vue";
import BaseModal from "./BaseModal.vue";
import UserAvatar from "./UserAvatar.vue";

const props = defineProps<{ message: ChatMessage }>();
const emit = defineEmits<{ close: []; sent: [room: ChatRoom] }>();

const chat = inject(CHAT_KEY) as ChatApi;
const { people, places, roomTitle, selfId } = chat;

const filter = ref("");
const sending = ref(false);
const error = ref("");

const excerpt = computed(() => stripHtml(props.message.body_html ?? "") || "(no text)");

// People first, then channels — the same order the rail uses, so the list you
// pick from is arranged the way the list you navigate is.
const matches = computed(() => {
  const q = filter.value.trim().toLowerCase();
  const all = [...people.value, ...places.value];
  if (!q) return all;
  return all.filter((r) => roomTitle(r).toLowerCase().includes(q));
});

function faceOf(room: ChatRoom): string | null {
  return room.members?.find((m) => m.id !== selfId.value)?.avatar_path ?? null;
}

async function send(room: ChatRoom) {
  if (sending.value) return;
  sending.value = true;
  error.value = "";
  try {
    await chatApi.send(room.id, {
      type: "doc",
      content: [{ type: "forwardedMessage", attrs: { messageId: props.message.id } }],
    });
    emit("sent", room);
    emit("close");
  } catch {
    error.value = "Couldn't forward that. Try again.";
    sending.value = false;
  }
}
</script>
