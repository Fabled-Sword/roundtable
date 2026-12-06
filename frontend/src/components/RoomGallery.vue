<template>
  <!-- Everything posted in this channel. The other end of the same fact the
       profile gallery sorts by: "maybe they get sorted by where someone posted
       it and that same sorting exists in their profile".

       View-only on purpose. Managing a photo — hiding it, deleting it — belongs
       on the profile that owns it, not in a room full of other people's. -->
  <div class="flex-1 min-h-0 overflow-y-auto p-4">
    <p v-if="error" class="text-error text-sm" role="alert">{{ error }}</p>

    <p v-if="loading && photos.length === 0" class="text-ash text-sm">Loading…</p>

    <div v-else-if="photos.length === 0" class="h-full flex flex-col items-center justify-center text-center">
      <div class="w-12 h-12 rounded-full bg-slate border-hairline flex items-center justify-center text-accent mb-3">
        <ImageIcon :size="22" />
      </div>
      <p class="text-parchment text-sm font-medium">No pictures here yet</p>
      <p class="text-ash text-xs mt-1">Photos shared in this channel collect here.</p>
    </div>

    <ul v-else class="grid grid-cols-3 sm:grid-cols-4 lg:grid-cols-6 gap-2">
      <li v-for="(photo, i) in photos" :key="photo.id">
        <PhotoTile :photo="photo" :description="tileLabel(photo)" @open="viewing = i" />
      </li>
    </ul>

    <div v-if="nextCursor" class="mt-4 flex justify-center">
      <BaseButton variant="ghost" type="button" :disabled="loading" @click="load(false)">
        {{ loading ? "Loading…" : "Load more" }}
      </BaseButton>
    </div>

    <PhotoLightbox
      v-if="viewing !== null"
      :photos="photos"
      :start="viewing"
      :owned="false"
      @close="viewing = null"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from "vue";
import { Image as ImageIcon } from "lucide-vue-next";
import { describePhoto, photosApi, type RoomPhotoPage } from "../api/media";
import BaseButton from "./BaseButton.vue";
import PhotoLightbox from "./PhotoLightbox.vue";
import PhotoTile from "./PhotoTile.vue";

type RoomPhoto = RoomPhotoPage["items"][number];

const props = defineProps<{ roomId: string }>();

const photos = ref<RoomPhoto[]>([]);
const nextCursor = ref<string | null>(null);
const loading = ref(true);
const error = ref("");
const viewing = ref<number | null>(null);

function tileLabel(photo: RoomPhoto): string {
  const who = photo.owner?.display_name;
  return who ? `${describePhoto(photo)} by ${who}` : describePhoto(photo);
}

async function load(reset: boolean) {
  loading.value = true;
  error.value = "";
  try {
    const res = await photosApi.room(props.roomId, {
      cursor: reset ? undefined : (nextCursor.value ?? undefined),
    });
    photos.value = reset ? res.data.items : [...photos.value, ...res.data.items];
    nextCursor.value = res.data.next_cursor;
  } catch {
    error.value = "Couldn’t load this channel’s photos. Try again.";
  } finally {
    loading.value = false;
  }
}

watch(
  () => props.roomId,
  () => {
    nextCursor.value = null;
    viewing.value = null;
    load(true);
  },
  { immediate: true },
);
</script>
