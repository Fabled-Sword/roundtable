<template>
  <!-- The people something is assigned to, each a chip with a × to take them
       off, and a "+ Add" select of everyone who isn't on it yet. -->
  <div class="flex flex-wrap gap-1">
    <span
      v-for="p in people"
      :key="p.id"
      class="inline-flex items-center gap-1 text-xs bg-slate text-parchment rounded-full pl-2 pr-1 py-0.5"
    >
      {{ p.display_name }}
      <button
        type="button"
        class="text-ash hover:text-error focus:outline-none focus-visible:ring-1 focus-visible:ring-accent rounded-full w-4 h-4 leading-none"
        :aria-label="`${removeVerb} ${p.display_name}`"
        @click="emit('remove', p.id)"
      >
        ×
      </button>
    </span>
    <span v-if="people.length === 0" class="text-ash text-xs">{{ emptyText }}</span>
  </div>

  <select
    class="bg-obsidian border border-pewter rounded px-2 py-1 text-xs text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    :aria-label="addLabel"
    @change="onAdd"
  >
    <option value="">+ {{ addLabel }}…</option>
    <option v-for="u in candidates" :key="u.id" :value="u.id">{{ u.display_name }}</option>
  </select>
</template>

<script setup lang="ts">
interface Person {
  id: string;
  display_name: string;
}

defineProps<{
  people: Person[];
  /** Everyone who could be added: the select's options. */
  candidates: Person[];
  emptyText: string;
  /** "Remove", "Revoke from": read before a name on each chip's ×. */
  removeVerb: string;
  /** "Add member", "Award to member": the select's name and first line. */
  addLabel: string;
}>();
const emit = defineEmits<{ add: [userId: string]; remove: [userId: string] }>();

// The select is a one-shot picker: it goes back to its prompt straight away,
// so the same person can be picked again after being taken off.
function onAdd(e: Event) {
  const sel = e.target as HTMLSelectElement;
  const userId = sel.value;
  sel.value = "";
  if (userId) emit("add", userId);
}
</script>
