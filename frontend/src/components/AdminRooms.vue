<template>
  <section class="space-y-4">
    <!-- Said once, above the list, because it is the thing an admin is most
         likely to get wrong about this control: they are not sorting their own
         console view. Being surprised by something everybody can see is the
         wrong kind of surprise. -->
    <p class="text-ash text-xs">
      This is the order every member sees in their rail, under whatever they've pinned
      themselves.
    </p>

    <!-- ──────────────────────────── Create ──────────────────────────── -->
    <form class="space-y-3 bg-iron border border-pewter rounded-md p-3" @submit.prevent="create">
      <div class="flex gap-2">
        <BaseInput
          v-model="draftName"
          placeholder="New standing room name…"
          aria-label="New room name"
          class="flex-1"
        />
        <BaseButton type="submit" :disabled="!draftName.trim() || creating">Create</BaseButton>
      </div>
      <!-- The audience is settled here, not afterwards. Create-then-restrict
           leaves a window where a room meant for a few people sits in
           everyone's rail — and may already have interrupted them on the way
           in and again on the way out. -->
      <AudiencePicker
        :auto-join="draftAutoJoin"
        :role-ids="draftRoleIds"
        :roles="rolesStore.roles"
        @change="onDraftAudience"
      />
    </form>

    <p v-if="shownError" class="text-error text-sm" role="alert">{{ shownError }}</p>

    <!-- ───────────────────────────── List ───────────────────────────── -->
    <p v-if="loading && rooms.length === 0" class="text-ash text-sm">Loading rooms…</p>
    <p v-else-if="!loading && rooms.length === 0" class="text-ash text-sm">
      No standing rooms yet. The one you create above will be the first thing every member sees.
    </p>

    <ul v-else class="space-y-1">
      <li
        v-for="(r, index) in ordered"
        :key="r.id"
        class="rounded-md border border-pewter bg-iron"
        :class="[
          dragging === r.id ? 'opacity-40' : '',
          over === r.id ? 'ring-1 ring-accent' : '',
        ]"
        :draggable="canReorder && armed === r.id"
        @dragstart="onDragStart(r.id, $event)"
        @dragend="disarm"
        @dragover="onDragOver(r.id, $event)"
        @drop="onDrop(r.id, $event)"
      >
        <!-- The compact row. The details — the membership editor most of all —
             wait behind the disclosure, because most rooms have derived
             membership and no member list to edit at all. -->
        <div class="flex items-center gap-1.5 px-2 py-1.5">
          <ReorderHandle
            v-if="canReorder"
            :name="roomName(r)"
            :index="index"
            :count="ordered.length"
            :touch="touch"
            @move="move(r.id, $event)"
            @arm="armed = r.id"
            @disarm="armed = null"
            @keydown="onHandleKeydown(r.id, $event)"
          />

          <!-- The name reads as text until somebody means to change it. As a
               permanently live input stretched across the row, every room
               looked unsaved. -->
          <form v-if="renaming === r.id" class="flex items-center gap-2 flex-1 min-w-0" @submit.prevent="submitRename(r)">
            <input
              ref="renameInput"
              v-model="renameDraft"
              class="flex-1 min-w-0 bg-obsidian border border-pewter rounded px-2 py-1 text-sm text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              :aria-label="`Rename ${roomName(r)}`"
              @keydown.esc.prevent="renaming = null"
            />
            <BaseButton type="submit" :disabled="!renameDraft.trim()">Save</BaseButton>
            <BaseButton type="button" variant="ghost" @click="renaming = null">Cancel</BaseButton>
          </form>

          <template v-else>
            <button
              type="button"
              class="flex items-center gap-1.5 min-w-0 flex-1 text-left px-1 py-0.5 rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              :aria-expanded="expanded === r.id"
              @click="toggleExpanded(r.id)"
            >
              <ChevronRight
                :size="14"
                class="shrink-0 text-ash transition-transform"
                :class="expanded === r.id ? 'rotate-90' : ''"
              />
              <Hash :size="14" class="shrink-0 text-ash" />
              <span class="truncate text-sm text-parchment">{{ r.name }}</span>
            </button>

            <!-- The audience, as one word, on the collapsed row, so which kind
                 of room this is reads without opening it. -->
            <span
              class="shrink-0 hidden sm:inline text-[11px] rounded-full px-2 py-0.5 border"
              :class="chipClass(r)"
            >
              {{ audienceLabel(r.auto_join, r.auto_role_ids, rolesStore.roles) }}
            </span>
            <span class="shrink-0 text-ash text-[11px] tabular-nums w-16 text-right">
              {{ r.member_count }} {{ r.member_count === 1 ? "member" : "members" }}
            </span>

            <button
              type="button"
              class="shrink-0 text-xs text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1"
              @click="startRename(r)"
            >
              Rename
            </button>
            <button
              type="button"
              class="shrink-0 text-xs text-error/80 hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1"
              @click="pendingDelete = r"
            >
              Delete
            </button>
          </template>
        </div>

        <!-- ───────────────────────── Expanded ───────────────────────── -->
        <div v-if="expanded === r.id" class="border-t border-pewter px-3 py-3 space-y-3">
          <AudiencePicker
            :auto-join="r.auto_join"
            :role-ids="r.auto_role_ids"
            :roles="rolesStore.roles"
            @change="setAudience(r, $event)"
          />

          <!-- A derived room has no member list to edit: its members ARE the
               audience, recomputed. The chips and the picker are hidden rather
               than shown and refused — the server answers 409, and a control
               whose only outcome is an error is worse than none. -->
          <template v-if="!r.auto_join">
            <PeopleChips
              :people="r.members"
              :candidates="nonMembers(r)"
              empty-text="Nobody yet. Add someone below — until then this room is empty."
              remove-verb="Remove"
              add-label="Add member"
              @add="addMember(r, $event)"
              @remove="removeMember(r, $event)"
            />
          </template>

          <p v-if="rowError[r.id]" class="text-error text-xs" role="alert">{{ rowError[r.id] }}</p>
        </div>
      </li>
    </ul>

    <p class="sr-only" role="status" aria-live="polite">{{ announcement }}</p>

    <ConfirmDialog
      v-if="pendingDelete"
      label="Delete room"
      :title="deleteTitle"
      confirm-label="Delete room"
      destructive
      :busy="deleting"
      @cancel="pendingDelete = null"
      @confirm="confirmDelete"
    >
      <p class="text-vellum text-sm">Every message in it goes too, for everyone. There is no undo.</p>
    </ConfirmDialog>
  </section>
</template>

<script setup lang="ts">
/**
 * The community's own standing rooms — the main space, and only the main space.
 *
 * Lifted out of AdminView, which had grown past 2600 lines, at the point this
 * tab stopped being a list of forms and became a list. The old shape rendered
 * every room's full membership editor permanently expanded, which is what made
 * four rooms fill a screen; after 2923 most rooms have derived membership and
 * nothing there to edit at all.
 *
 * A space's channels are NOT here (2924) — they are managed from the space, by
 * its owner, in GroupChannels.vue.
 */
import { computed, nextTick, reactive, ref, onMounted } from "vue";
import { ChevronRight, Hash } from "lucide-vue-next";
import { adminApi, type AdminRoom } from "../api/admin";
import { apiMessage } from "../api/client";
import type { Author } from "../api/posts";
import { useRolesStore } from "../stores/roles";
import { audienceKind, audienceLabel } from "../utils/audience";
import { useMediaQuery } from "../composables/useMediaQuery";
import { useReorder } from "../composables/useReorder";
import AudiencePicker from "./AudiencePicker.vue";
import BaseButton from "./BaseButton.vue";
import BaseInput from "./BaseInput.vue";
import ConfirmDialog from "./ConfirmDialog.vue";
import ReorderHandle from "./ReorderHandle.vue";
import PeopleChips from "./PeopleChips.vue";

const props = defineProps<{
  /** The public member directory, already loaded by the console. */
  directory: Author[];
}>();

const rolesStore = useRolesStore();

const rooms = ref<AdminRoom[]>([]);
const loading = ref(false);
const error = ref("");
// Errors that belong to ONE room stay on that room, where the thing that failed
// is. A single banner at the top of a long list points at nothing.
const rowError = reactive<Record<string, string>>({});

const expanded = ref<string | null>(null);
const renaming = ref<string | null>(null);
const renameDraft = ref("");
const renameInput = ref<HTMLInputElement[] | HTMLInputElement | null>(null);

const pendingDelete = ref<AdminRoom | null>(null);
const deleting = ref(false);

const draftName = ref("");
const draftAutoJoin = ref(true);
const draftRoleIds = ref<string[]>([]);
const creating = ref(false);

const roomName = (r: AdminRoom) => `#${r.name ?? "room"}`;
const deleteTitle = computed(() =>
  pendingDelete.value ? `Delete ${roomName(pendingDelete.value)}?` : "",
);

const canReorder = computed(() => rooms.value.length > 1);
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
  ids: () => rooms.value.map((r) => r.id),
  labelOf: (id) => {
    const r = rooms.value.find((x) => x.id === id);
    return r ? roomName(r) : "Room";
  },
  commit: async (ids) => {
    const res = await adminApi.reorderRooms(ids);
    rooms.value = res.data.items;
  },
});

// A failed reorder is about the list, not about one row, so it shares the
// section-level banner rather than landing on whichever room was dragged.
const shownError = computed(() => error.value || orderError.value);

const armed = ref<string | null>(null);
function disarm() {
  armed.value = null;
  onDragEnd();
}

const ordered = computed(() => {
  const byId = new Map(rooms.value.map((r) => [r.id, r]));
  const listed = order.value.map((id) => byId.get(id)).filter((r): r is AdminRoom => !!r);
  const seen = new Set(listed.map((r) => r.id));
  return [...listed, ...rooms.value.filter((r) => !seen.has(r.id))];
});

// The chip carries the distinction in colour as well as in words, so the shape
// of the list is readable before any of it is read.
function chipClass(r: AdminRoom): string {
  const kind = audienceKind(r.auto_join, r.auto_role_ids);
  if (kind === "chosen") return "border-pewter text-ash";
  if (kind === "roles") return "border-accent/40 text-accent";
  return "border-pewter text-vellum";
}

function nonMembers(r: AdminRoom): Author[] {
  const ids = new Set(r.members.map((m) => m.id));
  return props.directory.filter((u) => !ids.has(u.id));
}

function replaceRoom(updated: AdminRoom) {
  const i = rooms.value.findIndex((x) => x.id === updated.id);
  if (i !== -1) rooms.value[i] = updated;
  delete rowError[updated.id];
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    rooms.value = (await adminApi.rooms()).data.items;
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    loading.value = false;
  }
}

function toggleExpanded(id: string) {
  expanded.value = expanded.value === id ? null : id;
}

function onDraftAudience(next: { autoJoin: boolean; roleIds: string[] }) {
  draftAutoJoin.value = next.autoJoin;
  draftRoleIds.value = next.roleIds;
}

async function create() {
  const name = draftName.value.trim();
  if (!name || creating.value) return;
  creating.value = true;
  error.value = "";
  try {
    const res = await adminApi.createRoom(name, [], draftAutoJoin.value, draftRoleIds.value);
    // Appended, not unshifted: the list is in sidebar order, and a new room
    // takes the end of it — the same place the server just put it.
    rooms.value.push(res.data);
    draftName.value = "";
    // Back to the default rather than to what was just used. A restricted room
    // is the exception, and carrying the last one's roles forward is how the
    // NEXT room quietly gets an audience nobody chose.
    draftAutoJoin.value = true;
    draftRoleIds.value = [];
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    creating.value = false;
  }
}

// Both halves of the audience travel together — the server refuses roles on a
// hand-managed room, and it should never have to say so.
async function setAudience(r: AdminRoom, next: { autoJoin: boolean; roleIds: string[] }) {
  try {
    replaceRoom((await adminApi.setRoomAudience(r.id, next.autoJoin, next.roleIds)).data);
  } catch (e) {
    rowError[r.id] = apiMessage(e);
  }
}

async function startRename(r: AdminRoom) {
  renaming.value = r.id;
  renameDraft.value = r.name ?? "";
  await nextTick();
  const input = Array.isArray(renameInput.value) ? renameInput.value[0] : renameInput.value;
  input?.focus();
  input?.select();
}

async function submitRename(r: AdminRoom) {
  const name = renameDraft.value.trim();
  if (!name) return;
  if (name === r.name) {
    renaming.value = null;
    return;
  }
  try {
    replaceRoom((await adminApi.renameRoom(r.id, name)).data);
    renaming.value = null;
  } catch (e) {
    rowError[r.id] = apiMessage(e);
  }
}

async function confirmDelete() {
  const r = pendingDelete.value;
  if (!r || deleting.value) return;
  deleting.value = true;
  try {
    await adminApi.deleteRoom(r.id);
    rooms.value = rooms.value.filter((x) => x.id !== r.id);
    if (expanded.value === r.id) expanded.value = null;
    pendingDelete.value = null;
  } catch (e) {
    error.value = apiMessage(e);
    pendingDelete.value = null;
  } finally {
    deleting.value = false;
  }
}

async function addMember(r: AdminRoom, userId: string) {
  try {
    replaceRoom((await adminApi.addMember(r.id, userId)).data);
  } catch (e) {
    rowError[r.id] = apiMessage(e);
  }
}

async function removeMember(r: AdminRoom, userId: string) {
  try {
    replaceRoom((await adminApi.removeMember(r.id, userId)).data);
  } catch (e) {
    rowError[r.id] = apiMessage(e);
  }
}

onMounted(load);
</script>
