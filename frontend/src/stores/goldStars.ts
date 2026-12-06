import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { ApiError } from "../api/client";
import { postsApi } from "../api/posts";
import type { GoldStarHand } from "../utils/goldStar";
import { useConfigStore } from "./config";
import { createRegistryStore } from "./registry";

// Your gold-star hand: how many you have left this week and when the next comes
// back. Loaded the first time a star button is drawn rather than on auth — an
// instance with stars off never asks — then kept current from the hand every
// star toggle returns, so the button is never a request behind what you did.
export const useGoldStarsStore = defineStore("goldStars", () => {
  const config = useConfigStore();
  const hand = ref<GoldStarHand | null>(null);

  // The owner's switch, from public config. Off, there is no button, no chip
  // and no tracks — on every surface.
  const enabled = computed(() => config.config?.gold_stars_enabled === true);

  const registry = createRegistryStore({
    fetch: () => postsApi.goldStars().then((res) => res.data),
    apply: (data: GoldStarHand) => {
      hand.value = data;
    },
    reset: () => {
      hand.value = null;
    },
  });

  /** Fold in the hand a toggle sent back, including a refusal's. */
  function apply(next: GoldStarHand | undefined) {
    if (next) hand.value = next;
  }

  /** A refused star (none left) carries the hand too — fold it in so the
   *  button turns to "next one in 2d" instead of silently doing nothing. */
  function applyError(err: unknown) {
    if (err instanceof ApiError && err.body && typeof err.body === "object") {
      apply((err.body as { gold_stars?: GoldStarHand }).gold_stars);
    }
  }

  return { hand, enabled, apply, applyError, ...registry };
});
