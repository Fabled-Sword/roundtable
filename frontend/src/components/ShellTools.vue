<template>
  <!-- The narrow-viewport home for the controls the wide layout spreads between
       the content column (search, alerts) and the rail's identity card (the
       settings cog). Below xl there is no rail to spread them across.
       No theme toggle for a signed-in viewer: it lives in the cog's menu now. -->
  <div class="flex items-center justify-end gap-1.5 text-sm">
    <!-- The narrow layout's tools target: the open view's own actions arrive
         here (ShellContextTools) when the wide chrome band isn't mounted.
         AppShell renders this bar and that band exclusively, so only one of the
         two targets exists at a time. -->
    <div id="shell-tools-compact" class="contents"></div>
    <template v-if="session.isAuthenticated">
      <HeaderSearch />
      <NotificationsBell />
      <AccountMenu :can-invite="canInvite" />
    </template>
    <template v-else>
      <router-link to="/login" class="text-vellum hover:text-parchment">Sign in</router-link>
      <router-link to="/register" class="text-vellum hover:text-parchment">Register</router-link>
      <ThemeToggle />
    </template>
  </div>
</template>

<script setup lang="ts">
import { useSessionStore } from "../stores/session";
import AccountMenu from "./AccountMenu.vue";
import HeaderSearch from "./HeaderSearch.vue";
import NotificationsBell from "./NotificationsBell.vue";
import ThemeToggle from "./ThemeToggle.vue";

// Defaulted rather than optional: AccountMenu wants a definite boolean, and
// "we haven't worked out whether you can invite yet" is not a third state.
withDefaults(defineProps<{ canInvite?: boolean }>(), { canInvite: false });
const session = useSessionStore();
</script>
