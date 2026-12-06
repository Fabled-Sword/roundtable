import { createRouter, createWebHistory } from "vue-router";
import { useSessionStore } from "./stores/session";

import LoginView from "./views/LoginView.vue";
import RegisterView from "./views/RegisterView.vue";
import VerifyEmailView from "./views/VerifyEmailView.vue";
import PasswordResetRequestView from "./views/PasswordResetRequestView.vue";
import PasswordResetConfirmView from "./views/PasswordResetConfirmView.vue";
import ProfileView from "./views/ProfileView.vue";
import SettingsView from "./views/SettingsView.vue";
import FeedView from "./views/FeedView.vue";
import PostDetailView from "./views/PostDetailView.vue";
import SearchView from "./views/SearchView.vue";
import UserProfileView from "./views/UserProfileView.vue";
import RoomView from "./views/RoomView.vue";
import GroupsView from "./views/GroupsView.vue";
import GroupView from "./views/GroupView.vue";
import CalendarView from "./views/CalendarView.vue";
import EventView from "./views/EventView.vue";
import RulesView from "./views/RulesView.vue";
import WelcomeView from "./views/WelcomeView.vue";
import NotificationsView from "./views/NotificationsView.vue";
import AdminView from "./views/AdminView.vue";
import InvitesView from "./views/InvitesView.vue";
import SuspendedView from "./views/SuspendedView.vue";

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/login", component: LoginView, meta: { guestOnly: true } },
    { path: "/register", component: RegisterView, meta: { guestOnly: true } },
    { path: "/verify-email", component: VerifyEmailView },
    { path: "/password-reset", component: PasswordResetRequestView },
    { path: "/reset-password", component: PasswordResetConfirmView },
    // "/" is Promoted — the community stream, a view over what people lifted
    // out of the channels. NOT a channel itself: chat rooms live at
    // /rooms/:id and are the only places anything is said. Both render inside
    // the one persistent shell.
    { path: "/", component: FeedView, meta: { requiresAuth: true } },
    { path: "/rooms/:id", component: RoomView, meta: { requiresAuth: true } },
    { path: "/groups", component: GroupsView, meta: { requiresAuth: true } },
    { path: "/groups/:id", component: GroupView, meta: { requiresAuth: true } },
    { path: "/calendar", component: CalendarView, meta: { requiresAuth: true } },
    { path: "/events/:id", component: EventView, meta: { requiresAuth: true } },
    { path: "/rules", component: RulesView, meta: { requiresAuth: true } },
    // What the software does with your things, and where that stops. Shown once
    // as a first-run screen (AppShell) and permanently reachable here.
    { path: "/welcome", component: WelcomeView, meta: { requiresAuth: true } },
    { path: "/search", component: SearchView, meta: { requiresAuth: true } },
    { path: "/posts/:id", component: PostDetailView, meta: { requiresAuth: true } },
    { path: "/u/:handle", component: UserProfileView, meta: { requiresAuth: true } },
    { path: "/notifications", component: NotificationsView, meta: { requiresAuth: true } },
    { path: "/profile", component: ProfileView, meta: { requiresAuth: true } },
    // Your ACCOUNT, as opposed to /profile which is you. The OIDC link
    // round-trip and the handle-decision notifications both land here.
    { path: "/settings", component: SettingsView, meta: { requiresAuth: true } },
    { path: "/invites", component: InvitesView, meta: { requiresAuth: true } },
    { path: "/admin", component: AdminView, meta: { requiresAuth: true, requiresAdmin: true } },
    // Where a suspended session lives, and the only route it can reach. Signed
    // in, so it requires auth like everything else — what makes it different is
    // that the guard below sends them here instead of letting them past.
    { path: "/suspended", component: SuspendedView, meta: { requiresAuth: true } },
  ],
});

router.beforeEach(async (to) => {
  const session = useSessionStore();
  // Lazily hydrate the session once (on first navigation / hard refresh) so guards
  // see the real auth state instead of bouncing a logged-in user to /login.
  if (session.user === null && !session.isLoading) {
    await session.refresh();
  }
  if (to.meta.requiresAuth && !session.isAuthenticated) {
    return { path: "/login" };
  }
  // A suspended member is signed in and confined. The server refuses everything
  // else anyway (auth/exile.py); this is what stops the app from asking, and
  // what turns a screen full of failed requests into one page that explains
  // itself. Checked before the admin and guest rules so that a suspended admin
  // is still suspended.
  if (session.isSuspended && to.path !== "/suspended") {
    return { path: "/suspended" };
  }
  if (!session.isSuspended && to.path === "/suspended") {
    // Reinstated, or never suspended: this page has nothing to say.
    return { path: "/" };
  }
  if (to.meta.requiresAdmin && !session.canManageConsole) {
    // The console is reachable by admins or anyone holding a management
    // capability (room/emoji); each tab then gates on the specific cap.
    return { path: "/" };
  }
  if (to.meta.guestOnly && session.isAuthenticated) {
    return { path: "/" };
  }
});

export default router;
