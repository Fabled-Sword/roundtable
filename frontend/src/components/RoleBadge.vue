<template>
  <span v-if="role || hasBadges" class="inline-flex items-center gap-1 align-middle">
    <span
      v-if="role"
      class="inline-flex items-center rounded-full px-1.5 text-[10px] font-medium leading-tight"
      :style="{ backgroundColor: role.color + '33', color: role.color, border: `1px solid ${role.color}` }"
      :title="allTitles"
    >
      {{ role.name }}
    </span>
    <MemberBadges :user-id="userId" />
  </span>
</template>

<script setup lang="ts">
// Name adornments: the user's primary role title pill (if any) + up to 3
// earned badges they pinned. Renders nothing when the user has neither.
//
// Kept out of the template on purpose: a comment before the root element
// makes this component multi-root, and Vue cannot auto-inherit fallthrough
// attributes onto a fragment — so a `class` from the call site is silently
// dropped. Several call sites pass one.
import { computed } from "vue";
import { useRolesStore } from "../stores/roles";
import { useBadgesStore } from "../stores/badges";
import MemberBadges from "./MemberBadges.vue";

const props = defineProps<{ userId: string | null | undefined }>();
const store = useRolesStore();
const badgesStore = useBadgesStore();
const role = computed(() => store.primaryRole(props.userId));
const hasBadges = computed(() => badgesStore.badgesOf(props.userId).length > 0);
// Hover shows every title when a user holds more than one.
const allTitles = computed(() => store.rolesOf(props.userId).map((r) => r.name).join(" · "));
</script>
