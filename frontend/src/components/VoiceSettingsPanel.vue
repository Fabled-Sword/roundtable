<template>
  <AnchoredPopover
    v-model:open="open"
    panel-class="right-0 mt-2 w-72 bg-iron border border-pewter rounded-lg shadow-lg p-3 text-sm space-y-3"
    panel-role="menu"
  >
    <template #trigger>
      <button
        type="button"
        class="shrink-0 p-1 rounded text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :aria-expanded="open"
        aria-haspopup="menu"
        aria-label="Voice settings"
        title="Voice settings"
        @click="toggle"
      >
        <Settings :size="15" />
      </button>
    </template>
    <p class="text-parchment font-medium">Voice settings</p>

    <div class="space-y-1.5">
      <span class="text-vellum text-xs">Input mode</span>
      <SegmentedToggle
        :model-value="voicePrefs.inputMode"
        :options="modeOptions"
        aria-label="Voice input mode"
        dense
        @update:model-value="onMode"
      />
      <p class="text-ash text-[11px]">{{ modeHint }}</p>
      <!-- Push-to-talk key binding -->
      <div v-if="voicePrefs.inputMode === 'ptt'" class="flex items-center gap-2 pt-1">
        <span class="text-ash text-xs">Key</span>
        <button
          type="button"
          class="rounded border border-pewter px-2 py-1 text-xs focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          :class="capturing ? 'bg-accent/15 text-accent-fg border-accent/60' : 'text-parchment hover:bg-slate'"
          @click="capturing ? stopCapture() : startCapture()"
        >
          {{ capturing ? "Press any key… (Esc cancels)" : keyLabel(voicePrefs.pttKey) }}
        </button>
      </div>
    </div>

    <!-- Labels are blank until the browser has granted mic access at least
         once; nudge the user so empty-looking pickers aren't a mystery. -->
    <p v-if="labelsHidden" class="text-ash text-xs">
      Join a call (or allow microphone access) to see device names.
    </p>

    <label class="block space-y-1">
      <span class="text-vellum text-xs">Microphone</span>
      <select
        class="w-full bg-slate border border-pewter rounded px-2 py-1.5 text-parchment text-xs focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :value="voicePrefs.micDeviceId"
        @change="onMic"
      >
        <option value="">System default</option>
        <option v-for="(d, i) in mics" :key="d.deviceId" :value="d.deviceId">
          {{ d.label || `Microphone ${i + 1}` }}
        </option>
      </select>
    </label>

    <label v-if="speakerSelectionSupported" class="block space-y-1">
      <span class="text-vellum text-xs">Speaker</span>
      <select
        class="w-full bg-slate border border-pewter rounded px-2 py-1.5 text-parchment text-xs focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :value="voicePrefs.speakerDeviceId"
        @change="onSpeaker"
      >
        <option value="">System default</option>
        <option v-for="(d, i) in speakers" :key="d.deviceId" :value="d.deviceId">
          {{ d.label || `Speaker ${i + 1}` }}
        </option>
      </select>
    </label>
    <p v-else class="text-ash text-xs">
      This browser doesn't support choosing an output device; using the system default.
    </p>
  </AnchoredPopover>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Settings } from "lucide-vue-next";
import { voicePrefs, speakerSelectionSupported, keyLabel, type InputMode } from "../stores/voicePrefs";
import { setMicDevice, setSpeakerDevice, setInputMode } from "../stores/voiceCall";
import SegmentedToggle from "./SegmentedToggle.vue";
import AnchoredPopover from "./AnchoredPopover.vue";

const open = ref(false);
const capturing = ref(false);
const modeOptions = [
  { value: "open-mic", label: "Open mic" },
  { value: "voice-activity", label: "Voice" },
  { value: "ptt", label: "Push to talk" },
];

// One-line explanation of the selected mode (the toggle labels are terse).
const modeHint = computed(() => {
  switch (voicePrefs.inputMode) {
    case "voice-activity":
      return "Transmits when you speak; the threshold adapts to background noise.";
    case "ptt":
      return "Transmits only while you hold the key.";
    default:
      return "Always transmitting — mute to stop.";
  }
});

function onMode(v: string) {
  setInputMode(v as InputMode);
}

// Capture the next key as the push-to-talk binding. Capture phase + stop
// propagation so the key doesn't also trigger transmit or page shortcuts while
// we're binding it.
function captureKey(e: KeyboardEvent) {
  e.preventDefault();
  e.stopPropagation();
  if (e.code !== "Escape") voicePrefs.pttKey = e.code;
  stopCapture();
}
function startCapture() {
  capturing.value = true;
  window.addEventListener("keydown", captureKey, { capture: true });
}
function stopCapture() {
  if (!capturing.value) return;
  capturing.value = false;
  window.removeEventListener("keydown", captureKey, { capture: true });
}
const mics = ref<MediaDeviceInfo[]>([]);
const speakers = ref<MediaDeviceInfo[]>([]);
// True when devices exist but their labels are blank — the signal that the page
// hasn't been granted mic permission yet (labels are gated on it).
const labelsHidden = ref(false);

async function refreshDevices() {
  if (!navigator.mediaDevices?.enumerateDevices) return;
  try {
    const all = await navigator.mediaDevices.enumerateDevices();
    mics.value = all.filter((d) => d.kind === "audioinput");
    speakers.value = all.filter((d) => d.kind === "audiooutput");
    labelsHidden.value = mics.value.length > 0 && mics.value.every((d) => !d.label);
  } catch {
    /* enumeration blocked — leave lists empty, default option still works */
  }
}

function onMic(e: Event) {
  void setMicDevice((e.target as HTMLSelectElement).value);
}
function onSpeaker(e: Event) {
  void setSpeakerDevice((e.target as HTMLSelectElement).value);
}

function toggle() {
  open.value = !open.value;
  if (open.value) void refreshDevices();
}

// Closing the popover (outside click, escape) abandons an in-progress key capture.
watch(open, (v) => {
  if (!v) stopCapture();
});

// Re-enumerate when devices are plugged/unplugged so the lists stay honest.
onMounted(() => {
  navigator.mediaDevices?.addEventListener?.("devicechange", refreshDevices);
});
onBeforeUnmount(() => {
  navigator.mediaDevices?.removeEventListener?.("devicechange", refreshDevices);
  stopCapture();
});
</script>
