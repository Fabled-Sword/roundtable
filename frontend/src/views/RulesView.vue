<template>
  <div class="page-container space-y-5">
    <header class="space-y-1">
      <h1 class="font-display text-2xl text-parchment">Community rules</h1>
      <p class="text-ash text-sm">The ground rules that keep this place good. Be decent — the rest is detail.</p>
    </header>

    <p v-if="loading && rules.items.length === 0" class="text-ash text-sm">Loading…</p>
    <p v-else-if="error" class="text-error text-sm" role="alert">Couldn’t load the rules. Try again shortly.</p>

    <div
      v-else-if="rules.items.length === 0"
      class="rounded-lg border-hairline bg-iron px-4 py-10 text-center"
    >
      <p class="text-parchment text-sm">No rules have been posted yet.</p>
      <p class="text-ash text-xs mt-1">Check back once the moderators set them.</p>
    </div>

    <ol v-else class="space-y-3">
      <li v-for="(r, i) in rules.items" :key="r.id" class="rounded-lg border-hairline bg-iron p-4">
        <div class="flex gap-3">
          <span class="font-display text-accent text-lg tabular-nums shrink-0 leading-7" aria-hidden="true">{{ i + 1 }}</span>
          <div class="min-w-0">
            <h2 class="text-parchment font-medium break-words">{{ r.title }}</h2>
            <p v-if="r.body" class="text-vellum text-sm mt-1 whitespace-pre-wrap break-words">{{ r.body }}</p>
          </div>
        </div>
      </li>
    </ol>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRulesStore } from "../stores/rules";

const rules = useRulesStore();
const loading = ref(false);
const error = ref(false);

onMounted(async () => {
  loading.value = !rules.loaded;
  const ok = await rules.refresh();
  if (!ok && !rules.loaded) error.value = true;
  // Opening the rules page IS reviewing them — clear the on-change banner.
  if (rules.needsAck) await rules.ack();
  loading.value = false;
});
</script>
