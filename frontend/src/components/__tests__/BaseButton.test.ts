import { describe, it, expect } from "vitest";
import { mount } from "@vue/test-utils";
import BaseButton from "../BaseButton.vue";

describe("BaseButton", () => {
  it("renders the slot content", () => {
    const wrapper = mount(BaseButton, { slots: { default: "Save" } });
    expect(wrapper.text()).toBe("Save");
  });

  it("applies primary variant by default", () => {
    const wrapper = mount(BaseButton, { slots: { default: "Save" } });
    expect(wrapper.classes()).toContain("bg-moss");
  });

  it("applies destructive variant when prop set", () => {
    const wrapper = mount(BaseButton, {
      props: { variant: "destructive" },
      slots: { default: "Delete" },
    });
    expect(wrapper.classes()).toContain("bg-oxblood");
  });

  // An OIDC start URL has to be a real navigation, not a click handler, so the
  // SSO buttons need an anchor. Three views had hand-rolled the styling for
  // exactly this reason before the component could do it.
  it("renders an anchor when given an href", () => {
    const wrapper = mount(BaseButton, {
      props: { href: "/api/auth/oidc/authentik/start" },
      slots: { default: "Continue with Authentik" },
    });
    expect(wrapper.element.tagName).toBe("A");
    expect(wrapper.attributes("href")).toBe("/api/auth/oidc/authentik/start");
    // `type` and `disabled` are button-only; emitting them on an anchor would
    // be invalid HTML, and `type` on an <a> means something else entirely.
    expect(wrapper.attributes("type")).toBeUndefined();
    expect(wrapper.attributes("disabled")).toBeUndefined();
  });

  it("stays a button when no href is given", () => {
    const wrapper = mount(BaseButton, { slots: { default: "Save" } });
    expect(wrapper.element.tagName).toBe("BUTTON");
    expect(wrapper.attributes("type")).toBe("button");
  });

  // theme.css names the accent as the focus-ring colour, but this component —
  // which is every button in the app — never used one and fell back to the UA
  // default. Every interactive element needs a visible focus ring.
  it("carries a visible focus ring in every variant", () => {
    for (const variant of ["primary", "secondary", "ghost", "destructive"] as const) {
      const wrapper = mount(BaseButton, { props: { variant }, slots: { default: "x" } });
      expect(wrapper.classes()).toContain("focus-visible:ring-accent");
    }
  });
});
