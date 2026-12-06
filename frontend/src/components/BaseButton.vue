<template>
  <component
    :is="href ? 'a' : 'button'"
    :href="href"
    :type="href ? undefined : type"
    :disabled="href ? undefined : disabled"
    :class="[
      'px-4 py-2 rounded-md font-body text-xs font-medium text-oncolor transition-opacity',
      'focus:outline-none focus-visible:ring-2 focus-visible:ring-accent',
      'disabled:opacity-50 disabled:cursor-not-allowed',
      variantClass,
    ]"
  >
    <slot />
  </component>
</template>

<script setup lang="ts">
// Renders an <a> when given an href, a <button> otherwise.
//
// Three views had hand-rolled the secondary style onto anchors — the SSO
// buttons on Login and Register, the "Connect <provider>" links on the profile
// — because this component only ever emitted a <button> and an OIDC start URL
// has to be a real navigation, not a click handler. Three copies of one class
// string is a drift waiting to happen; one had already grown a `block w-full`
// the others hadn't.
//
// This note lives here rather than above the template's root on purpose. A
// comment before the root element makes the component MULTI-ROOT, and Vue
// cannot auto-inherit fallthrough attributes onto a fragment — so `class` from
// the call site is silently dropped, which is precisely what the SSO buttons
// need for their `block w-full text-center`. Caught by the unit suite the first
// time it ran.
import { computed } from "vue";

const props = withDefaults(
  defineProps<{
    variant?: "primary" | "secondary" | "ghost" | "destructive";
    type?: "button" | "submit";
    disabled?: boolean;
    // Present = this is a link. Use it for real navigations the browser has to
    // perform itself (an OIDC start URL, a download), not for in-app routes —
    // those are RouterLink's job.
    href?: string;
  }>(),
  // `href` is deliberately absent here: its default IS undefined, and naming it
  // would only assert that again.
  { variant: "primary", type: "button", disabled: false }
);

const variantClass = computed(() => {
  switch (props.variant) {
    // Bronze is a role, not a leftover: it's the secondary fill, and theme.css
    // keeps its hex across both themes on purpose. It reads warm against the
    // green accent because a secondary action should not compete with the
    // primary one.
    case "secondary":
      return "bg-bronze hover:opacity-90";
    case "ghost":
      return "bg-transparent border border-pewter hover:bg-slate";
    case "destructive":
      return "bg-oxblood hover:opacity-90";
    default:
      return "bg-moss hover:opacity-90";
  }
});
</script>
