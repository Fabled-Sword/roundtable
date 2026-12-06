<template>
  <!-- Service announcements, at the head of the content column and taking real
       height — so it pushes the chrome band and everything under it down rather
       than covering any of it. That is only possible because the band stopped
       floating; an absolutely positioned plate could never have
       been moved by this.

       Not inside a view, unlike RulesBanner: "the server restarts in ten
       minutes" is most useful to the person mid-sentence in a channel, and a
       notice that only exists on the feed is one most people never see. -->
  <div v-if="store.items.length" class="shrink-0 border-b-hairline">
    <div class="shell-band py-2 space-y-1.5">
      <AnnouncementBand
        v-for="a in shown"
        :key="a.id"
        :announcement="a"
        @dismiss="store.dismiss(a.id)"
      />
      <!-- Several at once is possible, and a wall of them is not an announcement,
           it is wallpaper. The rest arrive as each one above is dealt with. -->
      <p v-if="hidden > 0" class="text-ash text-[11px] px-1">
        and {{ hidden }} more {{ hidden === 1 ? "notice" : "notices" }}
      </p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import AnnouncementBand from "./AnnouncementBand.vue";
import { useAnnouncementsStore } from "../stores/announcements";

// At most this many bands before the rest collapse to a count. Three is where a
// ribbon stops reading as chrome and starts eating the screen it heads.
const MAX_SHOWN = 3;

const store = useAnnouncementsStore();

// Already ordered by the server — loudest first, then most recently started — so
// this takes the top of that rather than sorting a second time and risking two
// answers to the same question.
const shown = computed(() => store.items.slice(0, MAX_SHOWN));
const hidden = computed(() => Math.max(0, store.items.length - MAX_SHOWN));
</script>
