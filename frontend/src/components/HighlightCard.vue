<template>
  <!-- A post someone vouched for. The strip above it is the whole point: a
       ranked surface that can't say who put something in front of you, and why,
       is the thing people distrust about feeds — and attribution is also what
       makes a bad call one click to trace and undo. -->
  <div class="rounded-lg border border-accent/40 bg-obsidian/40 overflow-hidden">
    <div class="flex items-center gap-2 px-3 py-1.5 bg-accent/10 text-xs">
      <Sparkle :size="13" class="text-accent shrink-0" />
      <UserAvatar
        v-if="highlight.highlighted_by"
        :name="highlight.highlighted_by.display_name"
        :avatar-path="highlight.highlighted_by.avatar_path"
        box="w-4 h-4"
        text="text-[9px]"
      />
      <span class="text-vellum min-w-0 truncate">
        <template v-if="highlight.highlighted_by">
          Highlighted by
          <span class="text-parchment">{{ highlight.highlighted_by.display_name }}</span>
          <RoleBadge :user-id="highlight.highlighted_by.id" />
        </template>
        <!-- The account is gone but the record isn't. -->
        <template v-else>Highlighted by a moderator</template>
      </span>
      <span class="text-ash shrink-0 ml-auto" :title="expiryTitle">{{ expiryLabel }}</span>
      <button
        v-if="highlight.can_remove"
        type="button"
        class="text-ash hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded shrink-0"
        :disabled="removing"
        aria-label="Remove this highlight"
        title="Remove this highlight"
        @click="remove"
      >
        <X :size="13" />
      </button>
    </div>

    <p v-if="highlight.reason" class="px-3 pt-2 text-vellum text-sm italic">
      “{{ highlight.reason }}”
    </p>

    <div class="p-2">
      <PostCard :post="highlight.post" show-group @removed="emit('dismiss', highlight.id)" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { Sparkle, X } from "lucide-vue-next";
import { highlightsApi, type Highlight } from "../api/highlights";
import PostCard from "./PostCard.vue";
import RoleBadge from "./RoleBadge.vue";
import UserAvatar from "./UserAvatar.vue";

const props = defineProps<{ highlight: Highlight }>();
const emit = defineEmits<{ dismiss: [id: string] }>();

const removing = ref(false);

// Shown so nobody has to wonder whether this is stuck here permanently — the
// answer is always no, and saying so is what keeps the surface trusted.
const expiryLabel = computed(() => {
  const ms = Date.parse(props.highlight.expires_at) - Date.now();
  if (ms <= 0) return "expired";
  const days = Math.round(ms / 86_400_000);
  if (days >= 1) return `${days}d left`;
  const hours = Math.max(1, Math.round(ms / 3_600_000));
  return `${hours}h left`;
});

const expiryTitle = computed(
  () => `Stops being highlighted on ${new Date(props.highlight.expires_at).toLocaleString()}`,
);

async function remove() {
  if (removing.value) return;
  removing.value = true;
  try {
    await highlightsApi.remove(props.highlight.post.id);
    emit("dismiss", props.highlight.id);
  } catch {
    // Leave it in place; a failed removal shouldn't look like a success.
    removing.value = false;
  }
}
</script>
