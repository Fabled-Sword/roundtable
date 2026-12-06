<template>
  <!-- One photo, large, with the rest reachable by arrow key. The chrome sits
       over the image rather than beside it: the picture is what you came for,
       and a panel of controls competing with it makes a gallery feel like a
       file manager. -->
  <div
    ref="root"
    class="fixed inset-0 z-50 flex flex-col bg-scrim/90"
    role="dialog"
    aria-modal="true"
    :aria-label="`Photo ${index + 1} of ${photos.length}`"
    tabindex="-1"
    @keydown.left.prevent="step(-1)"
    @keydown.right.prevent="step(1)"
    @click.self="emit('close')"
  >
    <div class="flex items-center justify-between gap-3 px-4 py-3">
      <p class="text-vellum text-sm" aria-live="polite">{{ index + 1 }} of {{ photos.length }}</p>
      <div class="flex items-center gap-2">
        <template v-if="owned && current">
          <BaseButton variant="ghost" type="button" :disabled="busy" @click="toggleVisibility">
            {{ current.visibility === "members" ? "Hide from profile" : "Show on profile" }}
          </BaseButton>
          <BaseButton variant="ghost" type="button" :disabled="busy" @click="confirming = true">
            Delete
          </BaseButton>
        </template>
        <button
          type="button"
          class="text-ash hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-1"
          aria-label="Close"
          @click="emit('close')"
        >
          <X :size="20" />
        </button>
      </div>
    </div>

    <div class="flex-1 min-h-0 flex items-center justify-center gap-2 px-2 pb-4">
      <button
        v-if="photos.length > 1"
        type="button"
        class="shrink-0 p-2 rounded-full text-vellum hover:text-parchment hover:bg-slate/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        aria-label="Previous photo"
        @click="step(-1)"
      >
        <ChevronLeft :size="24" />
      </button>

      <figure v-if="current" class="min-w-0 min-h-0 flex flex-col items-center gap-2">
        <img
          :src="renditionUrl(current, 1600)"
          :alt="describePhoto(current)"
          class="max-h-[75vh] max-w-full object-contain rounded-lg"
        />
        <figcaption class="text-ash text-xs flex items-center gap-2">
          <!-- Who posted it, in a channel gallery — one room's photos come from
               many people, so the date alone says almost nothing. -->
          <span v-if="current.owner" class="text-vellum">{{ current.owner.display_name }}</span>
          <span>{{ describePhoto(current) }}</span>
          <!-- Where it was posted, and NOTHING where the server withheld it.
               A "hidden channel" placeholder would confirm the room exists,
               which is the whole thing being withheld. -->
          <span v-if="originLabel" class="text-vellum">in {{ originLabel }}</span>
          <!-- Owner-only, and stated plainly: a private photo is hidden from the
               profile grid, NOT withdrawn from wherever it was shared. -->
          <span v-if="owned && current.visibility === 'private'" class="flex items-center gap-1 text-vellum">
            <EyeOff :size="12" aria-hidden="true" /> Hidden from your profile
          </span>
        </figcaption>
      </figure>

      <button
        v-if="photos.length > 1"
        type="button"
        class="shrink-0 p-2 rounded-full text-vellum hover:text-parchment hover:bg-slate/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        aria-label="Next photo"
        @click="step(1)"
      >
        <ChevronRight :size="24" />
      </button>
    </div>

    <!-- Who's in the picture. Shown wherever the lightbox is — a profile
         gallery, a channel's — because the rule is the same either way: if you
         can see the photo you can see, and add to, who's in it. -->
    <PhotoPeople v-if="current" :key="current.id" :asset-id="current.id" @left="onLeft" />

    <p v-if="error" class="px-4 pb-3 text-error text-sm text-center" role="alert">{{ error }}</p>

    <!-- Delete is the one irreversible act here, and it reaches further than the
         gallery, so it says exactly what it will break before it happens. -->
    <div
      v-if="confirming"
      class="absolute inset-0 flex items-center justify-center p-4 bg-scrim/60"
      @click.self="confirming = false"
    >
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="photo-delete-heading"
        class="w-full max-w-sm bg-iron border-hairline rounded-xl shadow-2xl p-4 space-y-3"
      >
        <h2 id="photo-delete-heading" class="font-display text-lg text-parchment">Delete this photo?</h2>
        <p class="text-vellum text-sm">
          The file itself is removed. Anywhere you shared it — a channel, a
          message — will be left with a broken picture. This can’t be undone.
        </p>
        <p class="text-ash text-sm">To take it off your profile but leave it where you shared it, hide it instead.</p>
        <div class="flex justify-end gap-2">
          <BaseButton variant="ghost" type="button" @click="confirming = false">Cancel</BaseButton>
          <BaseButton type="button" :disabled="busy" @click="remove">
            {{ busy ? "Deleting…" : "Delete" }}
          </BaseButton>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ChevronLeft, ChevronRight, EyeOff, X } from "lucide-vue-next";
import { describePhoto, photosApi, renditionUrl, type MediaAsset } from "../api/media";
import type { Author } from "../api/posts";
import BaseButton from "./BaseButton.vue";
import PhotoPeople from "./PhotoPeople.vue";

// `owner` rides along only in a channel gallery, where the photos aren't all
// one person's.
type Photo = MediaAsset & { owner?: Author | null };

const props = defineProps<{ photos: Photo[]; start: number; owned: boolean }>();
const emit = defineEmits<{
  close: [];
  updated: [photo: MediaAsset];
  removed: [id: string];
  // The viewer took themselves out of this photo. Distinct from `removed`: the
  // photo still exists, it just no longer belongs in an "In photos" bucket.
  left: [id: string];
}>();

const index = ref(props.start);
const busy = ref(false);
const error = ref("");
const confirming = ref(false);
const root = ref<HTMLElement | null>(null);

const current = computed<Photo | undefined>(() => props.photos[index.value]);

const originLabel = computed(() => {
  const origin = current.value?.origin;
  if (!origin) return "";
  const name = origin.kind === "dm" ? origin.label : `#${origin.label}`;
  return origin.group_name ? `${name} · ${origin.group_name}` : name;
});

// Escape backs out one layer at a time. Sending it straight past an open
// confirmation to close the whole viewer would read as the delete being
// cancelled and the photo being gone at the same time.
function escape() {
  if (confirming.value) confirming.value = false;
  else emit("close");
}

function step(delta: number) {
  if (props.photos.length === 0) return;
  // Wraps, so arrowing past either end keeps working rather than dead-ending.
  index.value = (index.value + delta + props.photos.length) % props.photos.length;
  error.value = "";
}

// Escape is handled on the WINDOW rather than on the dialog element. It was on
// the element, which only works while focus is still inside it — and clicking
// the picture, or anything else that isn't focusable, is enough to lose that.
// A modal that swallows the whole screen should answer Escape wherever the
// caret happens to be.
function onKeyDown(e: KeyboardEvent) {
  if (e.key === "Escape") {
    e.preventDefault();
    escape();
  }
}

onMounted(async () => {
  window.addEventListener("keydown", onKeyDown);
  await nextTick();
  root.value?.focus();
});

onBeforeUnmount(() => window.removeEventListener("keydown", onKeyDown));

// The viewer follows the list it is given. Emitting `removed` or `left` does
// NOT shorten `props.photos` before the next line — a prop updates when the
// parent re-renders, which is a tick away — so the old code asked whether the
// list was empty while it still held the photo just deleted, never closed, and
// left an empty modal on screen once the parent caught up.
// Watching the length instead is correct whatever removed the
// photo, and needs no promise about when a parent updates.
watch(
  () => props.photos.length,
  (count) => {
    if (count === 0) emit("close");
    else if (index.value >= count) index.value = count - 1;
  },
);

async function toggleVisibility() {
  const photo = current.value;
  if (!photo || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    const next = photo.visibility === "members" ? "private" : "members";
    const res = await photosApi.setVisibility(photo.id, next);
    emit("updated", res.data);
  } catch {
    error.value = "Couldn’t change who can see that. Try again.";
  } finally {
    busy.value = false;
  }
}

function onLeft() {
  const photo = current.value;
  if (!photo) return;
  emit("left", photo.id);
  // Closing (or stepping back) is the length watcher's job — see above.
}

async function remove() {
  const photo = current.value;
  if (!photo || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await photosApi.remove(photo.id);
    emit("removed", photo.id);
    confirming.value = false;
    // The watcher above closes the viewer when that was the last photo, and
    // otherwise holds position so the next one slides in under the same cursor.
  } catch {
    error.value = "Couldn’t delete that. Try again.";
  } finally {
    busy.value = false;
  }
}
</script>
