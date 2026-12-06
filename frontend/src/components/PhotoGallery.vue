<template>
  <!-- A member's photos, on their profile. Deliberately ONE stream with a
       filter over it rather than separate "uploads" and "shared" sections:
       "anything they upload personal or otherwise should land in a steam of
       content visible in a view of their profile". -->
  <section class="mt-4 bg-iron border border-pewter rounded-lg p-6" aria-labelledby="photos-heading">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h2 id="photos-heading" class="font-display text-xl text-parchment">
        Photos
        <span v-if="total !== null" class="text-ash text-sm font-sans">{{ total }}</span>
      </h2>
      <BaseButton v-if="owned" variant="ghost" type="button" :disabled="uploading" @click="pick">
        {{ uploading ? "Uploading…" : "Add photo" }}
      </BaseButton>
    </div>

    <!-- Where they were posted IS the category — the same buckets a channel's
         own gallery uses. A chip row rather than a segmented control because
         the count is however many channels someone posts in. -->
    <div
      v-if="buckets && buckets.length > 1"
      class="mt-3 flex gap-2 overflow-x-auto pb-1"
      role="tablist"
      aria-label="Filter photos by where they were posted"
    >
      <button
        v-for="opt in bucketOptions"
        :key="opt.key"
        type="button"
        role="tab"
        :aria-selected="bucket === opt.key"
        class="shrink-0 rounded-full px-3 py-1 text-xs border transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :class="
          bucket === opt.key
            ? 'bg-accent text-oncolor border-accent'
            : 'text-vellum border-pewter hover:bg-slate/40'
        "
        @click="bucket = opt.key"
      >
        {{ opt.label }} <span class="text-ash">{{ opt.count }}</span>
      </button>
    </div>

    <!-- Owner-only, and worth saying once where it can't be missed: what lands
         here automatically is only what was already public. -->
    <p v-if="owned" class="mt-2 text-ash text-xs">
      Pictures you share in the main space show up here. Anything from a DM or a group stays hidden
      until you choose to show it.
    </p>

    <input ref="fileInput" type="file" accept="image/*" class="hidden" @change="upload" />

    <!-- An animated upload is not in the grid until its conversion lands, and
         "I added a GIF and nothing appeared" is indistinguishable from a
         failure. So the wait is stated, and so is the outcome. -->
    <p v-if="preparing" class="mt-3 text-vellum text-sm" role="status">
      Preparing that animation… it will appear here when it is ready.
    </p>
    <p v-if="error" class="mt-3 text-error text-sm" role="alert">{{ error }}</p>

    <p v-if="loading && photos.length === 0" class="mt-4 text-ash text-sm">Loading…</p>

    <p v-else-if="photos.length === 0" class="mt-4 text-ash text-sm">
      {{ emptyCopy }}
    </p>

    <ul v-else class="mt-4 grid grid-cols-3 sm:grid-cols-4 md:grid-cols-5 gap-2">
      <li v-for="(photo, i) in photos" :key="photo.id">
        <PhotoTile :photo="photo" :description="describePhoto(photo)" @open="open(i)">
          <!-- Only the owner ever sees a private tile, so the marker is only
               ever shown to them — it tells them why nobody else mentions it. -->
          <span
            v-if="mine(photo) && photo.visibility === 'private'"
            class="absolute top-1 right-1 rounded-full bg-scrim/70 p-1 text-vellum"
            title="Hidden from your profile"
          >
            <EyeOff :size="12" aria-hidden="true" />
          </span>
        </PhotoTile>
      </li>
    </ul>

    <div v-if="nextCursor" class="mt-4 flex justify-center">
      <BaseButton variant="ghost" type="button" :disabled="loading" @click="loadMore">
        {{ loading ? "Loading…" : "Load more" }}
      </BaseButton>
    </div>

    <PhotoLightbox
      v-if="viewing !== null"
      :photos="photos"
      :start="viewing"
      :owned="owned && bucket !== TAGGED"
      @close="viewing = null"
      @updated="onUpdated"
      @removed="onRemoved"
      @left="onLeft"
    />
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { EyeOff } from "lucide-vue-next";
import {
  TAGGED,
  UPLOADS,
  describePhoto,
  photosApi,
  transcodeApi,
  uploadMedia,
  type MediaAsset,
  type PhotoBucket,
} from "../api/media";
import BaseButton from "./BaseButton.vue";
import PhotoLightbox from "./PhotoLightbox.vue";
import PhotoTile from "./PhotoTile.vue";

// `initialBucket` seeds the filter from the URL, so the "said you're in a
// photo" notification can land someone directly on their own "In photos"
// rather than on a profile they then have to hunt through.
const props = defineProps<{ userId: string; owned: boolean; initialBucket?: string }>();

const photos = ref<MediaAsset[]>([]);
const buckets = ref<PhotoBucket[] | null>(null);
const total = ref<number | null>(null);
const nextCursor = ref<string | null>(null);
const loading = ref(true);
const uploading = ref(false);
const preparing = ref(false);
const error = ref("");
const bucket = ref(props.initialBucket ?? "");
const viewing = ref<number | null>(null);
const fileInput = ref<HTMLInputElement | null>(null);

// "All" first, then wherever they've posted. The server has already dropped any
// room this viewer can't be told about, so nothing here needs re-checking.
const bucketOptions = computed(() => [
  { key: "", label: "All", count: total.value ?? 0 },
  ...(buckets.value ?? []).map((b) => ({ key: b.key, label: bucketLabel(b), count: b.count })),
]);

function bucketLabel(b: PhotoBucket): string {
  // Both reserved buckets have a null room_id and their own server-side label,
  // so switch on the key — testing room_id would render "In photos" as
  // "Uploads".
  if (b.key === UPLOADS || b.key === TAGGED) return b.label ?? "Photos";
  const name = b.label ?? "Channel";
  // Several spaces will each have a `general`, so the space name disambiguates.
  return b.group_name ? `${b.group_name} · ${name}` : name;
}

// Whether a tile is the profile subject's OWN photo. Everywhere but "In
// photos" that is every tile; there it is none of them, and the private marker
// and the owner controls have to follow the photo rather than the page.
function mine(photo: MediaAsset): boolean {
  return props.owned && photo.owner?.id === props.userId;
}

const emptyCopy = computed(() => {
  if (!props.owned) return "No photos to see here.";
  if (bucket.value === TAGGED) return "Nobody has said you’re in a photo yet.";
  if (bucket.value === UPLOADS) return "You haven’t uploaded any photos yet.";
  if (bucket.value) return "Nothing from here yet.";
  return "No photos yet. Add one, or share a picture in a channel.";
});

async function load(reset: boolean) {
  loading.value = true;
  error.value = "";
  try {
    const res = await photosApi.list(props.userId, {
      bucket: bucket.value || undefined,
      cursor: reset ? undefined : (nextCursor.value ?? undefined),
    });
    photos.value = reset ? res.data.items : [...photos.value, ...res.data.items];
    nextCursor.value = res.data.next_cursor;
    // First page only. Later pages send null rather than recount, so treating
    // null as empty here would blank the filter on "Load more".
    if (res.data.buckets) buckets.value = res.data.buckets;
    if (res.data.total !== null) total.value = res.data.total;
  } catch {
    error.value = "Couldn’t load photos. Try again.";
  } finally {
    loading.value = false;
  }
}

function loadMore() {
  load(false);
}

watch(
  [() => props.userId, bucket],
  () => {
    nextCursor.value = null;
    load(true);
  },
  { immediate: true },
);

function pick() {
  fileInput.value?.click();
}

async function upload(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  uploading.value = true;
  error.value = "";
  try {
    // `direct` because this is someone deliberately putting a picture on their
    // own profile — the explicit act that earns being visible.
    const asset = await uploadMedia(file, { source: "direct" });
    nextCursor.value = null;
    // A new upload lands in "Uploads", so a filtered view would reload without
    // it and read as a failed upload. Drop back to All to show what just
    // happened; the watch reloads, so don't also load here.
    if (bucket.value) bucket.value = "";
    else await load(true);
    // An animation is not a photo in this grid until it has converted — the
    // still is deliberately withheld until then, everywhere. Which means the
    // reload above finds nothing, so the wait has to be said out loud and the
    // grid refreshed when it ends.
    if (asset.animated && asset.transcode_state !== "ready") void awaitTranscode(asset.id);
  } catch {
    error.value = "Couldn’t upload that. Check it’s an image under the size limit.";
  } finally {
    uploading.value = false;
    // Clear it, or picking the same file twice in a row fires no change event.
    input.value = "";
  }
}

// Matches the composer's watcher (utils/transcodeWatch.ts) — slow enough to be
// nothing next to the conversion, and giving up past the decode budget plus a
// busy queue rather than polling a tab forever.
const TRANSCODE_POLL_MS = 2000;
const TRANSCODE_GIVE_UP_MS = 180_000;

/**
 * Wait out a conversion and say how it went.
 *
 * A failure here has nowhere else to surface: the asset is absent from the grid
 * by design, so without this the member added a picture, watched nothing
 * happen, and was never told why. That is the exact silence the whole failure
 * surface exists to end, and it would have been reintroduced here.
 */
async function awaitTranscode(assetId: string) {
  preparing.value = true;
  const deadline = Date.now() + TRANSCODE_GIVE_UP_MS;
  try {
    while (Date.now() < deadline) {
      await new Promise((r) => setTimeout(r, TRANSCODE_POLL_MS));
      let reason;
      try {
        reason = (await transcodeApi.reason(assetId)).data;
      } catch {
        return; // Gone, or not ours to ask about. Nothing left to wait for.
      }
      if (reason?.state === "pending") continue;
      if (reason?.state === "failed") {
        error.value = `${reason.error ?? "That animation could not be prepared."} If that doesn’t tell you how to fix it, ask an admin — some of the limits it can hit are theirs to raise.`;
        return;
      }
      await load(true);
      return;
    }
  } finally {
    preparing.value = false;
  }
}

function open(i: number) {
  viewing.value = i;
}

function onUpdated(photo: MediaAsset) {
  const i = photos.value.findIndex((p) => p.id === photo.id);
  if (i !== -1) photos.value[i] = photo;
}

// Someone took themselves out of a photo. The picture is untouched, so this
// only matters in the one bucket that was listing it BECAUSE of the entry —
// everywhere else it should stay put.
function onLeft(id: string) {
  if (bucket.value !== TAGGED) return;
  photos.value = photos.value.filter((p) => p.id !== id);
  decrementChip(TAGGED);
}

function decrementChip(key: string) {
  if (!buckets.value) return;
  // Chips that hit zero go, rather than sitting there advertising nothing.
  buckets.value = buckets.value
    .map((b) => (b.key === key ? { ...b, count: b.count - 1 } : b))
    .filter((b) => b.count > 0);
}

function onRemoved(id: string) {
  const gone = photos.value.find((p) => p.id === id);
  photos.value = photos.value.filter((p) => p.id !== id);
  if (total.value !== null) total.value = Math.max(0, total.value - 1);
  // Decrement its own chip too, or the row keeps advertising a photo that isn't
  // there. A null bucket means the server withheld the room, so there's no chip
  // to adjust. Chips that hit zero go, rather than sitting there dead.
  if (gone?.bucket) decrementChip(gone.bucket);
}
</script>
