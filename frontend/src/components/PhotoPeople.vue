<template>
  <!-- Who's in this photo. Deliberately never called a "tag": `tags` already
       means the purpose labels on threads, and this names a PERSON, not a
       subject. The row sits under the picture rather than over it — a claim
       about someone shouldn't be chrome floating on their face.

       Arrow keys are stopped here on purpose: the lightbox steps between photos
       on left/right, and typing in the search would otherwise walk the gallery
       out from under the picker. -->
  <section
    class="px-4 pb-3"
    aria-labelledby="photo-people-heading"
    @keydown.left="guardArrows"
    @keydown.right="guardArrows"
    @keydown.esc="escape"
  >
    <div class="flex flex-wrap items-center gap-2">
      <h3 id="photo-people-heading" class="text-ash text-xs uppercase tracking-wide">
        Who’s in this photo
      </h3>

      <p v-if="loading" class="text-ash text-xs">Loading…</p>
      <p v-else-if="people.length === 0 && !picking" class="text-ash text-xs">Nobody yet.</p>

      <ul v-if="people.length" class="flex flex-wrap items-center gap-2">
        <li
          v-for="person in people"
          :key="person.user?.id ?? ''"
          class="flex min-w-0 max-w-48 items-center gap-1.5 rounded-full border border-pewter bg-slate/30 pl-1 pr-2 py-0.5"
        >
          <UserAvatar
            :name="person.user?.display_name"
            :avatar-path="person.user?.avatar_path"
            box="w-5 h-5"
            text="text-[10px]"
          />
          <!-- Bounded and truncating. An unbounded name grows the chip past its
               container and pushes the ✕ out of reach, so the one entry a person
               most wants gone is the one they can't reach (another
               Fabled project). The name shrinks first; the ✕ stays put. -->
          <span class="min-w-0 truncate text-vellum text-xs">{{ person.user?.display_name ?? "Someone" }}</span>
          <button
            v-if="person.can_remove"
            type="button"
            class="shrink-0 text-ash hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded-full"
            :aria-label="`Remove ${person.user?.display_name ?? 'them'} from this photo`"
            @click="askRemove(person)"
          >
            <X :size="12" />
          </button>
        </li>
      </ul>

      <button
        v-if="!picking"
        type="button"
        class="rounded-full border border-pewter px-2.5 py-0.5 text-xs text-vellum hover:bg-slate/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        @click="startPicking"
      >
        Add someone
      </button>
    </div>

    <!-- The picker only ever offers people who can already see this photo. That
         filtering is the server's, not a convenience: a picker listing everyone
         and failing on submit would report private-room membership one name at
         a time. -->
    <div v-if="picking" class="relative mt-2 max-w-xs">
      <input
        ref="searchInput"
        v-model="query"
        type="text"
        role="combobox"
        aria-expanded="true"
        aria-controls="photo-people-options"
        :aria-activedescendant="active >= 0 ? `photo-people-option-${active}` : undefined"
        autocomplete="off"
        placeholder="Search members"
        aria-label="Search for someone to add to this photo"
        class="w-full rounded-md border border-pewter bg-iron px-2 py-1 text-sm text-parchment placeholder:text-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        @keydown.down.prevent="move(1)"
        @keydown.up.prevent="move(-1)"
        @keydown.enter.prevent="add(candidates[active])"
      />
      <ul
        v-if="candidates.length"
        id="photo-people-options"
        role="listbox"
        class="mt-1 max-h-48 overflow-y-auto rounded-md border border-pewter bg-iron"
      >
        <li v-for="(c, i) in candidates" :id="`photo-people-option-${i}`" :key="c.id" role="option" :aria-selected="i === active">
          <button
            type="button"
            class="flex w-full items-center gap-2 px-2 py-1.5 text-left text-sm text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            :class="i === active ? 'bg-slate/50' : 'hover:bg-slate/30'"
            @click="add(c)"
            @mouseenter="active = i"
          >
            <UserAvatar :name="c.display_name" :avatar-path="c.avatar_path" box="w-6 h-6" text="text-[10px]" />
            <span class="min-w-0 truncate">{{ c.display_name }}</span>
            <span class="text-ash text-xs">@{{ c.handle }}</span>
          </button>
        </li>
      </ul>
      <p v-else-if="!searching" class="mt-1 text-ash text-xs">
        {{ query ? "No matches." : "Nobody left to add." }}
      </p>
    </div>

    <p v-if="error" class="mt-2 text-error text-xs" role="alert">{{ error }}</p>

    <!-- Every removal is permanent — the server tombstones the entry so nobody
         can undo it, including whoever is clicking. That's the point, and it's
         the one thing that has to be said before it happens. -->
    <div
      v-if="removing"
      class="fixed inset-0 z-10 flex items-center justify-center bg-scrim/60 p-4"
      @click.self="removing = null"
    >
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="photo-person-remove-heading"
        class="w-full max-w-sm space-y-3 rounded-xl border-hairline bg-iron p-4 shadow-2xl"
      >
        <h2 id="photo-person-remove-heading" class="font-display text-lg text-parchment">
          {{ removingSelf ? "Take yourself out of this photo?" : `Take ${removingName} out of this photo?` }}
        </h2>
        <p class="text-vellum text-sm">{{ removalWarning(removingSelf) }}</p>
        <p class="text-ash text-sm">The photo itself stays where it was shared. This only removes the name.</p>
        <div class="flex justify-end gap-2">
          <BaseButton variant="ghost" type="button" @click="removing = null">Cancel</BaseButton>
          <BaseButton type="button" :disabled="busy" @click="confirmRemove">
            {{ busy ? "Removing…" : "Remove" }}
          </BaseButton>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from "vue";
import { X } from "lucide-vue-next";
import { photoPeopleApi, type PhotoPerson } from "../api/media";
import type { Author } from "../api/posts";
import { useSessionStore } from "../stores/session";
import { addPersonMessage, removalWarning } from "../utils/photoPeople";
import BaseButton from "./BaseButton.vue";
import UserAvatar from "./UserAvatar.vue";

const props = defineProps<{ assetId: string }>();
const emit = defineEmits<{ left: [] }>();

const session = useSessionStore();

const people = ref<PhotoPerson[]>([]);
const loading = ref(true);
const error = ref("");
const picking = ref(false);
const query = ref("");
const candidates = ref<Author[]>([]);
const searching = ref(false);
const active = ref(0);
const removing = ref<PhotoPerson | null>(null);
const busy = ref(false);
const searchInput = ref<HTMLInputElement | null>(null);

const removingSelf = ref(false);
const removingName = ref("");

// Debounced so typing a name isn't one request per keystroke against a query
// that joins users to a photo's room membership.
let searchTimer: ReturnType<typeof setTimeout> | undefined;

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const res = await photoPeopleApi.list(props.assetId);
    people.value = res.data.items;
  } catch {
    // Not fatal to the viewer — the picture still shows. Say so quietly.
    error.value = "Couldn’t load who’s in this photo.";
  } finally {
    loading.value = false;
  }
}

// The lightbox reuses this component as you arrow between photos, so the asset
// changes under it. Reset everything: a picker left open over the previous
// photo would add someone to the wrong one.
watch(
  () => props.assetId,
  () => {
    picking.value = false;
    query.value = "";
    candidates.value = [];
    removing.value = null;
    load();
  },
  { immediate: true },
);

// The lightbox remounts this on every arrow key, so a pending debounce would
// otherwise fire a request for a photo that is no longer on screen.
onBeforeUnmount(() => clearTimeout(searchTimer));

watch(query, () => {
  clearTimeout(searchTimer);
  searching.value = true;
  searchTimer = setTimeout(search, 200);
});

async function search() {
  try {
    const res = await photoPeopleApi.candidates(props.assetId, query.value.trim());
    candidates.value = res.data.items;
    active.value = 0;
  } catch {
    candidates.value = [];
  } finally {
    searching.value = false;
  }
}

async function startPicking() {
  picking.value = true;
  error.value = "";
  await search();
  await nextTick();
  searchInput.value?.focus();
}

function move(delta: number) {
  if (candidates.value.length === 0) return;
  active.value = (active.value + delta + candidates.value.length) % candidates.value.length;
}

// One layer at a time, and only where there IS a layer: swallowing Escape
// unconditionally would strand the viewer open whenever focus happened to be
// on a chip in this row.
function escape(event: KeyboardEvent) {
  if (removing.value) removing.value = null;
  else if (picking.value) picking.value = false;
  else return;
  event.stopPropagation();
  event.preventDefault();
}

// The lightbox steps photos on left/right. While the picker is open that would
// walk the gallery out from under someone mid-name; the rest of the time
// arrowing through photos from here is exactly what you'd expect.
function guardArrows(event: KeyboardEvent) {
  if (picking.value) event.stopPropagation();
}

async function add(person: Author | undefined) {
  if (!person || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    const res = await photoPeopleApi.add(props.assetId, person.id);
    people.value = [...people.value, res.data];
    // Drop them from the picker rather than refetching: they've been answered
    // for, and the server would no longer offer them anyway.
    candidates.value = candidates.value.filter((c) => c.id !== person.id);
    active.value = 0;
  } catch (err) {
    error.value = addPersonMessage(err);
  } finally {
    busy.value = false;
  }
}

function askRemove(person: PhotoPerson) {
  removing.value = person;
  // Captured now rather than read off `removing` in the template: the copy has
  // to survive the entry disappearing from the list mid-confirmation.
  removingSelf.value = person.user?.id === session.user?.id;
  removingName.value = person.user?.display_name ?? "them";
}

async function confirmRemove() {
  const person = removing.value;
  if (!person || busy.value) return;
  const userId = person.user?.id;
  if (!userId) return;
  busy.value = true;
  error.value = "";
  try {
    await photoPeopleApi.remove(props.assetId, userId);
    people.value = people.value.filter((p) => p.user?.id !== userId);
    removing.value = null;
    // Someone taking themselves out has to see it happen — the photo leaves
    // their "In photos" bucket immediately, not on the next reload. A remove
    // that looks like it didn't work is the one failure this design can't
    // afford.
    if (removingSelf.value) emit("left");
  } catch {
    error.value = "Couldn’t remove that. Try again.";
  } finally {
    busy.value = false;
  }
}
</script>
