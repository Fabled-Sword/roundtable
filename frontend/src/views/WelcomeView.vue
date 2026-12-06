<template>
  <div class="page-container">
    <!-- The permanent copy: a reference page, so nothing to dismiss. Reading it
         still counts as having seen it, the same way opening /rules acks the
         rules banner. -->
    <WelcomeDisclosure :disclosure="welcome.disclosure" :intro="welcome.intro" />
  </div>
</template>

<script setup lang="ts">
import { onMounted } from "vue";
import WelcomeDisclosure from "../components/WelcomeDisclosure.vue";
import { useWelcomeStore } from "../stores/welcome";

const welcome = useWelcomeStore();

onMounted(async () => {
  await welcome.refresh();
  // Coming here deliberately IS reading it — so the first-run screen does not
  // then interrupt somebody who has just finished the page it would show.
  if (welcome.needsAck) await welcome.ack();
});
</script>
