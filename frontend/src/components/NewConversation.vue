<template>
  <BaseModal label="Start a conversation" title="Start a conversation" @close="emit('close')">
    <div class="flex-1 min-h-0 p-4 space-y-3 overflow-y-auto">
    <!-- Which kind of conversation. Two words rather than a second + button:
         the choice is between two things, and a menu to reach a menu is worse
         than showing both. -->
    <div class="flex items-center gap-1" role="group" aria-label="Kind of conversation">
      <button
        v-for="m in MODES"
        :key="m.key"
        type="button"
        class="px-3 py-1 rounded-md text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :class="mode === m.key ? 'bg-slate text-parchment' : 'text-ash hover:text-vellum'"
        :aria-pressed="mode === m.key"
        @click="setMode(m.key)"
      >
        {{ m.label }}
      </button>
    </div>
    <p class="text-ash text-xs">
      {{ mode === "group" ? "A named conversation with several people." : "A direct message with one person." }}
    </p>

    <input
      v-if="mode === 'group'"
      ref="nameEl"
      v-model="name"
      type="text"
      maxlength="80"
      placeholder="Group name…"
      aria-label="Group name"
      class="w-full px-3 py-2 rounded-md bg-obsidian border-hairline text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    />

    <!-- Who's in it. Chips are removable, because picking the wrong person out
         of a list of similar names is the likeliest thing to go wrong here. -->
    <ul v-if="mode === 'group' && picked.length" class="flex flex-wrap gap-1">
      <li v-for="u in picked" :key="u.id">
        <button
          type="button"
          class="flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-slate text-parchment text-[11px] focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          :aria-label="`Remove ${u.display_name}`"
          @click="toggle(u)"
        >
          {{ u.display_name }}
          <X :size="10" class="text-ash" />
        </button>
      </li>
    </ul>

    <input
      ref="queryEl"
      v-model="userQuery"
      type="search"
      :placeholder="mode === 'group' ? 'Add people…' : 'Find someone…'"
      :aria-label="mode === 'group' ? 'Add people' : 'Find someone'"
      class="w-full px-3 py-2 rounded-md bg-obsidian border-hairline text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      @input="searchUsers"
    />

    <ul v-if="userResults.length" class="max-h-64 overflow-y-auto space-y-0.5">
      <li v-for="u in userResults" :key="u.id">
        <button
          type="button"
          class="w-full flex items-center gap-3 text-left px-2 py-1.5 rounded-md hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          @click="choose(u)"
        >
          <UserAvatar :name="u.display_name" :avatar-path="u.avatar_path" box="w-8 h-8" text="text-xs" />
          <span class="min-w-0 flex-1">
            <span class="block text-parchment text-sm truncate">{{ u.display_name }}</span>
            <span class="block text-ash text-xs truncate">
              @{{ u.handle }}<template v-if="u.bio"> · {{ u.bio }}</template>
            </span>
          </span>
          <Check v-if="isPicked(u)" :size="14" class="shrink-0 text-accent" />
        </button>
      </li>
    </ul>
    <p v-else-if="userQuery" class="px-1 text-ash text-sm">No one by that name.</p>

    <p v-if="error" class="text-error text-sm" role="alert">{{ error }}</p>
    </div>

    <div v-if="mode === 'group'" class="shrink-0 border-t border-pewter px-4 py-3 flex items-center gap-3">
      <span class="text-ash text-xs">
        {{ picked.length }} {{ picked.length === 1 ? "person" : "people" }} added
      </span>
      <span class="flex-1"></span>
      <BaseButton type="button" :disabled="!canCreate || busy" @click="create">
        {{ busy ? "Creating…" : "Create group" }}
      </BaseButton>
    </div>
  </BaseModal>
</template>

<script setup lang="ts">
// Starting a conversation: one person, or several with a name.
//
// A modal rather than a panel wedged into the rail. The
// rail is 280px of column that also has to hold the room list; picking people
// out of it meant a name and a handle on one line, with no room for the face
// that actually tells two Bens apart.
//
// The group half is new to the web client — the endpoint has accepted
// `kind: "standing"` with member_ids all along, and the app has had a "New
// group" button for as long, but the rail's + only ever opened a DM finder.
//
// What this makes is a standing ROOM in the main space, not a space with
// channels of its own. Those are created from Groups, and the two are easy to
// confuse from the outside: this is "a chat with these five people", that is "a
// place with its own channels and membership".
import { computed, inject, nextTick, ref } from "vue";
import { Check, X } from "lucide-vue-next";
import type { ChatRoom } from "../api/chat";
import type { Author } from "../api/posts";
import { CHAT_KEY, type ChatApi } from "../composables/useChat";
import BaseButton from "./BaseButton.vue";
import BaseModal from "./BaseModal.vue";
import UserAvatar from "./UserAvatar.vue";

const emit = defineEmits<{ created: [ChatRoom]; close: [] }>();

const MODES = [
  { key: "dm" as const, label: "Message" },
  { key: "group" as const, label: "Group" },
];
type Mode = (typeof MODES)[number]["key"];

const chat = inject(CHAT_KEY) as ChatApi;
const { userQuery, userResults, searchUsers, startDm, startGroup } = chat;

const mode = ref<Mode>("dm");
const name = ref("");
const picked = ref<Author[]>([]);
const busy = ref(false);
const error = ref("");
const nameEl = ref<HTMLInputElement | null>(null);
const queryEl = ref<HTMLInputElement | null>(null);

const canCreate = computed(() => name.value.trim().length > 0 && picked.value.length > 0);

function setMode(next: Mode) {
  mode.value = next;
  error.value = "";
  // Switching to Group puts the caret where the next thing to type goes; the
  // name is the field people forget, so it asks first.
  if (next === "group") nextTick(() => nameEl.value?.focus());
  else nextTick(() => queryEl.value?.focus());
}

function isPicked(u: Author) {
  return picked.value.some((p) => p.id === u.id);
}

function toggle(u: Author) {
  picked.value = isPicked(u) ? picked.value.filter((p) => p.id !== u.id) : [...picked.value, u];
}

async function choose(u: Author) {
  if (mode.value === "group") {
    toggle(u);
    return;
  }
  error.value = "";
  try {
    emit("created", await startDm(u.id));
  } catch {
    error.value = "Couldn’t start that conversation.";
  }
}

async function create() {
  if (!canCreate.value || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    const room = await startGroup(
      name.value.trim(),
      picked.value.map((u) => u.id),
    );
    name.value = "";
    picked.value = [];
    emit("created", room);
  } catch {
    error.value = "Couldn’t create that group.";
  } finally {
    busy.value = false;
  }
}
</script>
