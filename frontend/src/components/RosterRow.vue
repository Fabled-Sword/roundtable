<template>
  <li class="group relative">
    <router-link
      :to="`/u/${user.handle}`"
      class="flex items-center gap-2 px-3 py-1.5 pr-9 hover:bg-slate/40 focus:outline-none focus:bg-slate/40"
      :class="online ? '' : 'opacity-75'"
    >
      <UserAvatar
        box="w-7 h-7"
        text="text-xs"
        :name="user.display_name"
        :avatar-path="user.avatar_path"
        :online="online"
        dot-size="sm"
      />
      <div class="min-w-0">
        <p class="text-parchment text-xs truncate flex items-center gap-1">
          <span class="truncate">{{ user.display_name }}</span>
          <RoleBadge :user-id="user.id" />
        </p>
        <p v-if="subtitle" class="text-ash text-[11px] truncate" :class="italic ? 'italic' : ''">
          {{ subtitle }}
        </p>
      </div>
    </router-link>
    <button
      type="button"
      class="absolute right-2 top-1/2 -translate-y-1/2 p-1 rounded text-ash opacity-0 group-hover:opacity-100 focus:opacity-100 hover:text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      :title="`Message ${user.display_name}`"
      @click.stop.prevent="emit('message', user.id)"
    >
      <MessageCircle :size="14" />
    </button>
  </li>
</template>

<script setup lang="ts">
/**
 * One person in the roster.
 *
 * Extracted when a room stopped replacing the roster and started sectioning it
 * — the same row is now drawn in up to four places, and the
 * previous arrangement had already drifted: RoomInfoPanel's member rows were
 * inert markup with no profile link and no Message button, so the same person
 * was interactive in one half of the app and not the other. One row is one
 * answer to that.
 */
import { computed } from "vue";
import { MessageCircle } from "lucide-vue-next";
import type { RosterUser } from "../api/presence";
import { lastSeenLabel } from "../utils/presence";
import RoleBadge from "./RoleBadge.vue";
import UserAvatar from "./UserAvatar.vue";

const props = defineProps<{
  user: RosterUser;
  online: boolean;
  /** Ticked by the parent so "Away 8m" ages instead of freezing at render. */
  now: number;
}>();

const emit = defineEmits<{ message: [string] }>();

// What somebody chose to say wins over what we can infer, and it is set in
// their own voice — hence the italic. The last-seen line is ours, so it isn't.
const subtitle = computed(() => {
  if (props.user.status_text) return props.user.status_text;
  return props.online ? "" : lastSeenLabel(props.user, props.now);
});
const italic = computed(() => !!props.user.status_text);
</script>
