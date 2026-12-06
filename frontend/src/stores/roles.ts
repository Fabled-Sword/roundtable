import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { roleApi, type RoleBadgeData } from "../api/roles";
import { createRegistryStore } from "./registry";

// App-wide title-badge registry: every role + who holds it. Loaded once on auth
// (AppShell) and refreshed when an admin edits roles. Small in a closed
// community, so we hold the whole assignment map (like the emoji/presence stores).
export const useRolesStore = defineStore("roles", () => {
  const roles = ref<RoleBadgeData[]>([]);
  const assignments = ref<Record<string, string[]>>({});

  const byId = computed(() => {
    const m = new Map<string, RoleBadgeData>();
    for (const r of roles.value) m.set(r.id, r);
    return m;
  });

  // A user's roles, highest position first.
  function rolesOf(userId: string | null | undefined): RoleBadgeData[] {
    if (!userId) return [];
    const ids = assignments.value[userId] ?? [];
    return ids
      .map((id) => byId.value.get(id))
      .filter((r): r is RoleBadgeData => !!r)
      .sort((a, b) => b.position - a.position);
  }

  // The badge shown next to a name (the highest-priority role).
  function primaryRole(userId: string | null | undefined): RoleBadgeData | null {
    return rolesOf(userId)[0] ?? null;
  }

  const registry = createRegistryStore({
    fetch: () => roleApi.badges().then((res) => res.data),
    apply: (data: { roles: RoleBadgeData[]; assignments: Record<string, string[]> }) => {
      roles.value = data.roles;
      assignments.value = data.assignments;
    },
    reset: () => {
      roles.value = [];
      assignments.value = {};
    },
  });

  return { roles, assignments, byId, rolesOf, primaryRole, ...registry };
});
