import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { emojiApi, type CustomEmoji } from "../api/emoji";
import { createRegistryStore } from "./registry";

// App-wide registry of admin-added custom emoji. Reactions store custom emoji as
// the token ":shortcode:"; this store resolves that to an image for rendering
// and feeds the picker. Loaded once on auth (AppShell), refreshed when an admin
// adds/removes one.
export const useEmojiStore = defineStore("emoji", () => {
  const custom = ref<CustomEmoji[]>([]);

  const byShortcode = computed(() => {
    const m = new Map<string, CustomEmoji>();
    for (const e of custom.value) m.set(e.shortcode, e);
    return m;
  });

  // ":name:" → its CustomEmoji, or null for a plain unicode token.
  function resolve(token: string): CustomEmoji | null {
    if (token.length > 2 && token.startsWith(":") && token.endsWith(":")) {
      return byShortcode.value.get(token.slice(1, -1)) ?? null;
    }
    return null;
  }

  const registry = createRegistryStore({
    fetch: () => emojiApi.list().then((res) => res.data.items),
    apply: (items: CustomEmoji[]) => {
      custom.value = items;
    },
    reset: () => {
      custom.value = [];
    },
  });

  return { custom, byShortcode, resolve, ...registry };
});
