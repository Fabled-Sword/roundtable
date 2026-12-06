<template>
  <fieldset class="space-y-2">
    <legend class="text-vellum text-[11px] font-medium uppercase tracking-wide mb-1">Who's in it</legend>

    <SegmentedToggle
      :model-value="kind"
      :options="OPTIONS"
      aria-label="Who's in this room"
      dense
      @update:model-value="choose($event as AudienceKind)"
    />

    <!-- Each state says what it means in a sentence, rather than leaving it to
         be inferred from a set of boxes. "No roles picked" and "not configured
         yet" look identical otherwise, and that is how somebody publishes a
         room they meant to restrict. -->
    <p class="text-vellum text-xs">{{ sentence }}</p>

    <template v-if="kind === 'roles'">
      <p v-if="!roles.length" class="text-ash text-xs">
        No roles yet — create one on the Roles tab to narrow this to a group.
      </p>
      <div v-else class="flex flex-wrap gap-x-3 gap-y-1 pt-0.5">
        <label
          v-for="role in sorted"
          :key="role.id"
          class="flex items-center gap-1.5 text-xs text-vellum cursor-pointer"
        >
          <input
            type="checkbox"
            class="accent-accent"
            :checked="roleIds.includes(role.id)"
            @change="toggle(role.id)"
          />
          <span class="inline-flex items-center gap-1">
            <span class="w-2 h-2 rounded-full shrink-0" :style="{ backgroundColor: role.color }"></span>
            {{ role.name }}
          </span>
        </label>
      </div>
      <!-- Said while somebody is choosing it, not discovered later. Losing a
           role and losing a room with it is surprising exactly once, and the
           moment to warn is the moment the rule is being written. -->
      <p v-if="roleIds.length" class="text-ash text-[11px]">
        They join when they get the role, and leave when they lose it.
      </p>
      <p v-else-if="roles.length" class="text-ash text-[11px]">
        Pick at least one — with none chosen this room is open to everyone.
      </p>
    </template>
  </fieldset>
</template>

<script setup lang="ts">
/**
 * Who a room is for — the whole answer, in one control.
 *
 * Three named states rather than a checkbox with a role list underneath:
 * `auto_join` with no roles and `auto_join` with roles are opposite kinds of
 * room, and the most important distinction on the page should not be carried
 * by an unticked box.
 *
 * Both halves of the audience always travel together in the change event — the
 * server refuses roles on a hand-managed room, and it should never have to say
 * so.
 */
import { computed, ref } from "vue";
import type { RoleBadgeData } from "../api/roles";
import { audienceKind, type AudienceKind } from "../utils/audience";
import SegmentedToggle from "./SegmentedToggle.vue";

const props = defineProps<{
  autoJoin: boolean;
  roleIds: string[];
  roles: RoleBadgeData[];
}>();

const emit = defineEmits<{ change: [{ autoJoin: boolean; roleIds: string[] }] }>();

const OPTIONS = [
  { value: "everyone", label: "Everyone" },
  { value: "roles", label: "These roles" },
  { value: "chosen", label: "Chosen members" },
];

// "These roles" with nothing ticked yet is stored as "everyone" — there is no
// third value for it, and inventing one would mean a room could sit in a state
// the server has no word for. So the INTENT is held here, locally, just long
// enough for the checkboxes to be reachable.
const wantsRoles = ref(false);

const kind = computed(() => {
  const derived = audienceKind(props.autoJoin, props.roleIds);
  return derived === "everyone" && wantsRoles.value ? "roles" : derived;
});

// Same order the badges are drawn in everywhere else — highest position first,
// so the titles that matter most sit where somebody expects to find them.
const sorted = computed(() =>
  [...props.roles].sort((a, b) => b.position - a.position || a.name.localeCompare(b.name)),
);

const sentence = computed(() => {
  if (kind.value === "chosen") return "You add people by hand. Nobody joins on their own.";
  if (kind.value === "everyone") return "Every member, including everyone who joins later.";
  // "any of" is load-bearing: somebody wearing one of three titles is in. A
  // room needing all three would be a room almost nobody can reach.
  const names = sorted.value.filter((r) => props.roleIds.includes(r.id)).map((r) => r.name);
  if (!names.length) return "Nobody's picked yet — as it stands, this is open to everyone.";
  if (names.length === 1) return `Members with the ${names[0]} role.`;
  return `Members with any of: ${names.join(", ")}.`;
});

function choose(next: AudienceKind) {
  if (next === kind.value) return;
  wantsRoles.value = next === "roles";
  const autoJoin = next !== "chosen";
  // Every state change clears the roles: the only one that HAS roles is reached
  // by ticking them, never by picking the segment.
  if (autoJoin === props.autoJoin && props.roleIds.length === 0) return;
  emit("change", { autoJoin, roleIds: [] });
}

function toggle(id: string) {
  const next = props.roleIds.includes(id)
    ? props.roleIds.filter((x) => x !== id)
    : [...props.roleIds, id];
  emit("change", { autoJoin: true, roleIds: next });
}
</script>
