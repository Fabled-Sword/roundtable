<template>
  <section class="rounded-lg border border-pewter bg-iron p-3" aria-labelledby="soundboard-heading">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h3 id="soundboard-heading" class="text-parchment text-sm font-medium">Soundboard</h3>
      <SegmentedToggle
        v-model="tab"
        :options="[
          { value: 'personal', label: 'Yours' },
          { value: 'shared', label: 'Shared' },
        ]"
        aria-label="Which board"
      />
    </div>

    <p v-if="soundboard.error" class="mt-2 text-error text-xs" role="alert">{{ soundboard.error }}</p>

    <p v-if="soundboard.loading" class="mt-3 text-ash text-xs">Loading…</p>

    <p v-else-if="clips.length === 0" class="mt-3 text-ash text-xs">
      {{ emptyCopy }}
    </p>

    <!-- A grid, and the order never changes on its own: a soundboard is muscle
         memory, and a button that moves is a button you have to read. -->
    <ul v-else class="mt-3 grid grid-cols-3 sm:grid-cols-4 gap-2">
      <li v-for="clip in clips" :key="clip.id" class="relative">
        <button
          type="button"
          class="w-full rounded-md border border-pewter bg-slate/30 px-2 py-3 text-xs text-vellum hover:bg-slate/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
          :disabled="firing === clip.id"
          :aria-label="`Play ${clip.label}`"
          @click="fire(clip)"
        >
          <span class="block truncate">{{ clip.label }}</span>
          <span v-if="clip.duration_ms" class="block text-ash text-[10px]">
            {{ seconds(clip.duration_ms) }}
          </span>
        </button>
        <button
          v-if="canRemove"
          type="button"
          class="absolute -top-1 -right-1 rounded-full bg-iron border border-pewter p-0.5 text-ash hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          :aria-label="`Remove ${clip.label}`"
          @click="remove(clip)"
        >
          <X :size="10" />
        </button>
      </li>
    </ul>

    <!-- Adding is gated the same way the server gates it, so there is never a
         control here that comes back 403. -->
    <div v-if="canAdd" class="mt-3 flex items-center gap-2">
      <BaseButton variant="ghost" type="button" :disabled="uploading" @click="pick">
        {{ uploading ? "Adding…" : "Add clip" }}
      </BaseButton>
      <span class="text-ash text-xs">Up to 30 seconds.</span>
    </div>
    <input ref="fileInput" type="file" accept="audio/*" class="hidden" @change="upload" />
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { X } from "lucide-vue-next";
import { soundboardApi, uploadClip, type SoundClip } from "../api/soundboard";
import { loadSoundboard, soundboard } from "../stores/soundboard";
import BaseButton from "./BaseButton.vue";
import SegmentedToggle from "./SegmentedToggle.vue";

const props = defineProps<{ roomId: string }>();

const tab = ref("personal");
const firing = ref<string | null>(null);
const uploading = ref(false);
const fileInput = ref<HTMLInputElement | null>(null);

const clips = computed(() => (tab.value === "personal" ? soundboard.personal : soundboard.shared));
// Your own board is yours; the shared one needs the curator capability. Same
// rule the server applies, asked once and answered by it.
const canAdd = computed(() => tab.value === "personal" || soundboard.canCurate);
const canRemove = canAdd;

const emptyCopy = computed(() =>
  tab.value === "personal"
    ? "No clips yet. Add one and it’s yours alone."
    : "Nothing on the shared board yet.",
);

onMounted(loadSoundboard);

function seconds(ms: number): string {
  return `${Math.max(1, Math.round(ms / 1000))}s`;
}

/** Fire it. Nothing plays from here — the sound arrives on the realtime frame,
 *  which reaches the person who pressed the button by the same path as everyone
 *  else. Playing locally as well would double it up for them alone. */
async function fire(clip: SoundClip) {
  if (firing.value) return;
  firing.value = clip.id;
  try {
    await soundboardApi.play(clip.id, props.roomId);
  } catch {
    soundboard.error = "That didn’t go through.";
  } finally {
    firing.value = null;
  }
}

function pick() {
  fileInput.value?.click();
}

async function upload(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  uploading.value = true;
  soundboard.error = "";
  try {
    const asset = await uploadClip(file);
    // Named from the filename, which is what people actually call their clips.
    const label = file.name.replace(/\.[^.]+$/, "").slice(0, 40) || "Clip";
    await soundboardApi.add(asset.id, label, tab.value === "shared" ? "shared" : "personal");
    await loadSoundboard();
  } catch {
    soundboard.error = "Couldn’t add that. Audio only, up to 30 seconds.";
  } finally {
    uploading.value = false;
    // Or picking the same file twice in a row fires no change event.
    input.value = "";
  }
}

async function remove(clip: SoundClip) {
  try {
    await soundboardApi.remove(clip.id);
    await loadSoundboard();
  } catch {
    soundboard.error = "Couldn’t remove that.";
  }
}
</script>
