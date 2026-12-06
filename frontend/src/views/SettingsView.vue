<template>
  <div class="page-container">
    <h1 class="font-display text-2xl text-parchment">Settings</h1>

    <!-- ─────────────────────────── Android app ────────────────────────── -->
    <!-- FIRST, not last. The banner is an offer you can wave away once; this is
         where it lives afterwards, and on a new phone, and for anyone who never
         saw the banner because they signed in from a desktop. It sat under the
         account section, below Sign out — the end of a page nobody scrolls to
         for something they are actively looking for.
         Absent entirely on an instance that bundles no APK: a null release is
         the single switch for every mention of the app. -->
    <section v-if="appRelease" class="bg-iron border border-pewter rounded-lg p-6 mt-4">
      <h2 class="font-display text-lg text-parchment">Android app</h2>
      <p class="mt-1 text-vellum text-sm">
        Notifications and calls that survive the screen going off. Built and served by this
        community, not the Play Store — Android will ask you to allow the install.
      </p>
      <div class="mt-4 flex items-center gap-3">
        <BaseButton :href="appRelease.apk_url" download>Download</BaseButton>
        <p class="text-ash text-xs">
          Version {{ appRelease.version }} · {{ formatBytes(appRelease.size_bytes) }}
        </p>
      </div>
    </section>

    <!-- ─────────────────────────── Appearance ─────────────────────────── -->
    <section class="bg-iron border border-pewter rounded-lg p-6 mt-4">
      <h2 class="font-display text-lg text-parchment">Appearance</h2>
      <p class="mt-1 text-vellum text-sm">Applies to this browser, not your account.</p>
      <div class="mt-4 space-y-1" role="radiogroup" aria-label="Theme">
        <label
          v-for="option in THEMES"
          :key="option.value"
          class="flex items-center gap-3 rounded-md px-3 py-2 text-sm text-parchment cursor-pointer hover:bg-slate focus-within:ring-2 focus-within:ring-accent"
        >
          <input
            type="radio"
            name="theme"
            class="accent-accent"
            :value="option.value"
            :checked="theme === option.value"
            @change="setTheme(option.value)"
          />
          {{ option.label }}
        </label>
      </div>
    </section>

    <!-- ────────────────────────── Notifications ───────────────────────── -->
    <!-- The digest lived inside the profile's edit form, behind an Edit button,
         filed with the display name and the bio. It is not identity — and the
         digest email itself calls it "manage your notifications", which is
         where it now points. -->
    <section class="bg-iron border border-pewter rounded-lg p-6 mt-4">
      <h2 class="font-display text-lg text-parchment">Notifications</h2>
      <label class="mt-4 flex items-start gap-3 text-sm text-parchment">
        <input
          type="checkbox"
          class="accent-accent mt-0.5"
          :checked="digest"
          :disabled="savingDigest"
          @change="setDigest(($event.target as HTMLInputElement).checked)"
        />
        <span>
          Email me a daily digest of unread activity
          <span class="block text-ash text-xs mt-0.5">
            One message a day, only when there is something waiting.
          </span>
        </span>
      </label>
      <p v-if="digestError" class="mt-2 text-error text-xs" role="alert">{{ digestError }}</p>

      <!-- Two controls because there are genuinely two things, and one switch
           meaning both is how somebody turns off a laptop and is surprised
           their other browser went quiet. The account preference is what
           holds when you sign in somewhere new; the subscription is this
           browser's alone. -->
      <label class="mt-5 flex items-start gap-3 text-sm text-parchment">
        <input
          type="checkbox"
          class="accent-accent mt-0.5"
          :checked="pushPref"
          :disabled="savingPush"
          @change="setPushPref(($event.target as HTMLInputElement).checked)"
        />
        <span>
          Push notifications in the browser
          <!-- Named for what it actually gates. `webpush` is the only push
               channel the server has, and the phone registers none — it
               delivers its own over the live connection — so "everywhere you
               are signed in" would have been untrue. -->
          <span class="block text-ash text-xs mt-0.5">
            Applies to every browser you sign in from. Your phone is separate — it delivers
            its own.
          </span>
        </span>
      </label>
      <p v-if="pushError" class="mt-2 text-error text-xs" role="alert">{{ pushError }}</p>

      <div class="mt-3 ml-7 flex items-center gap-3 text-sm">
        <span class="text-vellum">
          This browser:
          <span class="text-parchment">{{ browserPushLabel }}</span>
        </span>
        <button
          v-if="pushAvailable"
          type="button"
          class="text-accent text-xs hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded disabled:text-ash disabled:no-underline"
          :disabled="!pushPref || togglingBrowser"
          @click="toggleBrowserPush"
        >
          {{ browserPushOn ? "Turn off here" : "Turn on here" }}
        </button>
      </div>
      <p v-if="!pushAvailable" class="mt-1 ml-7 text-ash text-xs">
        This browser can't receive push notifications.
      </p>
      <p v-else-if="!pushPref" class="mt-1 ml-7 text-ash text-xs">
        Switch the setting above on first — with it off, nothing is sent to any browser.
      </p>
    </section>

    <!-- ───────────────────────── Blocked members ──────────────────────── -->
    <!-- Where a block is undone. You block somebody from their profile; months
         later you won't remember who, so the list lives here with the rest of
         your account. Hidden when empty rather than shown as an empty state: a
         card reading "you haven't blocked anyone" on everybody's settings page
         suggests it is a thing they ought to be doing. -->
    <section v-if="blockedMembers.length" class="bg-iron border border-pewter rounded-lg p-6 mt-4">
      <h2 class="font-display text-lg text-parchment">Blocked members</h2>
      <p class="mt-1 text-vellum text-sm">
        You don't see their messages, reactions or mentions, and they can't start a conversation
        with you. They were never told, and unblocking is silent too.
      </p>
      <ul class="mt-4 space-y-2">
        <li
          v-for="m in blockedMembers"
          :key="m.id"
          class="flex items-center justify-between gap-3 rounded-md border border-pewter bg-obsidian px-3 py-2"
        >
          <div class="min-w-0">
            <p class="text-parchment text-sm truncate">{{ m.display_name }}</p>
            <p class="text-ash text-xs">@{{ m.handle }} · blocked {{ fmtDate(m.blocked_at) }}</p>
          </div>
          <BaseButton variant="ghost" :disabled="unblocking === m.id" @click="unblockMember(m.id)">
            {{ unblocking === m.id ? "Removing…" : "Unblock" }}
          </BaseButton>
        </li>
      </ul>
      <p v-if="blockError" class="mt-2 text-error text-xs" role="alert">{{ blockError }}</p>
    </section>

    <!-- ──────────────────────────── Account ───────────────────────────── -->
    <section class="bg-iron border border-pewter rounded-lg p-6 mt-4">
      <h2 class="font-display text-lg text-parchment">Handle</h2>
      <p class="mt-1 text-vellum text-sm">
        Your public ID is <span class="font-medium">@{{ session.user?.handle }}</span> — how others
        <span class="text-vellum">@mention</span> you. Changing it needs admin approval.
      </p>

      <!-- Pending request state -->
      <div v-if="pendingRequest" class="mt-4 rounded-md bg-slate/40 border border-pewter px-3 py-2">
        <p class="text-sm text-parchment">
          Requested: <span class="font-medium">@{{ pendingRequest.requested_handle }}</span>
          <span class="text-ash"> — awaiting admin approval.</span>
        </p>
        <p v-if="pendingRequest.note" class="text-ash text-xs mt-1">“{{ pendingRequest.note }}”</p>
        <BaseButton class="mt-2" variant="ghost" :disabled="handleBusy" @click="cancelHandle">
          Cancel request
        </BaseButton>
      </div>

      <!-- Request form -->
      <template v-else>
        <form v-if="showHandleForm" class="mt-4 space-y-3" @submit.prevent="submitHandle">
          <div>
            <BaseInput
              :model-value="newHandle"
              @update:model-value="onNewHandle"
              label="New handle"
              autocomplete="off"
              :error="handleError || undefined"
            />
            <p class="mt-1 text-ash text-xs">
              Preview: <span class="text-vellum">@{{ newHandle || "…" }}</span>. 2–20 chars:
              letters, numbers, <code>-</code> or <code>_</code>.
            </p>
          </div>
          <BaseInput v-model="handleNote" label="Reason (optional)" autocomplete="off" />
          <div class="flex gap-2">
            <BaseButton type="submit" :disabled="handleBusy || !newHandle">
              {{ handleBusy ? "Submitting…" : "Submit request" }}
            </BaseButton>
            <BaseButton type="button" variant="ghost" @click="showHandleForm = false">Cancel</BaseButton>
          </div>
        </form>
        <BaseButton v-else class="mt-4" variant="ghost" @click="openHandleForm">
          Request a different handle
        </BaseButton>
      </template>
    </section>

    <!-- Connected accounts: external OIDC logins linked to this account. -->
    <section
      v-if="allProviders.length || linkedIdentities.length"
      class="bg-iron border border-pewter rounded-lg p-6 mt-4"
    >
      <h2 class="font-display text-lg text-parchment">Connected accounts</h2>
      <p class="mt-1 text-vellum text-sm">
        Sign in faster by connecting an external account. You can remove a connection anytime.
      </p>

      <p v-if="linkedJustNow" class="mt-3 text-moss text-xs">Account connected.</p>
      <p v-if="linksError" class="mt-3 text-error text-xs" role="alert">{{ linksError }}</p>

      <ul v-if="linkedIdentities.length" class="mt-4 space-y-2">
        <li
          v-for="l in linkedIdentities"
          :key="l.provider"
          class="flex items-center justify-between gap-3 rounded-md border border-pewter bg-obsidian px-3 py-2"
        >
          <div class="min-w-0">
            <p class="text-parchment text-sm">{{ l.label }}</p>
            <p class="text-ash text-xs">Connected {{ fmtDate(l.linked_at) }}</p>
          </div>
          <BaseButton
            variant="ghost"
            :disabled="unlinkBusy === l.provider || !canUnlink"
            @click="unlinkAccount(l)"
          >
            {{ unlinkBusy === l.provider ? "Removing…" : "Remove" }}
          </BaseButton>
        </li>
      </ul>
      <p v-else class="mt-4 text-ash text-sm">No connected accounts yet.</p>

      <p v-if="linkedIdentities.length && !canUnlink" class="mt-2 text-ash text-xs">
        Set a password before removing your only sign-in method.
      </p>

      <div v-if="connectable.length" class="mt-4 flex flex-wrap gap-2">
        <BaseButton
          v-for="p in connectable"
          :key="p.slug"
          variant="secondary"
          :href="oidcApi.linkStartUrl(p.slug)"
        >
          Connect {{ p.label }}
        </BaseButton>
      </div>
    </section>

    <!-- The first-run disclosure keeps a permanent home, which is most of why
         it is a page rather than a one-time dialog: somebody who skimmed it on
         their first day has to be able to find it again on the day it matters. -->
    <section class="bg-iron border border-pewter rounded-lg p-6 mt-4">
      <h2 class="font-display text-lg text-parchment">Privacy and your uploads</h2>
      <p class="text-ash text-sm mt-1">
        What this place does with the things you post — pictures, links, attachments — and,
        just as importantly, what that does not protect you from.
      </p>
      <router-link
        to="/welcome"
        class="inline-block mt-3 text-accent text-sm underline hover:opacity-80 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
      >
        Read it again
      </router-link>
    </section>

    <SignedInDevices />

    <section class="bg-iron border border-pewter rounded-lg p-6 mt-4">
      <h2 class="font-display text-lg text-parchment">Sign out</h2>
      <p class="mt-1 text-vellum text-sm">Ends this session on this device only.</p>
      <BaseButton variant="secondary" class="mt-4" @click="onLogout">Sign out</BaseButton>
    </section>

  </div>
</template>

<script setup lang="ts">
// Everything about your ACCOUNT, as opposed to everything about YOU — which is
// /profile, and is what other people see.
//
// The split is the phone's, not a parallel invention: ui/settings/SettingsScreen
// already runs Appearance → Notifications → Blocked members → Account → About,
// and this follows it section for section wherever the web has an equivalent.
// Custom emoji is the one it doesn't: on the web that lives in the admin
// console behind `manage_emoji`, so there is nothing here to mirror.
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { api, ApiError } from "../api/client";
import { formatBytes } from "../api/media";
import { oidcApi, type LinkedIdentity } from "../api/oidc";
import { disableWebPush, enableWebPush, isPushEnabled, pushSupported } from "../api/push";
import { usersApi, type HandleChangeRequest } from "../api/users";
import { useNativeApp } from "../composables/useNativeApp";
import { useTheme, type Theme } from "../composables/useTheme";
import { useBlocksStore } from "../stores/blocks";
import { useConfigStore } from "../stores/config";
import { useSessionStore, type SelfUser } from "../stores/session";
import { slugifyHandle } from "../utils/handle";
import BaseButton from "../components/BaseButton.vue";
import BaseInput from "../components/BaseInput.vue";
import SignedInDevices from "../components/SignedInDevices.vue";

const session = useSessionStore();
const configStore = useConfigStore();
const router = useRouter();
const route = useRoute();
const blocks = useBlocksStore();
// Shared with the shell's banner: one fetch, and a dismissal there can't leave
// this card disagreeing about whether there's an app.
const { release: appRelease, load: loadNativeApp } = useNativeApp();

function fmtDate(iso: string): string {
  return new Date(iso).toLocaleDateString();
}

// --- Appearance ----------------------------------------------------------
// Two options, because two is what the web has: the theme is a `data-theme`
// attribute set by an inline script before paint. The phone offers a third,
// "System default", which needs a stored "no preference" state this client
// doesn't have — a separate change, not something to fake here.
const THEMES: { value: Theme; label: string }[] = [
  { value: "dark", label: "Dark" },
  { value: "light", label: "Light" },
];
const { theme, setTheme } = useTheme();

// --- Notifications -------------------------------------------------------
const digest = ref(session.user?.email_digest_enabled ?? true);
const savingDigest = ref(false);
const digestError = ref("");

async function setDigest(value: boolean) {
  const previous = digest.value;
  digest.value = value; // optimistic: a checkbox that lags feels broken
  savingDigest.value = true;
  digestError.value = "";
  try {
    const res = await api.patch<SelfUser>("/api/users/me", { email_digest_enabled: value });
    session.user = res.data;
    digest.value = res.data.email_digest_enabled;
  } catch {
    digest.value = previous;
    digestError.value = "Couldn’t save that. Try again.";
  } finally {
    savingDigest.value = false;
  }
}

// --- Push ----------------------------------------------------------------
// The ACCOUNT preference. `PATCH /api/users/me` has always accepted it and the
// send path has always honoured it (notifications/push.py filters recipients on
// it before looking up any subscription) — nothing in the web ever wrote it, so
// it was settable only by never touching it.
const pushPref = ref(session.user?.web_push_enabled ?? true);
const savingPush = ref(false);
const pushError = ref("");

// THIS browser's subscription: the permission prompt and the endpoint. A
// separate question from the one above, and the reason the prompt fires from a
// click here rather than on load — a permission dialog nobody asked for is one
// people refuse by reflex.
const pushAvailable = ref(pushSupported());
const browserPushOn = ref(false);
const togglingBrowser = ref(false);

const browserPushLabel = computed(() => {
  if (!pushAvailable.value) return "not supported";
  return browserPushOn.value ? "receiving" : "not receiving";
});

async function setPushPref(value: boolean) {
  const previous = pushPref.value;
  pushPref.value = value; // optimistic, as the digest is
  savingPush.value = true;
  pushError.value = "";
  try {
    const res = await api.patch<SelfUser>("/api/users/me", { web_push_enabled: value });
    session.user = res.data;
    pushPref.value = res.data.web_push_enabled;
  } catch {
    pushPref.value = previous;
    pushError.value = "Couldn’t save that. Try again.";
  } finally {
    savingPush.value = false;
  }
}

async function toggleBrowserPush() {
  togglingBrowser.value = true;
  pushError.value = "";
  try {
    if (browserPushOn.value) {
      await disableWebPush();
      browserPushOn.value = false;
    } else {
      // Returns false when the member refuses the permission prompt, which is
      // an answer rather than a failure — the label just stays as it was.
      browserPushOn.value = await enableWebPush();
    }
  } catch {
    pushError.value = "Couldn’t change this browser's subscription.";
  } finally {
    togglingBrowser.value = false;
  }
}

// --- Blocked members -----------------------------------------------------
const blockedMembers = computed(() => blocks.members);
const unblocking = ref<string | null>(null);
const blockError = ref<string | null>(null);

async function unblockMember(userId: string) {
  unblocking.value = userId;
  blockError.value = null;
  try {
    await blocks.unblock(userId);
  } catch {
    blockError.value = "Couldn't unblock that member. Try again.";
  } finally {
    unblocking.value = null;
  }
}

// --- Connected accounts (external OIDC identities) ------------------------
const linkedIdentities = ref<LinkedIdentity[]>([]);
const allProviders = ref<{ slug: string; label: string }[]>([]);
const hasPassword = ref(true);
const linksError = ref("");
const unlinkBusy = ref<string | null>(null);
const linkedJustNow = ref(false);

// Safe to unlink as long as a login method remains (a password, or another link).
const canUnlink = computed(() => hasPassword.value || linkedIdentities.value.length > 1);
const connectable = computed(() =>
  allProviders.value.filter((p) => !linkedIdentities.value.some((l) => l.provider === p.slug)),
);

async function loadLinks() {
  try {
    const [linksRes, cfg] = await Promise.all([oidcApi.links(), configStore.ensure()]);
    linkedIdentities.value = linksRes.data.items;
    hasPassword.value = linksRes.data.has_password;
    allProviders.value = cfg?.providers ?? [];
  } catch {
    // Non-fatal: the card just won't populate.
  }
}

async function unlinkAccount(l: LinkedIdentity) {
  if (!window.confirm(`Remove the ${l.label} connection?`)) return;
  unlinkBusy.value = l.provider;
  linksError.value = "";
  try {
    await oidcApi.unlink(l.provider);
    await loadLinks();
  } catch (e) {
    const code =
      e instanceof ApiError && e.body && typeof e.body === "object" && "error" in e.body
        ? String((e.body as { error: unknown }).error)
        : "";
    linksError.value =
      code === "last_login_method"
        ? "Set a password first — this is your only way to sign in."
        : "Couldn't remove the connection. Try again.";
  } finally {
    unlinkBusy.value = null;
  }
}

// --- Handle change (request → admin approval) ----------------------------
const pendingRequest = ref<HandleChangeRequest | null>(null);
const showHandleForm = ref(false);
const newHandle = ref("");
const handleNote = ref("");
const handleError = ref("");
const handleBusy = ref(false);

function openHandleForm() {
  newHandle.value = session.user?.handle ?? "";
  handleNote.value = "";
  handleError.value = "";
  showHandleForm.value = true;
}

function onNewHandle(v: string) {
  newHandle.value = slugifyHandle(v);
  handleError.value = "";
}

async function submitHandle() {
  if (handleBusy.value || !newHandle.value) return;
  if (newHandle.value === session.user?.handle) {
    handleError.value = "That's already your handle.";
    return;
  }
  handleBusy.value = true;
  handleError.value = "";
  try {
    const res = await usersApi.requestHandle(newHandle.value, handleNote.value.trim() || undefined);
    pendingRequest.value = res.data;
    showHandleForm.value = false;
  } catch (e) {
    const code =
      e instanceof ApiError && e.body && typeof e.body === "object" && "error" in e.body
        ? String((e.body as { error: unknown }).error)
        : "";
    if (code === "handle_taken") handleError.value = `@${newHandle.value} is already taken.`;
    else if (code === "invalid_handle") handleError.value = "2–20 characters: letters, numbers, - or _.";
    else if (code === "handle_unchanged") handleError.value = "That's already your handle.";
    else handleError.value = "Couldn't submit. Try again.";
  } finally {
    handleBusy.value = false;
  }
}

async function cancelHandle() {
  if (handleBusy.value) return;
  handleBusy.value = true;
  try {
    await usersApi.cancelHandleRequest();
    pendingRequest.value = null;
  } catch {
    // Leave the pending state as-is on failure.
  } finally {
    handleBusy.value = false;
  }
}

async function onLogout() {
  await session.logout();
  router.push("/login");
}

onMounted(async () => {
  // Idempotent — the shell's banner has usually asked already. Called anyway so
  // this card doesn't depend on another component having been mounted first.
  void loadNativeApp();
  void blocks.ensureLoaded();
  // Asks the browser what it already has. Reads permission + the existing
  // subscription only; it never prompts, so landing on Settings cannot pop a
  // permission dialog nobody asked for.
  if (pushAvailable.value) browserPushOn.value = await isPushEnabled();
  // The OIDC link round-trip comes back HERE now, because this is where the
  // connected-accounts card lives — auth/oidc.py redirects to /settings.
  linkedJustNow.value = route.query.linked === "1";
  const le = String(route.query.link_error ?? "");
  if (le) {
    linksError.value =
      le === "already_linked_elsewhere"
        ? "That account is already connected to a different member."
        : "Couldn't connect that account. Try again.";
  }
  await loadLinks();
  try {
    const res = await usersApi.handleRequest();
    pendingRequest.value = res.data.request;
  } catch {
    // Non-fatal: the request card just won't show a pending state.
  }
});
</script>
