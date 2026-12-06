<template>
  <div class="bg-iron border border-pewter rounded-lg p-4">
    <div class="flex items-center justify-between gap-2 mb-2">
      <p class="text-vellum text-[11px] font-medium uppercase tracking-wide">Channels</p>
      <button
        v-if="canManage && !adding"
        type="button"
        class="text-accent text-xs hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        @click="adding = true"
      >
        Add channel
      </button>
    </div>

    <ul class="space-y-0.5">
      <!-- The ROW is the drag source, armed only while the pointer is down on
           the handle. `draggable` on the button itself is the obvious spelling
           and does not start a drag in Firefox; arming the row is the shape
           that works everywhere and still keeps the rest of the row clickable. -->
      <li
        v-for="(c, index) in ordered"
        :key="c.id"
        class="flex items-center gap-1.5 rounded"
        :class="[
          dragging === c.id ? 'opacity-40' : '',
          over === c.id ? 'ring-1 ring-accent' : '',
        ]"
        :draggable="canReorder && armed === c.id"
        @dragstart="onDragStart(c.id, $event)"
        @dragend="disarm"
        @dragover="onDragOver(c.id, $event)"
        @drop="onDrop(c.id, $event)"
      >
        <ReorderHandle
          v-if="canReorder"
          :name="label(c)"
          :index="index"
          :count="ordered.length"
          :touch="touch"
          @move="move(c.id, $event)"
          @arm="armed = c.id"
          @disarm="armed = null"
          @keydown="onHandleKeydown(c.id, $event)"
        />

        <form v-if="renaming === c.id" class="flex items-center gap-2 flex-1" @submit.prevent="submitRename(c)">
          <input
            ref="renameInput"
            v-model="renameDraft"
            type="text"
            maxlength="60"
            :aria-label="`Rename ${label(c)}`"
            class="flex-1 min-w-0 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-xs placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            @keydown.esc.prevent="renaming = null"
          />
          <BaseButton type="submit" :disabled="busy || !renameDraft.trim()">Save</BaseButton>
          <BaseButton type="button" variant="ghost" @click="renaming = null">Cancel</BaseButton>
        </form>

        <template v-else>
          <router-link
            :to="`/rooms/${c.id}`"
            draggable="false"
            class="flex items-center gap-1.5 min-w-0 flex-1 px-2 py-1 rounded text-parchment text-sm hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <Hash :size="14" class="shrink-0 text-ash" />
            <span class="truncate">{{ c.name }}</span>
          </router-link>
          <template v-if="canManage">
            <button
              type="button"
              class="shrink-0 text-ash text-xs hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1"
              @click="startRename(c)"
            >
              Rename
            </button>
            <!-- A space must keep one channel, so the last one has no Delete at
                 all rather than one that answers 409 when pressed. -->
            <button
              v-if="channels.length > 1"
              type="button"
              class="shrink-0 text-ash text-xs hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1"
              @click="pendingDelete = c"
            >
              Delete
            </button>
          </template>
        </template>
      </li>
    </ul>

    <!-- The one-channel state. Not empty — a space always has a channel — but
         it is the state where the list explains nothing on its own. -->
    <p v-if="canManage && channels.length === 1 && !adding" class="text-ash text-xs mt-2">
      One channel. Add another and this space gets somewhere else to talk; members are
      let into it automatically.
    </p>

    <form v-if="adding" class="mt-2 flex gap-2" @submit.prevent="submitAdd">
      <input
        ref="addInput"
        v-model="newChannel"
        type="text"
        maxlength="60"
        placeholder="channel name"
        aria-label="New channel name"
        class="flex-1 min-w-0 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-xs placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        @keydown.esc.prevent="adding = false"
      />
      <BaseButton type="submit" :disabled="busy || !newChannel.trim()">Add</BaseButton>
      <BaseButton type="button" variant="ghost" @click="adding = false">Cancel</BaseButton>
    </form>

    <p v-if="shownError" class="text-error text-xs mt-1" role="alert">{{ shownError }}</p>
    <p class="sr-only" role="status" aria-live="polite">{{ announcement }}</p>

    <ConfirmDialog
      v-if="pendingDelete"
      label="Delete channel"
      :title="deleteTitle"
      confirm-label="Delete channel"
      destructive
      :busy="busy"
      @cancel="pendingDelete = null"
      @confirm="confirmDelete"
    >
      <p class="text-vellum text-sm">Every message in it goes too, for everyone. There is no undo.</p>
    </ConfirmDialog>
  </div>
</template>

<script setup lang="ts">
/**
 * A space's channels, as the space itself manages them.
 *
 * This is where channel administration LIVES now: the admin Rooms tab stops at
 * the main space (2924), so a private space's `#general` is reached through the
 * space or not at all. That is the point — in a flat list it was indistinct
 * from the community's own rooms, and the two are not the same kind of thing.
 *
 * Owner-only, like every other space mutation. An instance admin has no way in
 * here for the same reason they cannot rename the space or delete it; whether
 * that should change is the open half of 2920.
 */
import { computed, nextTick, ref, watch } from "vue";
import { Hash } from "lucide-vue-next";
import { groupsApi, type GroupChannel } from "../api/groups";
import { ApiError } from "../api/client";
import { useMediaQuery } from "../composables/useMediaQuery";
import { useReorder } from "../composables/useReorder";
import BaseButton from "./BaseButton.vue";
import ConfirmDialog from "./ConfirmDialog.vue";
import ReorderHandle from "./ReorderHandle.vue";

const props = defineProps<{
  groupId: string;
  channels: GroupChannel[];
  /** The owner. Everyone else reads the list and follows the links. */
  canManage: boolean;
}>();

const emit = defineEmits<{ changed: [] }>();

const busy = ref(false);
const error = ref("");

const adding = ref(false);
const newChannel = ref("");
const addInput = ref<HTMLInputElement | null>(null);

const renaming = ref<string | null>(null);
const renameDraft = ref("");
const renameInput = ref<HTMLInputElement[] | HTMLInputElement | null>(null);

const pendingDelete = ref<GroupChannel | null>(null);

const label = (c: GroupChannel) => `#${c.name ?? "channel"}`;
const deleteTitle = computed(() =>
  pendingDelete.value ? `Delete ${label(pendingDelete.value)}?` : "",
);

// One channel cannot be out of order, so the handles would be decoration.
const canReorder = computed(() => props.canManage && props.channels.length > 1);

// Asks about the POINTER, not the screen width: a small window on a laptop
// still drags, and a large tablet still does not.
const touch = useMediaQuery("(pointer: coarse)");

const {
  order,
  dragging,
  over,
  error: orderError,
  announcement,
  onDragStart,
  onDragOver,
  onDrop,
  onDragEnd,
  onHandleKeydown,
  move,
} = useReorder({
  ids: () => props.channels.map((c) => c.id),
  labelOf: (id) => {
    const c = props.channels.find((x) => x.id === id);
    return c ? label(c) : "Channel";
  },
  commit: async (ids) => {
    await groupsApi.reorderChannels(props.groupId, ids);
    emit("changed");
  },
});

// Which row's handle the pointer is currently holding. See the template for
// why the row rather than the button carries `draggable`.
const armed = ref<string | null>(null);
function disarm() {
  armed.value = null;
  onDragEnd();
}

// Drawn from the reorder draft, so a dragged row stays where it was dropped
// while the write is in flight instead of springing back and then moving again.
const ordered = computed(() => {
  const byId = new Map(props.channels.map((c) => [c.id, c]));
  const listed = order.value.map((id) => byId.get(id)).filter((c): c is GroupChannel => !!c);
  // A channel somebody else added while this drag was in flight still has to be
  // drawn — the same rule the server applies to ids left out of the write.
  const seen = new Set(listed.map((c) => c.id));
  return [...listed, ...props.channels.filter((c) => !seen.has(c.id))];
});

const shownError = computed(() => error.value || orderError.value);

watch(adding, async (open) => {
  // Opening the form and then having to click into it is one step too many for
  // something this small.
  if (!open) return;
  await nextTick();
  addInput.value?.focus();
});

async function submitAdd() {
  const name = newChannel.value.trim();
  if (!name || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await groupsApi.createChannel(props.groupId, name);
    newChannel.value = "";
    adding.value = false;
    emit("changed");
  } catch (e) {
    const code = e instanceof ApiError ? (e.body as { error?: string } | null)?.error : undefined;
    error.value =
      code === "channel_limit_reached"
        ? "This space is at its channel limit."
        : "Couldn’t add that channel.";
  } finally {
    busy.value = false;
  }
}

async function startRename(c: GroupChannel) {
  renaming.value = c.id;
  renameDraft.value = c.name ?? "";
  error.value = "";
  await nextTick();
  const input = Array.isArray(renameInput.value) ? renameInput.value[0] : renameInput.value;
  input?.focus();
  input?.select();
}

async function submitRename(c: GroupChannel) {
  const name = renameDraft.value.trim();
  if (!name || busy.value) return;
  if (name === c.name) {
    renaming.value = null;
    return;
  }
  busy.value = true;
  error.value = "";
  try {
    await groupsApi.renameChannel(c.id, name);
    renaming.value = null;
    emit("changed");
  } catch {
    error.value = "Couldn’t rename that channel.";
  } finally {
    busy.value = false;
  }
}

async function confirmDelete() {
  const c = pendingDelete.value;
  if (!c || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await groupsApi.deleteChannel(c.id);
    pendingDelete.value = null;
    emit("changed");
  } catch (e) {
    const code = e instanceof ApiError ? (e.body as { error?: string } | null)?.error : undefined;
    pendingDelete.value = null;
    error.value =
      code === "last_channel"
        ? "A space keeps at least one channel."
        : "Couldn’t delete that channel.";
  } finally {
    busy.value = false;
  }
}
</script>
