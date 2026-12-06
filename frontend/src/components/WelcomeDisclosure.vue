<template>
  <article v-if="disclosure" class="space-y-6">
    <header class="space-y-2">
      <h1 class="font-display text-2xl text-parchment">{{ disclosure.title }}</h1>
      <p class="text-ash text-sm">{{ disclosure.lede }}</p>
    </header>

    <!-- The operator's own words, and the only part of this page they write.
         Rendered as plain text, never as markup: it is an admin-supplied string
         and this is the one page whose credibility rests on nothing on it being
         able to say something the code does not do.

         It sits after the thesis section for the same reason it always did, so
         it is placed by key rather than by position — see the loop below. -->
    <template v-for="section in disclosure.sections" :key="section.key">
      <!-- One renderer for every section. A section added server-side needs no
           change here, which is the only way one text stays true of two
           clients at once. -->
      <section :class="section.tone === 'thesis' ? THESIS_CARD : 'space-y-3'">
        <h2 class="font-display text-lg text-parchment">{{ section.heading }}</h2>

        <p
          v-for="(para, i) in section.paragraphs"
          :key="i"
          :class="section.tone === 'thesis' ? 'text-vellum text-sm mt-1' : 'text-ash text-sm'"
        >
          {{ para }}
        </p>

        <ul v-if="section.items.length" class="space-y-3">
          <!-- All-Tailwind borders on the caveat cards rather than the
               `border-hairline` helper the others use: that helper sets
               border-width itself, so pairing it with border-l-2 would leave
               which of the two wins to stylesheet order. -->
          <li
            v-for="item in section.items"
            :key="item.title"
            :class="section.tone === 'caveat' ? CAVEAT_CARD : PLAIN_CARD"
          >
            <h3 class="text-parchment text-sm font-medium">{{ item.title }}</h3>
            <p class="text-vellum text-sm mt-1">{{ item.body }}</p>
          </li>
        </ul>
      </section>

      <p
        v-if="section.key === INTRO_AFTER && intro"
        class="rounded-lg border-hairline bg-iron p-4 text-vellum text-sm whitespace-pre-wrap break-words"
      >
        {{ intro }}
      </p>
    </template>

    <div v-if="dismissible" class="flex justify-end pt-1">
      <BaseButton type="button" @click="emit('dismiss')">Got it</BaseButton>
    </div>
    <p v-else class="text-ash text-xs">{{ disclosure.footer }}</p>
  </article>
</template>

<script setup lang="ts">
/**
 * The disclosure, RENDERED here and written server-side.
 *
 * The copy is the server's (`content/welcome.py`, beside WELCOME_VERSION), not
 * this file's: the Android app shows the same disclosure, and two hand-written
 * copies would be two sets of claims about what the code does, free to drift.
 * A drifted privacy claim is the precise failure this page exists to prevent.
 *
 * What is left here is presentation, and only presentation. Every string on
 * screen comes from the server and is rendered as TEXT, never as markup — which
 * is what lets the operator's `intro` go through the same path without becoming
 * a hole an admin-supplied string could claim something through.
 *
 * The server sends `tone` — what a section IS — not classes. Python deciding
 * this component's borders would be the same coupling in the other direction.
 */
import BaseButton from "./BaseButton.vue";
import type { Disclosure } from "../api/welcome";

defineProps<{
  disclosure: Disclosure | null;
  intro: string | null;
  /** Whether to offer "Got it". True for the first-run screen; false on the
   *  permanent page, which is a reference and has nothing to dismiss. */
  dismissible?: boolean;
}>();
const emit = defineEmits<{ (e: "dismiss"): void }>();

// The operator's note goes under the thesis and above the specifics — keyed
// rather than indexed so reordering the sections server-side cannot silently
// move it somewhere it reads as a caption for the wrong thing.
const INTRO_AFTER = "why";

const THESIS_CARD = "rounded-lg border border-l-2 border-pewter border-l-accent bg-iron p-4";
const CAVEAT_CARD = "rounded-lg border border-l-2 border-pewter border-l-warning bg-iron p-4";
const PLAIN_CARD = "rounded-lg border-hairline bg-iron p-4";
</script>
