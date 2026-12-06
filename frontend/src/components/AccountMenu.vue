<template>
  <div ref="root" class="relative">
    <!-- A cog, not the avatar. The avatar sits an inch to the left on the
         identity card and can never be a different picture, so showing it twice
         only asked which one to click. -->
    <button
      type="button"
      class="rounded p-1 text-vellum hover:text-parchment hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      :aria-expanded="open"
      aria-haspopup="menu"
      aria-label="Settings and account"
      title="Settings"
      @click="open = !open"
    >
      <Settings :size="16" />
    </button>

    <template v-if="open">
      <!-- Click-catcher: closes the menu on any outside click. -->
      <div
        role="menu"
        class="absolute right-0 mt-2 w-48 z-40 bg-iron border border-pewter rounded-lg shadow-lg py-1 text-sm"
      >
        <!-- The handle only: the display name is already on the card this menu
             hangs off, and repeating it here wastes the first line. -->
        <div class="px-3 py-2 border-b border-pewter">
          <p class="text-ash text-xs truncate">@{{ session.user?.handle }}</p>
        </div>
        <router-link
          to="/profile"
          role="menuitem"
          class="block px-3 py-2 text-vellum hover:bg-slate hover:text-parchment focus:outline-none focus:bg-slate focus:text-parchment"
          @click="open = false"
        >
          Profile
        </router-link>
        <router-link
          to="/settings"
          role="menuitem"
          class="block px-3 py-2 text-vellum hover:bg-slate hover:text-parchment focus:outline-none focus:bg-slate focus:text-parchment"
          @click="open = false"
        >
          Settings
        </router-link>
        <router-link
          v-if="canInvite"
          to="/invites"
          role="menuitem"
          class="block px-3 py-2 text-vellum hover:bg-slate hover:text-parchment focus:outline-none focus:bg-slate focus:text-parchment"
          @click="open = false"
        >
          Invite
        </router-link>
        <router-link
          v-if="session.canManageConsole"
          to="/admin"
          role="menuitem"
          class="block px-3 py-2 text-vellum hover:bg-slate hover:text-parchment focus:outline-none focus:bg-slate focus:text-parchment"
          @click="open = false"
        >
          Admin
        </router-link>
        <div class="my-1 border-t border-pewter"></div>
        <!-- Theme joins the settings menu now that the rail has no room for a
             standing toggle. Still one click once the menu is open — and it is
             a SHORTCUT: the setting itself lives on /settings under Appearance,
             which is where somebody looks for it when the menu isn't open. -->
        <button
          type="button"
          role="menuitem"
          class="w-full flex items-center gap-2 text-left px-3 py-2 text-vellum hover:bg-slate hover:text-parchment focus:outline-none focus:bg-slate focus:text-parchment"
          @click="toggleTheme"
        >
          <component :is="theme === 'dark' ? Sun : Moon" :size="14" />
          {{ theme === "dark" ? "Light theme" : "Dark theme" }}
        </button>
        <div class="my-1 border-t border-pewter"></div>
        <button
          type="button"
          role="menuitem"
          class="w-full text-left px-3 py-2 text-vellum hover:bg-slate hover:text-parchment focus:outline-none focus:bg-slate focus:text-parchment"
          @click="onLogout"
        >
          Sign out
        </button>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { Moon, Settings, Sun } from "lucide-vue-next";
import { useSessionStore } from "../stores/session";
import { useTheme } from "../composables/useTheme";
import { useDismiss } from "../composables/useDismiss";

// canInvite is computed in AppShell (needs the config store), so it's passed in
// rather than re-derived here. Optional with a default rather than required:
// every wrapper that forwards it holds it as optional, and a required boolean
// here has now failed the typecheck twice for a menu item that simply defaults
// to hidden.
withDefaults(defineProps<{ canInvite?: boolean }>(), { canInvite: false });

const session = useSessionStore();
const router = useRouter();
const { theme, toggle: toggleTheme } = useTheme();

const root = ref<HTMLElement | null>(null);
const open = ref(false);

// Same treatment as the search and notification menus: a press outside, focus
// leaving, or Escape. Escape is heard on the window: a handler on the root
// element fires only while focus is still inside the menu.
useDismiss(root, () => open.value, () => { open.value = false; });

async function onLogout() {
  open.value = false;
  await session.logout();
  router.push("/login");
}
</script>
