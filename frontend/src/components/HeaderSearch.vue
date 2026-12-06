<template>
  <button
    type="button"
    class="text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-1"
    aria-label="Search"
    title="Search (Ctrl+K)"
    @click="show"
  >
    <Search :size="18" />
  </button>
</template>

<script setup lang="ts">
// Just the trigger now. The expanding field, the results dropdown and its
// dismissal all moved into SearchModal: a 280px column in the corner could show
// a name and a fragment, which is enough to recognise something you already
// knew was there and not enough to choose between five things you didn't.
//
// The palette itself is mounted once by the shell — see useSearchModal for why
// this component must not own it.
import { Search } from "lucide-vue-next";
import { useSearchModal } from "../composables/useSearchModal";

const { show } = useSearchModal();
</script>
