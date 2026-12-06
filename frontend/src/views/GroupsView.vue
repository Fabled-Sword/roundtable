<template>
  <div class="page-container space-y-5">
    <h1 class="font-display text-2xl text-accent">Groups</h1>

    <!-- Hidden entirely when the instance disallows it, rather than offered and
         then 403'd. In the shell's chrome band because it is what
         this screen offers to do — see ShellContextTools. -->
    <ShellContextTools v-if="!creating && canCreate">
      <BaseButton variant="ghost" @click="creating = true">New group</BaseButton>
    </ShellContextTools>

    <p class="text-ash text-sm -mt-2">
      Gather a slice of the community into its own space — its own feed, chat, events
      and polls. You choose who can find it and who can join.
    </p>

    <!-- Create form -->
    <form
      v-if="creating"
      class="bg-iron border border-pewter rounded-lg p-4 space-y-3"
      @submit.prevent="submitCreate"
    >
      <BaseInput
        v-model="form.name"
        label="Name"
        :error="formError || undefined"
        required
        @input="findSimilar"
      />
      <div>
        <label for="group-description" class="block text-vellum text-xs uppercase tracking-wide mb-1">
          Description
        </label>
        <textarea
          id="group-description"
          v-model="form.description"
          rows="2"
          maxlength="500"
          required
          placeholder="What's this group for?"
          class="w-full px-3 py-2 rounded-md bg-obsidian border border-pewter text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          @input="findSimilar"
        ></textarea>
        <p class="text-ash text-xs mt-1">
          This is what people read to decide whether to join{{ needsReview ? ", and what a moderator compares against groups that already exist" : "" }}.
        </p>
      </div>

      <!-- Offered HERE, not only in settings afterwards:
           this is the one moment somebody is thinking about what the space is.
           Optional, though — a picture is not a toll gate on making a space. -->
      <div>
        <span class="block text-vellum text-xs uppercase tracking-wide mb-1">Picture</span>
        <div class="flex items-center gap-3">
          <span
            class="w-12 h-12 shrink-0 rounded-lg overflow-hidden bg-obsidian border border-pewter grid place-items-center"
          >
            <img v-if="picturePreview" :src="picturePreview" alt="" class="w-full h-full object-cover" />
            <!-- The same monogram the rail falls back to, so what you see here
                 is what a space with no picture actually looks like. -->
            <span v-else class="text-ash text-lg font-display">{{ monogram }}</span>
          </span>
          <div class="flex items-center gap-3">
            <button
              type="button"
              class="text-vellum text-xs hover:text-parchment underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
              @click="pictureInput?.click()"
            >
              {{ picturePreview ? "Change picture" : "Add a picture" }}
            </button>
            <button
              v-if="picturePreview"
              type="button"
              class="text-ash text-xs hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
              @click="clearPicture"
            >
              Remove
            </button>
          </div>
          <input ref="pictureInput" type="file" accept="image/*" class="hidden" @change="onPicturePicked" />
        </div>
        <p class="text-ash text-xs mt-1">
          Optional. It's how the space introduces itself in everyone's sidebar — you can add or
          change it later.
        </p>
      </div>

      <!-- Caught here rather than in review: someone who sees the group they
           wanted already exists usually joins it, and nobody spends a round
           trip on a proposal that was never needed. -->
      <div v-if="similar.length" class="rounded-md border border-secondary/40 bg-secondary/5 p-3 space-y-2">
        <p class="text-parchment text-xs">
          {{ similar.length === 1 ? "This one already exists" : "These already exist" }} — is yours different?
        </p>
        <ul class="space-y-1.5">
          <li v-for="s in similar" :key="s.id" class="text-sm">
            <router-link
              :to="`/groups/${s.id}`"
              class="text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
            >{{ s.name }}</router-link>
            <span v-if="s.description" class="text-ash"> — {{ s.description }}</span>
          </li>
        </ul>
      </div>
      <!-- Two questions, not one: "can people find it" and "can they join it"
           are separate, so "listed, but ask me first" can be said. -->
      <fieldset class="space-y-1.5">
        <legend class="text-vellum text-xs uppercase tracking-wide mb-1">Who can find it</legend>
        <label class="flex items-start gap-2 text-sm text-parchment">
          <input v-model="form.visibility" type="radio" value="public" class="mt-1 accent-accent" />
          <span><span class="font-medium">Listed</span>
            <span class="text-ash">— shows up here for everyone.</span></span>
        </label>
        <label class="flex items-start gap-2 text-sm text-parchment">
          <input v-model="form.visibility" type="radio" value="private" class="mt-1 accent-accent" />
          <span><span class="font-medium">Hidden</span>
            <span class="text-ash">— only members and people you invite see it.</span></span>
        </label>
      </fieldset>
      <fieldset class="space-y-1.5">
        <legend class="text-vellum text-xs uppercase tracking-wide mb-1">Who can join</legend>
        <label class="flex items-start gap-2 text-sm text-parchment">
          <input v-model="form.joinPolicy" type="radio" value="open" class="mt-1 accent-accent" />
          <span><span class="font-medium">Anyone</span>
            <span class="text-ash">— they join straight away, no asking.</span></span>
        </label>
        <label class="flex items-start gap-2 text-sm text-parchment">
          <input v-model="form.joinPolicy" type="radio" value="request" class="mt-1 accent-accent" />
          <span><span class="font-medium">Anyone who asks</span>
            <span class="text-ash">— you approve each request.</span></span>
        </label>
        <label class="flex items-start gap-2 text-sm text-parchment">
          <input v-model="form.joinPolicy" type="radio" value="invite" class="mt-1 accent-accent" />
          <span><span class="font-medium">Only who you invite</span>
            <span class="text-ash">— and they still choose whether to accept.</span></span>
        </label>
      </fieldset>
      <p class="text-ash text-xs">
        Members see this group's posts in their main feed by default, and each can
        mute that. A group reaches its members — nobody else.
      </p>
      <p v-if="needsReview" class="text-ash text-xs">
        A moderator reviews new groups before they go live — mainly to keep the
        community from splitting across several spaces for the same thing.
      </p>
      <div class="flex gap-2">
        <BaseButton type="submit" :disabled="busy || !form.name.trim() || !form.description.trim()">
          {{ busy ? "Creating…" : needsReview ? "Submit for review" : "Create group" }}
        </BaseButton>
        <BaseButton type="button" variant="ghost" @click="creating = false">Cancel</BaseButton>
      </div>
    </form>

    <!-- The group exists; only its picture didn't make it. Said here rather than
         in the form's error slot, which would read as "creation failed". -->
    <p
      v-if="pictureError"
      class="rounded-md border border-warning/40 bg-warning/5 px-3 py-2 text-warning-fg text-xs"
      role="status"
    >
      {{ pictureError }}
    </p>

    <!-- Unanswered offers. Being invited is not being added — nothing has
         reached this person yet, and nothing will until they say yes. -->
    <section v-if="invitations.length" aria-labelledby="invites-heading" class="space-y-2">
      <h2 id="invites-heading" class="text-parchment font-display text-sm flex items-center gap-1.5">
        <MailOpen :size="14" class="text-accent" /> You've been invited
      </h2>
      <div
        v-for="inv in invitations"
        :key="inv.id"
        class="bg-iron border border-accent/40 rounded-lg p-4 flex items-start gap-3"
      >
        <div class="min-w-0 flex-1">
          <h3 class="text-parchment font-medium truncate">{{ inv.group.name }}</h3>
          <p v-if="inv.invited_by" class="text-ash text-xs mt-0.5">
            from {{ inv.invited_by.display_name }} ·
            {{ inv.group.member_count }} {{ inv.group.member_count === 1 ? "member" : "members" }}
          </p>
          <p v-if="inv.group.description" class="text-vellum text-sm mt-1">{{ inv.group.description }}</p>
          <p v-if="inv.message" class="text-vellum text-sm mt-1 italic">“{{ inv.message }}”</p>
        </div>
        <div class="flex gap-2 shrink-0">
          <BaseButton :disabled="answeringId === inv.id" @click="answer(inv, true)">Accept</BaseButton>
          <BaseButton variant="ghost" :disabled="answeringId === inv.id" @click="answer(inv, false)">
            Decline
          </BaseButton>
        </div>
      </div>
    </section>

    <p v-if="loading" class="text-ash text-sm">Loading…</p>
    <p v-else-if="error" class="text-error text-sm" role="alert">Couldn’t load groups. Try again.</p>
    <p v-else-if="groups.length === 0" class="text-ash text-sm">No groups yet — create the first one.</p>

    <ul v-else class="space-y-2">
      <li v-for="g in groups" :key="g.id">
        <div class="bg-iron border-hairline rounded-lg p-4 flex items-center gap-3">
          <router-link :to="`/groups/${g.id}`" class="min-w-0 flex-1 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded">
            <div class="flex items-center gap-2">
              <h2 class="text-parchment font-medium truncate">{{ g.name }}</h2>
              <span
                class="text-[10px] uppercase tracking-wide rounded-full px-1.5 py-0.5"
                :class="g.visibility === 'public' ? 'bg-slate text-vellum' : 'bg-accent/15 text-accent-fg'"
              >{{ g.visibility === "public" ? "listed" : "hidden" }}</span>
              <!-- Only its creator ever sees a non-active group, so this row
                   is telling them what became of their proposal. -->
              <span
                v-if="g.status !== 'active'"
                class="text-[10px] uppercase tracking-wide rounded-full px-1.5 py-0.5"
                :class="g.status === 'pending' ? 'bg-secondary/15 text-secondary-fg' : 'bg-error/15 text-error-fg'"
              >{{ g.status === "pending" ? "awaiting review" : "not approved" }}</span>
            </div>
            <p v-if="g.description" class="text-ash text-sm mt-0.5 truncate">{{ g.description }}</p>
            <p v-if="g.status === 'rejected' && g.rejection_reason" class="text-error text-xs mt-0.5">
              {{ g.rejection_reason }}
            </p>
            <p v-else class="text-ash text-xs mt-0.5">{{ g.member_count }} {{ g.member_count === 1 ? "member" : "members" }}</p>
          </router-link>
          <!-- What the button says follows join_policy, not visibility: a group
               can be listed and still want to be asked first. -->
          <BaseButton
            v-if="!g.is_member && g.join_policy !== 'invite' && g.status === 'active'"
            variant="ghost"
            :disabled="joiningId === g.id"
            @click="join(g)"
          >
            {{ joinLabel(g) }}
          </BaseButton>
          <span v-else-if="g.is_member" class="text-ash text-xs shrink-0">{{ g.role === "owner" ? "Owner" : "Member" }}</span>
          <span v-else-if="g.status === 'active'" class="text-ash text-xs shrink-0">Invite only</span>
        </div>
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import { MailOpen } from "lucide-vue-next";
import {
  groupsApi,
  type Group,
  type GroupInvitation,
  type JoinPolicy,
  type SimilarGroup,
} from "../api/groups";
import { ApiError } from "../api/client";
import BaseButton from "../components/BaseButton.vue";
import BaseInput from "../components/BaseInput.vue";
import ShellContextTools from "../components/ShellContextTools.vue";
import { useConfigStore } from "../stores/config";
import { useSessionStore } from "../stores/session";

const router = useRouter();
const session = useSessionStore();
const groups = ref<Group[]>([]);
const loading = ref(true);
const error = ref(false);

const creating = ref(false);
const busy = ref(false);
const formError = ref("");
const form = reactive({
  name: "",
  description: "",
  visibility: "public" as "public" | "private",
  joinPolicy: "open" as JoinPolicy,
});

// The picture is chosen BEFORE the group exists, and the upload endpoint needs
// an id — so it is held here and sent once the group has been created. Kept as
// the File rather than as bytes so nothing is read until it is actually wanted.
const pictureInput = ref<HTMLInputElement | null>(null);
// Reported separately from formError: the group DID get created, so this is a
// note about what is missing, not a failure of the thing they asked for.
const pictureError = ref("");
const pictureFile = ref<File | null>(null);
const picturePreview = ref<string | null>(null);

// What a space with no picture shows, here and in the rail — so the preview is
// honest about the default rather than showing an empty box.
const monogram = computed(() => form.name.trim().charAt(0).toUpperCase() || "?");

function onPicturePicked(e: Event) {
  const input = e.target as HTMLInputElement;
  const file = input.files?.[0];
  // Cleared so picking the SAME file again still fires a change event.
  input.value = "";
  if (!file) return;
  clearPicture();
  pictureFile.value = file;
  picturePreview.value = URL.createObjectURL(file);
}

function clearPicture() {
  // An object URL pins the file in memory until it is revoked, and this form
  // can be opened, filled and abandoned any number of times per session.
  if (picturePreview.value) URL.revokeObjectURL(picturePreview.value);
  picturePreview.value = null;
  pictureFile.value = null;
}

onBeforeUnmount(clearPicture);

const joiningId = ref<string | null>(null);
const invitations = ref<GroupInvitation[]>([]);
const answeringId = ref<string | null>(null);
const similar = ref<SimilarGroup[]>([]);
const config = useConfigStore();

// Reviewers and admins aren't proposing, they're deciding — the queue copy
// would be wrong for them. Mirrors the server's `privileged` check.
const canSkipReview = computed(
  () => session.user?.is_admin === true || session.can("approve_groups"),
);
const groupCreation = computed(() => config.config?.group_creation ?? "approval");
const canCreate = computed(() => groupCreation.value !== "off" || canSkipReview.value);
const needsReview = computed(() => groupCreation.value === "approval" && !canSkipReview.value);

// Debounced so a duplicate check doesn't fire per keystroke; long enough to
// land on a finished word, short enough to feel like part of typing.
let similarTimer: ReturnType<typeof setTimeout> | undefined;
function findSimilar() {
  if (similarTimer) clearTimeout(similarTimer);
  const name = form.name.trim();
  if (name.length < 2) {
    similar.value = [];
    return;
  }
  similarTimer = setTimeout(async () => {
    try {
      const res = await groupsApi.similar(name, form.description.trim() || undefined);
      similar.value = res.data.items;
    } catch {
      // A failed hint is not worth an error — the review queue still catches it.
      similar.value = [];
    }
  }, 400);
}

function joinLabel(g: Group): string {
  if (joiningId.value === g.id) return g.join_policy === "request" ? "Asking…" : "Joining…";
  return g.join_policy === "request" ? "Ask to join" : "Join";
}

async function load() {
  loading.value = true;
  error.value = false;
  try {
    // Invitations ride along with the list — this is where you'd come looking
    // for a group, so it's where an unanswered offer should be waiting.
    const [list, invites] = await Promise.all([groupsApi.list(), groupsApi.invitations()]);
    groups.value = list.data.items;
    invitations.value = invites.data.items;
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}

async function answer(inv: GroupInvitation, accept: boolean) {
  answeringId.value = inv.id;
  try {
    await groupsApi.answerInvitation(inv.id, accept);
    invitations.value = invitations.value.filter((i) => i.id !== inv.id);
    if (accept) router.push(`/groups/${inv.group.id}`);
    else await load();
  } catch {
    answeringId.value = null;
  }
}

async function submitCreate() {
  if (busy.value || !form.name.trim()) return;
  busy.value = true;
  formError.value = "";
  pictureError.value = "";
  try {
    const res = await groupsApi.create({
      name: form.name.trim(),
      description: form.description.trim() || undefined,
      visibility: form.visibility,
      join_policy: form.joinPolicy,
    });
    // Second step, and deliberately not allowed to fail the first. The group is
    // already made by the time this runs, so a rejected image must not read as
    // "creation failed" and send someone back to fill the form in again — they
    // would end up with two spaces. Say what actually happened instead.
    if (pictureFile.value) {
      try {
        await groupsApi.uploadAvatar(res.data.id, pictureFile.value);
      } catch {
        pictureError.value = "The group was created, but its picture didn't upload. You can add one from the group's page.";
      }
      clearPicture();
    }
    // A pending group has nothing to show yet — going to its page would be a
    // near-empty room. Stay here, where the "waiting on review" row explains it.
    // A failed picture holds you here too, for the same reason: the notice is
    // the only place that news exists, and navigating away discards it.
    if (res.data.status === "pending" || pictureError.value) {
      creating.value = false;
      similar.value = [];
      form.name = "";
      form.description = "";
      await load();
    } else {
      router.push(`/groups/${res.data.id}`);
    }
  } catch (e) {
    const code = e instanceof ApiError ? (e.body as { error?: string } | null)?.error : undefined;
    formError.value =
      code === "description_required"
        ? "Add a description — it's what people read to decide whether to join."
        : code === "group_creation_disabled"
          ? "This community doesn't allow member-created groups."
          : "Couldn’t create the group. Try again.";
  } finally {
    busy.value = false;
  }
}

async function join(g: Group) {
  joiningId.value = g.id;
  try {
    await groupsApi.join(g.id);
    router.push(`/groups/${g.id}`);
  } catch {
    joiningId.value = null;
  }
}

onMounted(load);
</script>
