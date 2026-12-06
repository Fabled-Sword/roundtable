import { describe, it, expect, vi, beforeEach } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";

/** The log page the server actually sends. Every field on a row is present so a
 *  test can leave out the ones it does not care about by overriding. */
/** api.* answers { data, status }; `body()` wraps a page in that envelope. */
function body<T>(data: T) {
  return { data, status: 200 };
}

function page(over: Record<string, unknown> = {}) {
  return {
    items: [],
    next_cursor: null,
    counts: { debug: 0, info: 0, warning: 0, error: 0, critical: 0 },
    ignored: [],
    dropped: 0,
    queued: 0,
    ...over,
  };
}

function row(over: Record<string, unknown> = {}) {
  return {
    id: "r1",
    at: "2026-08-31T11:00:00+00:00",
    level: "error",
    logger: "roundtable.posts",
    message: "could not render the post",
    exc_text: null,
    method: null,
    path: null,
    status: null,
    duration_ms: null,
    user_id: null,
    ip: null,
    ...over,
  };
}

// Untyped on purpose: the assertions below read arguments back off these, and
// a narrowly-typed mock makes `calls[0][0]` a type error rather than a value.
const logs = vi.fn();
const settings = vi.fn();
const updateSettings = vi.fn();

vi.mock("../../api/admin", () => ({
  adminApi: {
    logs: (...args: unknown[]) => logs(...args),
    settings: () => settings(),
    updateSettings: (patch: unknown) => updateSettings(patch),
  },
}));
vi.mock("../../api/client", () => ({ apiDetail: () => null }));

import AdminLogs from "../AdminLogs.vue";

/** Each level button as [label, badge].
 *
 *  Read structurally rather than off `.text()`: the label and the count are
 *  separate spans, spaced by a margin, so the rendered text runs them together
 *  as "Error7" — which is right on screen and a poor thing to assert on.
 */
function badges(wrap: ReturnType<typeof mount>) {
  return wrap.findAll("button[aria-pressed]").map((b) => {
    const spans = b.findAll("span");
    return [spans[0].text(), spans[1]?.text() ?? null];
  });
}

const SETTINGS = { log_retention_days: 14, log_max_rows: 200000, log_capture_all_requests: false };

beforeEach(() => {
  vi.clearAllMocks();
  logs.mockResolvedValue(body(page()));
  settings.mockResolvedValue(body(SETTINGS));
  updateSettings.mockImplementation(async (patch: Record<string, unknown>) => body({ ...SETTINGS, ...patch }));
});

describe("AdminLogs", () => {
  it("shows a log line", async () => {
    logs.mockResolvedValue(body(page({ items: [row()] })));
    const wrap = mount(AdminLogs);
    await flushPromises();
    expect(wrap.text()).toContain("could not render the post");
    expect(wrap.text()).toContain("roundtable.posts");
  });

  // The two banners below are the reason this component is worth testing at
  // all. Each one means the list is not what it looks like, and both failures
  // are invisible without them.

  it("says so when records were dropped", async () => {
    logs.mockResolvedValue(body(page({ items: [row()], dropped: 12 })));
    const wrap = mount(AdminLogs);
    await flushPromises();
    expect(wrap.text()).toContain("12");
    expect(wrap.text()).toMatch(/dropped/i);
    expect(wrap.text()).toMatch(/incomplete/i);
  });

  it("names a filter the server could not read", async () => {
    // A `since` that could not be parsed is not applied, and the server answers
    // with the whole log. Without this line that is indistinguishable from a
    // filter that worked and matched everything.
    logs.mockResolvedValue(body(page({ items: [row()], ignored: ["since"] })));
    const wrap = mount(AdminLogs);
    await flushPromises();
    expect(wrap.text()).toContain("since");
    expect(wrap.text()).toMatch(/could not be read/i);
  });

  it("says nothing about dropped records or ignored filters when there are none", async () => {
    logs.mockResolvedValue(body(page({ items: [row()] })));
    const wrap = mount(AdminLogs);
    await flushPromises();
    expect(wrap.text()).not.toMatch(/dropped/i);
    expect(wrap.text()).not.toMatch(/could not be read/i);
  });

  it("keeps a traceback out of the row until it is asked for", async () => {
    logs.mockResolvedValue(body(page({ items: [row({ exc_text: "Traceback (most recent call last):\n  ZeroDivisionError" })] })));
    const wrap = mount(AdminLogs);
    await flushPromises();
    // Flagged, so a reader knows it is there without opening every row.
    expect(wrap.text()).toContain("traceback");
    expect(wrap.text()).not.toContain("ZeroDivisionError");

    await wrap.get("tbody tr").trigger("click");
    expect(wrap.text()).toContain("ZeroDivisionError");
  });

  it("shows a request row by its request, not its logger", async () => {
    logs.mockResolvedValue(body(
      page({ items: [row({ logger: "roundtable.request", method: "POST", path: "/api/posts", status: 500, duration_ms: 42 })] }),
    ));
    const wrap = mount(AdminLogs);
    await flushPromises();
    expect(wrap.text()).toContain("POST");
    expect(wrap.text()).toContain("/api/posts");
    expect(wrap.text()).toContain("500");
  });

  it("counts every level, so a zero is a fact rather than a blank", async () => {
    logs.mockResolvedValue(body(page({ items: [row()], counts: { debug: 0, info: 4, warning: 2, error: 1, critical: 0 } })));
    const wrap = mount(AdminLogs);
    await flushPromises();
    expect(badges(wrap)).toEqual([
      ["Debug", "0"],
      ["Info", "4"],
      ["Warning", "2"],
      ["Error", "1"],
      ["Critical", "0"],
    ]);
  });

  it("does not blank the counts when older rows are loaded", async () => {
    // `counts` rides the first page only — paging is a scroll, and re-running
    // the aggregate per screenful is the one way this surface gets slow. So a
    // later page carries null, and the badges must survive it.
    logs.mockResolvedValue(body(page({ items: [row()], next_cursor: "c2", counts: { debug: 0, info: 0, warning: 0, error: 7, critical: 0 } })));
    const wrap = mount(AdminLogs);
    await flushPromises();
    expect(badges(wrap)[3]).toEqual(["Error", "7"]);

    logs.mockResolvedValue(body(page({ items: [row({ id: "r2" })], next_cursor: null, counts: null })));
    const older = wrap.findAll("button").find((b) => b.text().includes("Load older"))!;
    await older.trigger("click");
    await flushPromises();
    expect(badges(wrap)[3]).toEqual(["Error", "7"]);
  });

  it("sends an aware timestamp for a wall-clock date", async () => {
    const wrap = mount(AdminLogs);
    await flushPromises();
    logs.mockClear();

    await wrap.get('input[type="datetime-local"]').setValue("2026-08-31T09:00");
    await new Promise((r) => setTimeout(r, 350)); // past the filter debounce
    await flushPromises();

    expect(logs).toHaveBeenCalled();
    const sent = logs.mock.calls.at(-1)![0] as { since?: string };
    // A `datetime-local` value carries no zone. Sent bare the server reads it
    // as UTC and the window slides by the reader's offset.
    expect(sent.since).toMatch(/Z$/);
    expect(new Date(sent.since!).getTime()).toBe(new Date("2026-08-31T09:00").getTime());
  });

  it("will not send a retention of nothing when the box is cleared", async () => {
    // Number("") is 0, and 0 means "keep until the row cap decides" — so an
    // unguarded parse changes the policy the moment somebody clears the field
    // to retype it.
    const wrap = mount(AdminLogs);
    await flushPromises();
    const days = wrap.findAll('input[type="number"]')[0];
    await days.setValue("");
    await days.trigger("change");
    await flushPromises();
    expect(updateSettings).not.toHaveBeenCalled();

    await days.setValue("30");
    await days.trigger("change");
    await flushPromises();
    expect(updateSettings).toHaveBeenCalledWith({ log_retention_days: 30 });
  });

  it("still shows the log when the settings will not load", async () => {
    // Somebody came here for the log. Failing to read the retention knobs is a
    // reason to disable them, not to withhold what they came for.
    settings.mockRejectedValueOnce(new Error("nope"));
    logs.mockResolvedValue(body(page({ items: [row()] })));
    const wrap = mount(AdminLogs);
    await flushPromises();
    expect(wrap.text()).toContain("could not render the post");
  });
});
