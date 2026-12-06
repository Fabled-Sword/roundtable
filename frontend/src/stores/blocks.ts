import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { blocksApi, type BlockedMember } from "../api/blocks";
import { createRegistryStore } from "./registry";

/**
 * Who this member has chosen not to hear from.
 *
 * **The server is the authority and does the real filtering** — every read path
 * consults the block list before it serializes anything, so a fresh page load is
 * correct without this store existing at all. What this exists for is the two
 * things the server cannot do from over there:
 *
 * 1. **Live frames.** A realtime message is ONE payload broadcast to the whole
 *    room, so it cannot be filtered per recipient. The client holds the list and
 *    tombstones an arrival itself.
 * 2. **Acting immediately.** Blocking someone should quiet the room you are
 *    looking at now, not on your next reload.
 */
export const useBlocksStore = defineStore("blocks", () => {
  const members = ref<BlockedMember[]>([]);

  const ids = computed(() => new Set(members.value.map((m) => m.id)));

  function isBlocked(userId: string | null | undefined): boolean {
    return userId != null && ids.value.has(userId);
  }

  const registry = createRegistryStore({
    fetch: () => blocksApi.list().then((res) => res.data.items),
    apply: (items: BlockedMember[]) => {
      members.value = items;
    },
    reset: () => {
      members.value = [];
    },
  });

  async function block(user: { id: string }): Promise<void> {
    await blocksApi.block(user.id);
    // Re-read rather than push a local stub: the row carries a `blocked_at` the
    // server minted, and the Settings list sorts on it.
    await registry.refresh();
  }

  async function unblock(userId: string): Promise<void> {
    await blocksApi.unblock(userId);
    members.value = members.value.filter((m) => m.id !== userId);
  }

  return { members, ids, isBlocked, block, unblock, ...registry };
});
