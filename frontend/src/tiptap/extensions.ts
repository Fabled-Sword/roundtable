import { Mark, Node, mergeAttributes } from "@tiptap/core";
import Image from "@tiptap/extension-image";
import Mention from "@tiptap/extension-mention";
import type { SuggestionKeyDownProps, SuggestionOptions, SuggestionProps } from "@tiptap/suggestion";
import type { DOMOutputSpec } from "@tiptap/pm/model";

import { api } from "../api/client";

/** The composer's placeholder for an animation that has not landed.
 *
 * Deliberately the same markup and the same classes the SERVER renders into a
 * body (posts/render.py), so the box somebody is looking at while they compose
 * is the box everyone will see if they send now. One stylesheet, one shape.
 */
function holdingMarkup(state: string, mediaId: string): DOMOutputSpec {
  return [
    "span",
    { class: "rt-hold", "data-transcode": state, "data-media-id": mediaId },
    ["span", { class: "rt-hold-mark", "aria-hidden": "true" }],
    [
      "span",
      { class: "rt-hold-label" },
      state === "pending" ? "Preparing this animation…" : "This animation could not be prepared",
    ],
  ];
}

// Image carries our media_assets id so the post-create handler can build the
// post_media row; the renderer falls back to src for anything else. `spoiler`
// is the same idea as the mark below, applied to a whole picture — a mark can
// only wrap inline text, and a picture is the thing people most want covered.
export const RoundtableImage = Image.extend({
  addAttributes() {
    return {
      ...this.parent?.(),
      mediaId: { default: null },
      spoiler: {
        default: false,
        parseHTML: (el) => el.classList.contains("spoiler"),
        renderHTML: (attrs) => (attrs.spoiler ? { class: "spoiler" } : {}),
      },
      /** How this picture's animation is getting on, while it is being written.
       *
       * The still is on disk from the moment of upload and drawing it here was
       * free — but a photograph in the box is the report that the upload
       * worked, and for a conversion that is still running that report is
       * premature. So the composer withholds it too, and not only the sent
       * body: the member should not watch their picture appear and then turn
       * into a failure the moment they press send.
       *
       * `rendered: false` because `renderHTML` below decides the whole element
       * from it rather than hanging an attribute off an `<img>`. It rides along
       * in the document JSON, where the server ignores it — the server reads
       * the state from the row, which is the only copy that can be trusted.
       */
      transcode: {
        default: null,
        rendered: false,
        parseHTML: (el) => el.getAttribute("data-transcode"),
      },
    };
  },

  /** Read our own placeholder back.
   *
   * Load-bearing, and not obviously so: editing a message goes through
   * `setContent(body_html)`, so every node in that body has to survive a round
   * trip through HTML. Without this rule an edit to a message whose animation
   * had not landed would parse the placeholder as nothing and silently drop the
   * picture — the member fixes a typo and loses their upload.
   *
   * `src` is deliberately left null: the server does not put one in the
   * placeholder, and inventing one here would be the still coming back through
   * the side door.
   */
  parseHTML() {
    return [
      ...(this.parent?.() ?? []),
      {
        tag: "span.rt-hold[data-media-id]",
        getAttrs: (el) => ({
          mediaId: (el as HTMLElement).getAttribute("data-media-id"),
          transcode: (el as HTMLElement).getAttribute("data-transcode"),
          src: null,
        }),
      },
    ];
  },

  renderHTML({ HTMLAttributes, node }): DOMOutputSpec {
    const state = node.attrs.transcode;
    if (state !== "pending" && state !== "failed") {
      return ["img", mergeAttributes(this.options.HTMLAttributes, HTMLAttributes)];
    }
    return holdingMarkup(state, String(node.attrs.mediaId ?? ""));
  },
});

/**
 * Content someone chose to cover: a blur until the reader asks for it.
 *
 * A mark rather than a node, so it wraps a phrase mid-sentence without
 * breaking the paragraph — "the twist is [that she was dead all along]" is the
 * shape people actually want, not a separate block.
 *
 * In the editor it stays READABLE and merely marked (see `.spoiler--editing`
 * in theme.css). Blurring your own words as you write them would make the
 * feature unusable by the one person who already knows what's under it.
 */
export const Spoiler = Mark.create({
  name: "spoiler",
  // Keep the outermost position when several marks share a run, so the blur
  // covers the bold/italic/link inside it rather than the other way round.
  priority: 200,
  parseHTML() {
    return [{ tag: "span.spoiler" }];
  },
  renderHTML({ HTMLAttributes }) {
    return ["span", mergeAttributes(HTMLAttributes, { class: "spoiler spoiler--editing" }), 0];
  },
  addKeyboardShortcuts() {
    return {
      "Mod-Shift-s": () => this.editor.commands.toggleMark(this.name),
    };
  },
});

// Bare display host (drops a leading www.) for the loading skeleton's subtitle.
function hostLabel(url: string): string {
  try {
    const h = new URL(url).hostname.toLowerCase();
    return h.startsWith("www.") ? h.slice(4) : h;
  } catch {
    return url;
  }
}

// Atom block node for an unwrapped link (the pebbling card). getJSON() persists
// attrs.url, which the server re-resolves from link_unwrap_cache; the rest is
// just the in-editor preview.
/**
 * A file someone attached: a row with its name and size, not a preview.
 *
 * An atom, like a link card — there is nothing inside it to edit, and the name
 * shown is the server's copy rather than anything typed here. The href is NOT
 * an attribute: the render decides it from the id (posts/render.py), so a body
 * cannot point an attachment at some other URL.
 */
export const FileAttachment = Node.create({
  name: "fileAttachment",
  group: "block",
  atom: true,
  selectable: true,
  draggable: true,

  addAttributes() {
    return {
      mediaId: { default: null },
      filename: { default: null },
      byteSize: { default: 0 },
    };
  },

  parseHTML() {
    return [{ tag: "a[data-file-attachment]" }];
  },

  renderHTML({ node }) {
    // The editor's own rendering only. What everyone else sees is built server
    // side from the stored row.
    return [
      "a",
      {
        "data-file-attachment": "",
        class: "attachment",
        href: `/api/media/file/${node.attrs.mediaId ?? ""}`,
      },
      String(node.attrs.filename ?? "file"),
    ];
  },
});

export const LinkCard = Node.create({
  name: "linkCard",
  group: "block",
  atom: true,
  selectable: true,
  draggable: true,

  addAttributes() {
    return {
      url: { default: null },
      title: { default: null },
      description: { default: null },
      thumbnailUrl: { default: null },
      trackingRemoved: { default: false },
      // Transient: a freshly-pasted card renders a skeleton until resolve returns.
      resolving: { default: false },
    };
  },

  parseHTML() {
    return [{ tag: "div[data-link-card]" }];
  },

  renderHTML({ node }) {
    const url = (node.attrs.url as string | null) ?? "";

    // Skeleton placeholder shown the instant a link is pasted, while the server
    // resolves it — so the paste registers visibly instead of vanishing.
    if (node.attrs.resolving) {
      return [
        "div",
        mergeAttributes({ "data-link-card": "", "data-url": url, class: "rt-card rt-card--loading" }),
        ["div", { class: "rt-card-spinner", contenteditable: "false" }],
        [
          "div",
          { class: "rt-card-body" },
          ["div", { class: "rt-card-title" }, "Fetching preview…"],
          ["div", { class: "rt-card-host" }, hostLabel(url)],
        ],
      ] as unknown as [string, Record<string, unknown>, ...unknown[]];
    }

    const title = (node.attrs.title as string | null) ?? url;
    const thumb = node.attrs.thumbnailUrl as string | null;
    const tracking = node.attrs.trackingRemoved as boolean;

    const bodyChildren: unknown[] = [["div", { class: "rt-card-title" }, title]];
    if (tracking) bodyChildren.push(["div", { class: "rt-card-pill" }, "✓ Tracking parameters removed"]);

    const children: unknown[] = [];
    if (thumb) children.push(["img", { src: thumb, class: "rt-card-thumb", contenteditable: "false" }]);
    children.push(["div", { class: "rt-card-body" }, ...bodyChildren]);

    return [
      "div",
      mergeAttributes({ "data-link-card": "", "data-url": url, class: "rt-card" }),
      ...children,
    ] as unknown as [string, Record<string, unknown>, ...unknown[]];
  },
});

/**
 * A mentioned ROLE — `@moderators`.
 *
 * Its own node type rather than a flag on `mention`, matching the server: the
 * two carry different kinds of id, and the collector that resolves a mention
 * looks its id up against users. A role id in there would resolve to nothing
 * and disappear without an error.
 *
 * Renders flat, without the role's colour. The colour lives on the SERVER's
 * rendered html, read from the stored role — a composer that painted the chip
 * from document attrs would be showing a colour the reader may never see, and
 * would let a body dress a word up as staff.
 */
export const RoleMention = Node.create({
  name: "roleMention",
  group: "inline",
  inline: true,
  atom: true,
  selectable: true,

  addAttributes() {
    return {
      id: { default: null },
      label: { default: null },
    };
  },

  parseHTML() {
    return [{ tag: "span[data-role-id]" }];
  },

  renderHTML({ node, HTMLAttributes }) {
    return [
      "span",
      mergeAttributes(HTMLAttributes, {
        "data-role-id": node.attrs.id,
        class: "mention mention--role",
      }),
      `@${node.attrs.label ?? ""}`,
    ];
  },

  renderText({ node }) {
    return `@${node.attrs.label ?? ""}`;
  },
});

/** What `@` can name. Roles come back first — see /api/mentions/search. */
interface MentionItem {
  type: "user" | "role";
  id: string;
  label: string;
  handle?: string;
  color?: string;
}

// Vanilla (no tippy dependency) autocomplete over people AND roles.
const mentionSuggestion: Partial<SuggestionOptions<MentionItem>> = {
  items: async ({ query }) => {
    if (!query) return [];
    try {
      const res = await api.get<{ items: MentionItem[] }>(
        `/api/mentions/search?q=${encodeURIComponent(query)}`,
      );
      return res.data.items.slice(0, 8);
    } catch {
      return [];
    }
  },

  // Overridden because one picker inserts two different node types. The
  // extension's default command only knows about its own.
  command: ({ editor, range, props }) => {
    editor
      .chain()
      .focus()
      .insertContentAt(range, [
        {
          type: props.type === "role" ? "roleMention" : "mention",
          attrs: { id: props.id, label: props.label },
        },
        { type: "text", text: " " },
      ])
      .run();
  },
  render: () => {
    let el: HTMLDivElement | null = null;
    let items: MentionItem[] = [];
    let selected = 0;
    let command: (item: MentionItem) => void = () => {};

    const paint = () => {
      if (!el) return;
      el.innerHTML = "";
      if (items.length === 0) {
        el.style.display = "none";
        return;
      }
      el.style.display = "block";
      items.forEach((item, i) => {
        const row = document.createElement("button");
        row.type = "button";
        // A role has to read as a role, or the first person to see one in the
        // list assumes it is a member with an odd name and pings them by
        // mistake. Its own colour plus the plural is the whole distinction.
        const isRole = item.type === "role";
        row.textContent = isRole ? `@${item.label}  ·  role` : `${item.label}  @${item.handle}`;
        row.style.cssText =
          "display:block;width:100%;text-align:left;padding:4px 8px;font-size:13px;border:0;cursor:pointer;" +
          `background:${i === selected ? "#2C313A" : "transparent"};` +
          `color:${isRole ? item.color || "#E8E4D8" : "#E8E4D8"};` +
          `font-weight:${isRole ? "600" : "400"};`;
        row.addEventListener("mousedown", (e) => {
          e.preventDefault();
          command(item);
        });
        el!.appendChild(row);
      });
    };

    const place = (rect: DOMRect | null | undefined) => {
      if (!el || !rect) return;
      el.style.left = `${rect.left}px`;
      el.style.top = `${rect.bottom + 4}px`;
    };

    return {
      onStart: (props: SuggestionProps<MentionItem>) => {
        items = props.items;
        selected = 0;
        command = (item) => props.command(item);
        el = document.createElement("div");
        el.style.cssText =
          "position:fixed;z-index:50;min-width:200px;background:#1E2228;border:1px solid #3F4651;" +
          "border-radius:8px;overflow:hidden;box-shadow:0 4px 12px rgba(0,0,0,.4);";
        document.body.appendChild(el);
        paint();
        place(props.clientRect?.());
      },
      onUpdate: (props: SuggestionProps<MentionItem>) => {
        items = props.items;
        selected = 0;
        command = (item) => props.command(item);
        paint();
        place(props.clientRect?.());
      },
      onKeyDown: (props: SuggestionKeyDownProps) => {
        if (items.length === 0) return false;
        if (props.event.key === "ArrowDown") {
          selected = (selected + 1) % items.length;
          paint();
          return true;
        }
        if (props.event.key === "ArrowUp") {
          selected = (selected - 1 + items.length) % items.length;
          paint();
          return true;
        }
        if (props.event.key === "Enter") {
          command(items[selected]);
          return true;
        }
        if (props.event.key === "Escape") {
          el?.remove();
          el = null;
          return true;
        }
        return false;
      },
      onExit: () => {
        el?.remove();
        el = null;
      },
    };
  },
};

export const RoundtableMention = Mention.configure({
  HTMLAttributes: { class: "mention" },
  suggestion: mentionSuggestion,
});
