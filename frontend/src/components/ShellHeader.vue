<template>
  <!-- `defer` for the same reason ShellContextTools needs it: the target lives
       in the shell, which mounts this view — a router-view child — before it
       reaches its own later siblings. Vue 3.5 resolves a deferred target after
       the current render tick. -->
  <Teleport v-if="isWide" defer to="#shell-header-wide">
    <div class="flex items-center gap-2.5 min-w-0">
      <slot />
    </div>
  </Teleport>
  <!-- Below xl the band's left is already spoken for — the drawer handle and
       the community's name — so the view keeps its identity on the page rather
       than fighting for room in a bar that is full. -->
  <header v-else class="px-4 py-3 min-h-14 border-b-hairline flex items-center gap-2.5">
    <slot />
  </header>
</template>

<script setup lang="ts">
// A view's identity — where you ARE — in the content column's chrome band,
// opposite ShellContextTools, which carries what you can DO.
//
// The split is the one the band itself draws: name on the left, verbs on the
// right, a seam between. Keeping them in separate components rather than one
// slot pair is deliberate: a view very often has one and not the other, and a
// view with no identity to give should not have to render an empty header to
// get its search box.
//
// Only ONE target, unlike ShellContextTools' two. Below xl there is no header
// slot to teleport into, because that bar already holds the drawer handle and
// the community name; the view draws its own band on the page instead, as it
// does at every width.
import { useIsWide } from "../composables/useMediaQuery";

const isWide = useIsWide();
</script>
