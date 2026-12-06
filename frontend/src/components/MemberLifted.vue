<template>
  <section class="mt-4 bg-iron border border-pewter rounded-lg p-5">
    <h2 class="font-display text-lg text-parchment mb-3">What the community kept</h2>

    <p v-if="loading" class="text-ash text-sm">Loading…</p>
    <p v-else-if="error" class="text-ash text-sm" role="alert">Couldn’t load this.</p>

    <!-- The empty case is ORDINARY and has to read that way. Plenty of members
         talk every day in channels nobody promotes, and this section is silent
         for all of them — that is a true fact about what has been lifted, not a
         verdict on the person. So it names what the section is rather than
         reporting a count of zero, which would read as a scoreboard. -->
    <p v-else-if="!posts.length" class="text-ash text-sm">
      {{ emptyLine }}
    </p>

    <template v-else>
      <p class="text-ash text-xs mb-3">
        Conversations {{ isSelf ? "you were" : "they were" }} part of that somebody lifted into
        the stream.
      </p>
      <ul class="space-y-3">
        <li v-for="post in posts" :key="post.id">
          <!-- The same card the stream draws. A promoted conversation should
               not look like a different kind of thing because of where you
               happened to open it. -->
          <PostCard :post="post" show-group compact />
        </li>
      </ul>
    </template>
  </section>
</template>

<script setup lang="ts">
/**
 * What the community kept of what somebody said.
 *
 * The profile is the browsable home for what someone has shared. A post used
 * to be something you AUTHORED; now it exists only as
 * a promotion of a stretch of conversation — something done TO you, usually by
 * somebody else.
 *
 * So the heading does the work the data cannot. "What the community kept" is
 * passive on purpose: it credits the lifting to the people who did it while
 * still being about this member. "What Ana pebbled" would have been a claim
 * nothing in the database supports.
 */
import { computed, ref, watch } from "vue";
import { usersApi } from "../api/users";
import type { Post } from "../api/posts";
import PostCard from "./PostCard.vue";

const props = defineProps<{ userId: string | null | undefined; isSelf?: boolean }>();

const posts = ref<Post[]>([]);
const loading = ref(false);
const error = ref(false);

const emptyLine = computed(() =>
  props.isSelf
    ? "Nothing of yours has been lifted into the stream yet. It happens when somebody promotes a conversation you were part of."
    : "None of their conversations have been lifted into the stream yet.",
);

async function load(id: string) {
  loading.value = true;
  error.value = false;
  posts.value = [];
  try {
    const res = await usersApi.lifted(id);
    posts.value = res.data.items;
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}

watch(
  () => props.userId,
  (id) => {
    if (id) load(id);
  },
  { immediate: true },
);
</script>
