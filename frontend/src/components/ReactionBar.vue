<template>
  <div class="flex flex-wrap items-center gap-1.5">
    <ReactionChip
      v-for="r in shownReactions"
      :key="r.emoji"
      :reaction="r"
      :reactors="reactors"
      :busy="busy"
      :own="!!own"
      @toggle="toggle"
    />

    <GoldStarButton :own="!!own" :you="starredByYou" :busy="busy" @give="toggle(GOLD_STAR)" />

    <!-- Every other reaction, behind one button. The picker opens on your
         recent ones, so the quick reactions are a tap further in rather than
         six faint buttons waiting under every card. -->
    <AnchoredPopover v-model:open="pickerOpen" panel-class="mt-1 left-0">
      <template #trigger>
        <button
          type="button"
          @click="pickerOpen = !pickerOpen"
          class="px-1.5 py-0.5 rounded-full text-ash hover:text-vellum hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent flex items-center"
          aria-label="Add reaction"
          title="Add reaction"
        >
          <SmilePlus :size="16" />
        </button>
      </template>
      <EmojiPicker @select="onPick" />
    </AnchoredPopover>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { postsApi, type ReactionSummary } from "../api/posts";
import { useReactionFrames } from "../composables/useReactionFrames";
import GoldStarButton from "./GoldStarButton.vue";
import { useGoldStarsStore } from "../stores/goldStars";
import { GOLD_STAR, isGoldStar } from "../utils/goldStar";
import { useReactors } from "../composables/useReactors";
import EmojiPicker from "./EmojiPicker.vue";
import { SmilePlus } from "lucide-vue-next";
import { recordReactionUse } from "../utils/reactionQuick";
import AnchoredPopover from "./AnchoredPopover.vue";
import ReactionChip from "./ReactionChip.vue";

const props = defineProps<{
  targetType: "post" | "message";
  targetId: string;
  modelValue: ReactionSummary[];
  // The viewer wrote it: no star button, and the star chip is not pressable.
  own?: boolean;
}>();
const emit = defineEmits<{ "update:modelValue": [value: ReactionSummary[]] }>();

const reactions = ref<ReactionSummary[]>([...props.modelValue]);
// Stars off: a 🌟 already given stays stored but off screen (utils/goldStar).
const goldStars = useGoldStarsStore();
const shownReactions = computed(() => reactions.value.filter((r) => goldStars.enabled || !isGoldStar(r.emoji)));
const starredByYou = computed(() => reactions.value.some((r) => isGoldStar(r.emoji) && r.you));
const pickerOpen = ref(false);
const busy = ref(false);

// Somebody else's react repaints this bar without a reload. The counts come
// from the frame; `you` stays ours (utils/reactions explains why the server
// can't answer that one).
useReactionFrames(props.targetType, computed(() => props.targetId), reactions);

// Who is behind each chip, asked when somebody points at one. Reset whenever the
// counts move — including by somebody else's react arriving over the socket,
// which is exactly when a cached list of names stops being true.
const reactors = useReactors(props.targetType, () => props.targetId);
watch(reactions, () => reactors.reset(), { deep: true });

async function toggle(emoji: string) {
  if (busy.value) return;
  busy.value = true;
  try {
    const res = await postsApi.toggleReaction(props.targetType, props.targetId, emoji);
    reactions.value = res.data.reactions;
    emit("update:modelValue", reactions.value);
    goldStars.apply(res.data.gold_stars);
    // Recording the use is what puts it first in the picker's recent row
    // (utils/reactionQuick.ts, the one memory every emoji surface reads).
    recordReactionUse(emoji);
  } catch (e) {
    // Out of stars repaints the star button; anything else is transient.
    goldStars.applyError(e);
  } finally {
    busy.value = false;
  }
}

function onPick(token: string) {
  pickerOpen.value = false;
  void toggle(token);
}
</script>
