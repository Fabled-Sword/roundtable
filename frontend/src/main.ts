import { createApp } from "vue";
import { createPinia } from "pinia";
import App from "./App.vue";
import router from "./router";
// Before theme.css, which is what USES these families: the @font-face rules
// have to be registered by the time the first rule asks for one.
import "./assets/fonts.css";
import "./assets/theme.css";

const app = createApp(App);
app.use(createPinia());
app.use(router);
app.mount("#app");

// Register the Web Push service worker (no-op if unsupported).
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
