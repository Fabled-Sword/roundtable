<template>
  <div class="page-container page-container--wide">
    <router-link to="/" class="text-vellum text-xs hover:text-parchment">← Back to feed</router-link>
    <p v-if="loading" class="text-ash text-sm mt-4">Loading…</p>
    <p v-else-if="!post" class="text-ash text-sm mt-4" role="alert">Post not found.</p>
    <div v-else class="mt-4">
      <template v-if="post.promotion">
        <PromotedCard :post="post" detail />
        <PostReplies :post="post" />
      </template>
      <PostCard
        v-else
        :post="post"
        show-group
        :can-highlight="session.can('moderate_content')"
        @removed="onRemoved"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { postsApi, type Post } from "../api/posts";
import PromotedCard from "../components/PromotedCard.vue";
import PostReplies from "../components/PostReplies.vue";
import PostCard from "../components/PostCard.vue";
import { useSessionStore } from "../stores/session";

const route = useRoute();
const router = useRouter();
const session = useSessionStore();
const post = ref<Post | null>(null);
const loading = ref(true);

function onRemoved() {
  // The post is gone — return to the feed rather than show an empty detail page.
  router.push("/");
}

onMounted(async () => {
  try {
    const res = await postsApi.get(String(route.params.id));
    post.value = res.data;
  } catch {
    post.value = null;
  } finally {
    loading.value = false;
  }
});
</script>
