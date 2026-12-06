import { defineStore } from "pinia";
import { ref, computed } from "vue";
import { api } from "../api/client";
import type { SuspensionCitation } from "../api/reports";

/**
 * A member's own suspension, as they are shown it.
 *
 * Null for almost everybody. When it is not null the app is not what this
 * member gets: they are confined to their own profile, the reason, and the
 * appeal. The server enforces that regardless (see auth/exile.py) — this field
 * is what lets the client stop asking for things it will only be refused.
 */
export interface SelfSuspension {
  reason: string | null;
  /** Null means indefinite, not unknown. */
  until: string | null;
  cited: SuspensionCitation | null;
}

export interface SelfUser {
  id: string;
  email: string;
  email_verified: boolean;
  display_name: string;
  handle: string;
  avatar_path: string | null;
  bio: string | null;
  status_text: string | null;
  created_at: string;
  email_digest_enabled: boolean;
  web_push_enabled: boolean;
  is_admin: boolean;
  capabilities?: string[];
  suspension?: SelfSuspension | null;
}

export const useSessionStore = defineStore("session", () => {
  const user = ref<SelfUser | null>(null);
  const isLoading = ref(false);
  const isAuthenticated = computed(() => user.value !== null);
  // Signed in, and allowed nothing but their own profile. The router reads this
  // to keep every other route out of reach.
  const suspension = computed(() => user.value?.suspension ?? null);
  const isSuspended = computed(() => suspension.value !== null);
  /**
   * Signed in AND allowed the community.
   *
   * The distinction the shell needs: a suspended member IS authenticated, so
   * keying the nav, the rails, the realtime socket and the app-wide store
   * preloads on `isAuthenticated` would mount the whole application around
   * somebody the server answers 403 for. This is what those key on instead.
   */
  const inCommunity = computed(() => isAuthenticated.value && !isSuspended.value);

  // Effective capability check (admins hold all server-side, reflected here).
  function can(cap: string): boolean {
    return user.value?.capabilities?.includes(cap) ?? false;
  }
  // Console reach: admins, or anyone holding a console-management capability.
  const canManageConsole = computed(
    () =>
      user.value?.is_admin === true ||
      can("manage_boards") ||
      can("manage_rooms") ||
      can("manage_emoji") ||
      can("approve_groups"),
  );

  async function refresh() {
    isLoading.value = true;
    try {
      const response = await api.get<SelfUser>("/api/users/me");
      user.value = response.data;
    } catch {
      // Any failure (401 when logged out, network) means "no current user".
      user.value = null;
    } finally {
      isLoading.value = false;
    }
  }

  async function login(email: string, password: string) {
    const response = await api.post<SelfUser>("/api/auth/login", { email, password });
    user.value = response.data;
  }

  async function logout() {
    await api.post("/api/auth/logout");
    user.value = null;
  }

  return {
    user,
    isLoading,
    isAuthenticated,
    suspension,
    isSuspended,
    inCommunity,
    can,
    canManageConsole,
    refresh,
    login,
    logout,
  };
});
