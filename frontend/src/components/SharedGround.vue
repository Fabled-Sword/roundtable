<template>
  <section class="mt-4 bg-iron border border-pewter rounded-lg p-5">
    <h2 class="font-display text-lg text-parchment mb-3">Where you overlap</h2>

    <p v-if="loading" class="text-ash text-sm">Loading…</p>
    <p v-else-if="error" class="text-ash text-sm" role="alert">Couldn’t load shared channels.</p>
    <!-- Said plainly rather than hidden. Sharing nothing with somebody is
         ordinary in a community with private spaces, and a section that
         vanishes on the empty case reads as a loading bug — the reader can't
         tell "nowhere" from "not finished yet". -->
    <p v-else-if="!rooms.length" class="text-ash text-sm">
      You’re not in any of the same channels.
    </p>

    <template v-else>
      <ul class="flex flex-wrap gap-2">
        <li v-for="room in rooms" :key="room.id">
          <router-link
            :to="`/rooms/${room.id}`"
            class="inline-flex items-baseline gap-1.5 rounded-full border border-pewter bg-obsidian px-3 py-1 text-sm text-parchment hover:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <span class="text-ash" aria-hidden="true">#</span>
            <span>{{ room.name || "Untitled" }}</span>
            <!-- The space, where there is one: several spaces will each have a
                 `general`, and "# general" alone doesn't say which community
                 the two of you are in together. -->
            <span v-if="room.group" class="text-ash text-xs">{{ room.group.name }}</span>
          </router-link>
        </li>
      </ul>
      <!-- The server caps the list and returns the true total, so this stays
           honest for somebody you share thirty channels with. -->
      <p v-if="more > 0" class="mt-3 text-ash text-xs">
        and {{ more }} more shared {{ more === 1 ? "channel" : "channels" }}
      </p>
    </template>
  </section>
</template>

<script setup lang="ts">
// The middle question a member profile answers: not who they are, and not what
// you do about them, but where the two of you already overlap — the thing that
// turns a stranger's page into somebody you have context for.
import { computed, ref, watch } from "vue";
import { usersApi, type SharedRoom } from "../api/users";

const props = defineProps<{ userId: string | null | undefined }>();

const rooms = ref<SharedRoom[]>([]);
const total = ref(0);
const loading = ref(false);
const error = ref(false);

const more = computed(() => Math.max(0, total.value - rooms.value.length));

async function load(id: string) {
  loading.value = true;
  error.value = false;
  rooms.value = [];
  total.value = 0;
  try {
    const res = await usersApi.sharedRooms(id);
    rooms.value = res.data.items;
    total.value = res.data.total;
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
