import { defineStore } from "pinia";
import { ref } from "vue";
import { welcomeApi, type Disclosure } from "../api/welcome";

// Whether this member has been shown what the software does with their things,
// and the operator's own words to put above it. Shaped on the rules store, and
// read at the same moment — see AppShell.
export const useWelcomeStore = defineStore("welcome", () => {
  const intro = ref<string | null>(null);
  // The page itself, server-written so both clients render one text.
  const disclosure = ref<Disclosure | null>(null);
  const needsAck = ref(false);
  const loaded = ref(false);

  async function refresh(): Promise<boolean> {
    try {
      const res = await welcomeApi.read();
      intro.value = res.data.intro;
      disclosure.value = res.data.disclosure;
      needsAck.value = res.data.needs_ack;
      loaded.value = true;
      return true;
    } catch {
      // Transient. Staying quiet is the right failure here: showing a first-run
      // takeover because a request blipped would interrupt somebody who has
      // already read it.
      return false;
    }
  }

  async function ack() {
    // Optimistic, so dismissing feels immediate and a slow round trip cannot
    // leave the takeover standing over the app.
    needsAck.value = false;
    try {
      await welcomeApi.ack();
    } catch {
      // It reappears next load, which is the safe direction to fail in.
    }
  }

  // Fetch once per session, the same shape as the emoji/roles/badges stores.
  // This version moves only when the code does — which means a deploy, which
  // reloads the client — so there is nothing for the minute poll to catch, and
  // putting it there would be a request a minute for an answer that cannot
  // have changed.
  let inFlight: Promise<boolean> | null = null;
  async function ensure(): Promise<boolean> {
    if (loaded.value) return true;
    // Both `onMounted` and the login watch call this, and on a fresh sign-in
    // they fire close enough together to race. Sharing the promise means one
    // request rather than two, and one answer rather than whichever landed last.
    inFlight ??= refresh().finally(() => {
      inFlight = null;
    });
    return inFlight;
  }

  function clear() {
    intro.value = null;
    disclosure.value = null;
    needsAck.value = false;
    loaded.value = false;
  }

  return { intro, disclosure, needsAck, loaded, refresh, ensure, clear, ack };
});
