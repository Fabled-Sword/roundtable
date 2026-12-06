<template>
  <!-- Quick reactions + an "any emoji" picker, styled to match the chat toolbar.
       Anything in the default slot sits between the two (chat puts the gold
       star there). The picker opens upward by default so it clears the bottom
       edge of a card; `opens="down"` for a toolbar at the top of a row. -->
  <div class="flex items-center gap-0.5">
    <button
      v-for="e in quick"
      :key="e"
      type="button"
      :disabled="disabled"
      class="px-1 rounded text-base leading-none hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      :aria-label="`React ${e}`"
      :title="`React ${e}`"
      @click="pickQuick(e)"
    >
      <ReactionToken :emoji="e" size="md" />
    </button>
    <slot />
    <AnchoredPopover
      v-model:open="open"
      :panel-class="opens === 'down' ? 'mt-1 right-0' : 'right-0 bottom-full mb-1'"
    >
      <template #trigger="{ toggle }">
        <button
          type="button"
          class="p-1 rounded text-ash hover:text-vellum hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          aria-label="Pick a reaction"
          title="More reactions"
          :aria-expanded="open"
          @click="toggle"
        >
          <SmilePlus :size="16" />
        </button>
      </template>
      <EmojiPicker @select="onPick" />
    </AnchoredPopover>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { SmilePlus } from "lucide-vue-next";
import { quickReactions, recordReactionUse } from "../utils/reactionQuick";
import AnchoredPopover from "./AnchoredPopover.vue";
import EmojiPicker from "./EmojiPicker.vue";
import ReactionToken from "./ReactionToken.vue";

defineProps<{ disabled?: boolean; opens?: "up" | "down" }>();
const emit = defineEmits<{ pick: [token: string] }>();
// Bindable, so a parent can keep its toolbar showing while the picker is open.
const open = defineModel<boolean>("open", { default: false });
// Refreshed after every pick, like ChatMessage's, so the row follows the
// member's habits rather than freezing at first render.
const quick = ref(quickReactions());

function pickQuick(token: string) {
  recordReactionUse(token);
  quick.value = quickReactions();
  emit("pick", token);
}

function onPick(token: string) {
  open.value = false;
  pickQuick(token);
}
</script>
