<template>
  <!-- Only on a phone that could run it, only when this instance actually
       bundles one, and only until someone waves it away.
       It grows and collapses rather than sliding: it sits IN the content
       column's flow, so a transform would slide it over the composer while
       still reserving its height — the two worst halves of both options. -->
  <Transition
    enter-active-class="transition-all duration-200 overflow-hidden"
    enter-from-class="max-h-0 opacity-0"
    enter-to-class="max-h-40"
    leave-active-class="transition-all duration-200 overflow-hidden"
    leave-from-class="max-h-40"
    leave-to-class="max-h-0 opacity-0"
  >
    <div
      v-if="shouldOffer && release"
      class="shrink-0 bg-iron shadow-2xl border-t-hairline"
      role="region"
      aria-label="Get the Android app"
    >
      <div class="flex items-center gap-3 p-3 pb-0">
        <RoundtableMark class="w-9 h-9 shrink-0" />
        <div class="min-w-0 flex-1">
          <p class="text-parchment text-sm font-medium">Get the Android app</p>
          <p class="text-ash text-xs truncate">
            Push notifications and calls that keep working in the background ·
            {{ formatBytes(release.size_bytes) }}
          </p>
        </div>
        <!-- A plain link, not a fetch: the browser's own download UI is the
             right one for 25MB, it can resume, and it hands the file to
             Android's installer the way a download from anywhere else would. -->
        <BaseButton :href="release.apk_url" download class="shrink-0" @click="dismiss">
          Install
        </BaseButton>
        <button
          type="button"
          class="shrink-0 p-2 text-ash hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          aria-label="Not now"
          @click="dismiss"
        >
          <X :size="18" />
        </button>
      </div>
      <!-- Said plainly rather than discovered at the installer: an APK from a
           community server is a sideload, and Android will ask. Anyone who
           can't allow that should know before the download, not after. -->
      <!-- The gesture bar sits under this on most phones, so the last element
           in the bar pays for it. -->
      <p class="px-3 pt-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] text-ash text-[11px]">
        Installs from this server, not the Play Store — Android will ask you to allow it.
        You can always get it later from Settings.
      </p>
    </div>
  </Transition>
</template>

<script setup lang="ts">
import { onMounted } from "vue";
import { X } from "lucide-vue-next";
import BaseButton from "./BaseButton.vue";
import RoundtableMark from "./RoundtableMark.vue";
import { formatBytes } from "../api/media";
import { useNativeApp } from "../composables/useNativeApp";

const { release, shouldOffer, load, dismiss } = useNativeApp();

onMounted(load);
</script>
