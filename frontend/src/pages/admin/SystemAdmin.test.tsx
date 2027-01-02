import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../../App";
import i18n from "../../i18n";
import { jsonResponse, renderWithProviders } from "../../test/utils";

const me = { id: "u1", email: "asha@example.com", display_name: "Asha Rao", preferred_language: "en", created_at: "2026-01-01T00:00:00Z", mfa_enabled: true, email_verified: true, consent_state: "given", platform_capabilities: ["system.read"] };
const table = (name: string, group: string, rows: number | null, more = {}) => ({ name, group, rows, few: false, change: 0, rows_open: group === "reference", column_names: ["id"], ...more });
const tables = {
  counted_on: "2027-01-02",
  items: [
    table("app_user", "accounts", 1284, { change: 96, column_names: ["id", "email"], rows_open: true }),
    table("geo_unit", "reference", 624310),
    table("household", "family", null, { few: true, change: null }),
    table("person", "family", null, { change: null }),
  ],
};
const column = (name: string, values: string, more = {}) => ({ name, kind: "text", required: true, points_to: null, values, ...more });
const appUser = { ...tables.items[0], counted_on: "2027-01-02", lead: ["display_name", "email", "email_verified_at", "created_at"], search: [], filters: ["is_active"], columns: [column("password_hash", "hidden"), column("email", "masked"), column("display_name", "masked"), column("email_verified_at", "masked"), column("created_at", "shown", { kind: "datetime" }), column("preferred_language", "shown")] };
const person = { ...tables.items[3], counted_on: "2027-01-02", lead: [], search: [], filters: [], columns: [column("tree_id", "never", { kind: "id", points_to: "tree" })] };
const row = { email: "m•••@example.org", display_name: "Meena S•••", email_verified_at: true, created_at: "2026-12-03", preferred_language: "hi" };
const ravi = { email: "ravi@example.com", active: true, email_confirmed: false, password: true, google: false, phone: false, two_step: false, language: "hi", joined_on: "2026-11-02", last_seen_on: null, open_sessions: 0, consent: "required", consent_on: null, consent_version: null, families: 1, reason: "email_unconfirmed" };
const activity = {
  items: [
    { at: "2027-01-02T05:00:00Z", who: "Asha Rao", action: "account_opened", subject: null, capability: null },
    { at: "2027-01-02T04:00:00Z", who: "Asha Rao", action: "rows_viewed", subject: "app_user", capability: null },
    { at: "2027-01-01T04:00:00Z", who: null, action: "capability_granted", subject: "Asha Rao", capability: "system.read" },
  ],
  next_cursor: null,
  administrators: [{ id: "u1", name: "Asha Rao" }],
};
const part = (name: string, state: string, more = {}) => ({ part: name, state, issue: null, last_success: null, waiting: null, waiting_since: null, failed: 0, failures: [], ...more });
const health = {
  checked_at: "2027-01-02T05:12:00Z",
  parts: [
    part("email", "problem", { issue: "failing", failed: 4, last_success: "2027-01-01T05:01:00Z", failures: [{ reason: "address_refused", task: null, count: 3 }, { reason: "busy", task: null, count: 1 }] }),
    part("films", "attention", { issue: "waiting", waiting: 1, waiting_since: "2027-01-01T02:00:00Z" }),
    part("web", "ok", { last_success: "2027-01-02T05:12:00Z" }),
    part("backups", "not_measured", { failed: null }),
    part("sms", "off", { failed: null }),
  ],
};
const span = (total: number | null, month: number | null, week: number | null) => ({ total, month, week });
const reach = {
  visitors_counted: false,
  visitors: span(null, null, null),
  new_accounts: span(1284, 96, 21),
  active_accounts: span(null, 410, 180),
  returning_accounts: span(null, 330, 165),
  sign_ins: span(null, 900, 240),
  days_per_person: null,
  families: { people: 23.4, members: 3.1, active_members: 1.2, shared_percent: 41, visited_percent: 55 },
  families_counted_on: "2027-01-02",
};
const list = (key: string, more = {}) => ({ key, description: "", version: 2, source: "Community-reported seed list", licence: "CC0-1.0", allows_custom: true, reviewed: 1, draft: 2, retired: 1, updated_at: "2027-01-01T00:00:00Z", ...more });
const lists = { suggestions_on: true, items: [list("gotra"), list("kuladevi", { reviewed: 0, draft: 0, retired: 0 }), list("new_list")] };
const term = (code: string, en: string, hi: string | null, status: string, aliases: string[] = []) => ({ code, labels: hi ? { en, hi } : { en }, aliases, parent: null, source_url: null, status });
const gotra = { ...list("gotra"), suggestions_on: true, terms: [term("kashyapa", "Kashyapa", "कश्यप", "reviewed", ["Kashyap"]), term("bharadvaja", "Bharadvaja", "भारद्वाज", "draft"), term("atri", "Atri", null, "draft"), term("old", "Old", null, "retired")] };
const refused = (code: string, status: number) => jsonResponse({ error: { code, message: "No", details: null } }, status);

function open(route: string, over: Record<string, () => Response> = {}) {
  const calls: string[] = [];
  const answers: [string, () => Response][] = [
    ...Object.entries(over),
    ["/auth/me", () => jsonResponse(me)],
    ["/admin/system/session", () => jsonResponse({ mfa_valid_until: "2027-01-02T12:00:00Z" })],
    ["/admin/system/tables/app_user/rows", () => jsonResponse({ items: [row], next_cursor: "b" })],
    ["/admin/system/tables/app_user", () => jsonResponse(appUser)],
    ["/admin/system/tables/person", () => jsonResponse(person)],
    ["/admin/system/tables", () => jsonResponse(tables)],
  ];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push(`${init?.method ?? "GET"} ${url}`);
    return answers.find(([p]) => url.split("?")[0]!.endsWith(p))?.[1]() ?? jsonResponse([]);
  }));
  renderWithProviders(<App />, { tree: null, route });
  return calls;
}

afterEach(async () => {
  vi.unstubAllGlobals();
  await i18n.changeLanguage("en");
});

describe("system administration", () => {
  it("looks like a wrong address to anyone without the permission", async () => {
    open("/admin", { "/admin/system/session": () => refused("not_found", 404) });
    expect(await screen.findByRole("heading", { level: 1 })).not.toHaveTextContent(/administration|Data tables/);
    expect(screen.queryByText("View only")).not.toBeInTheDocument();
  });

  it("asks for a new sign-in and comes back to the same page", async () => {
    const calls = open("/admin/data?group=family", { "/admin/system/session": () => refused("admin_mfa_required", 403), "/auth/logout": () => jsonResponse({}) });
    await userEvent.click(await screen.findByRole("button", { name: "Sign in again" }));
    await waitFor(() => expect(calls.some((c) => c.startsWith("POST") && c.endsWith("/auth/logout"))).toBe(true));
    expect(calls.some((c) => c.includes("/admin/system/tables"))).toBe(false);
  });

  it("sends whoever has no authenticator app to their account", async () => {
    open("/admin/data", { "/admin/system/session": () => refused("admin_mfa_required", 403), "/auth/me": () => jsonResponse({ ...me, mfa_enabled: false }) });
    expect(await screen.findByRole("link", { name: "Open my account" })).toHaveAttribute("href", "/account");
  });

  it("asks again when the 12 hours end while a page is open", async () => {
    open("/admin/data/app_user", { "/admin/system/tables/app_user": () => refused("admin_mfa_required", 403) });
    expect(await screen.findByRole("heading", { name: "Confirm it is you" })).toBeInTheDocument();
  });

  it("lists every table, never writing an unknown or small count as a number", async () => {
    open("/admin/data");
    const line = async (name: string) => (await screen.findByRole("link", { name })).closest("tr")!;
    expect(await line("app_user")).toHaveTextContent(/People who can sign in.*Accounts.*1,284.*\+96/);
    expect(await line("geo_unit")).toHaveTextContent("6,24,310");
    expect(await line("household")).toHaveTextContent(/fewer than 10.*Not available/);
    expect(await line("person")).toHaveTextContent(/Not available.*Not available/);
    // nothing floats over the figures
    expect(screen.queryByTestId("floating-donate")).not.toBeInTheDocument();
  });

  it("finds a table by what it holds or by a column, and says when nothing matches", async () => {
    open("/admin/data");
    const box = await screen.findByRole("searchbox", { name: "Search for a table or column" });
    await userEvent.type(box, "email");
    expect(await screen.findByText("1 of 4 tables")).toBeInTheDocument();
    expect(screen.getByText("Column: email")).toBeInTheDocument();
    await userEvent.clear(box);
    await userEvent.type(box, "xyz");
    expect(await screen.findByText("No table or column matches “xyz”")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Clear search" }));
    expect(await screen.findByText("4 of 4 tables")).toBeInTheDocument();
  });

  it("explains why a family's rows are closed, without asking the server for them", async () => {
    const calls = open("/admin/data/person?tab=rows");
    expect(await screen.findByRole("heading", { name: "These rows belong to families" })).toBeInTheDocument();
    expect(calls.some((c) => c.includes("/rows"))).toBe(false);
    await userEvent.click(screen.getByRole("tab", { name: "Columns (1)" }));
    expect(screen.getByText("Never shown")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "tree" })).toHaveAttribute("href", "/admin/data/tree");
  });

  it("shows masked rows, a filter, details and the next page", async () => {
    const calls = open("/admin/data/app_user?tab=rows");
    const grid = await screen.findByRole("table", { name: "People who can sign in" });
    expect(within(grid).getByText("m•••@example.org", { exact: false })).toHaveTextContent("(masked)");
    expect(within(grid).getByText(/3 Dec 2026/)).toBeInTheDocument();
    expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Details of row 1" }));
    expect(screen.getByText("preferred_language").nextSibling).toHaveTextContent("hi");
    expect(screen.queryByText("password_hash")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Rows 51 to 51")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Active" }), "No");
    await waitFor(() => expect(calls.at(-1)).toContain("where=is_active%3Ano"));
    expect(calls.at(-1)).not.toContain("cursor=");
    expect(await screen.findByText("Rows 1 to 1")).toBeInTheDocument();
  });

  it("explains why one person cannot sign in, and keeps their address out of every URL", async () => {
    const calls = open("/admin/accounts", { "/accounts/lookup": () => jsonResponse(ravi) });
    const box = await screen.findByRole("textbox", { name: "Full email address" });
    await userEvent.type(box, "ravi");
    await userEvent.click(screen.getByRole("button", { name: "Find account" }));
    await waitFor(() => expect(box).toHaveFocus());
    expect(box).toHaveAccessibleDescription(/Type a full email address/);
    expect(calls.some((c) => c.includes("lookup"))).toBe(false);
    await userEvent.type(box, "@example.com{Enter}");
    const head = await screen.findByRole("heading", { name: "ravi@example.com" });
    expect(head).toHaveFocus();
    expect(screen.getByText(/They have not confirmed their email address.*“Send the link again”.*“Forgot password\?”/)).toBeInTheDocument();
    expect(screen.getByText("Not confirmed")).toBeInTheDocument();
    expect(screen.getByText("Families").nextSibling).toHaveTextContent("1 (names are not shown)");
    expect(calls.filter((c) => c.startsWith("POST"))).toEqual(["POST /api/v1/admin/system/accounts/lookup"]);
    expect(calls.join()).not.toContain("ravi");
    expect(document.title).not.toContain("ravi");
    const write = vi.fn(() => Promise.resolve());
    vi.stubGlobal("navigator", Object.assign(Object.create(navigator), { clipboard: { writeText: write } }));
    await userEvent.click(screen.getByRole("button", { name: "Copy this explanation" }));
    expect(write).toHaveBeenCalledWith(expect.stringMatching(/^They have not confirmed/));
    expect(await screen.findByText("Copied")).toBeInTheDocument();
  });

  it("says when no account uses the address", async () => {
    open("/admin/accounts", { "/accounts/lookup": () => refused("account_not_found", 404) });
    await userEvent.type(await screen.findByRole("textbox", { name: "Full email address" }), "nobody@example.com{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent(/No account uses that address.*Ask the person which address/);
  });

  it("tells what administrators did, for one person or a period", async () => {
    const calls = open("/admin/activity", { "/admin/system/activity": () => jsonResponse(activity) });
    const grid = await screen.findByRole("table", { name: "Activity" });
    expect(within(grid).getByText("Opened one account")).toBeInTheDocument();
    expect(within(grid).getByText("Looked at rows of app_user")).toBeInTheDocument();
    expect(within(grid).getByText("Gave Asha Rao the permission system.read").closest("tr")).toHaveTextContent("Operator");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Period" }), "Last 7 days");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Administrator" }), "Asha Rao");
    await waitFor(() => expect(calls.at(-1)).toMatch(/activity\?(?=.*administrator=u1)(?=.*days=7)/));
  });

  it("opens on what is wrong, and the totals", async () => {
    open("/admin", { "/admin/system/health": () => jsonResponse(health), "/admin/system/reach": () => jsonResponse(reach) });
    expect(await screen.findByText("Email: Problem")).toBeInTheDocument();
    expect(screen.getByText("The last attempt failed. Failed in 24 hours: 4.")).toBeInTheDocument();
    expect(screen.getByText("Films and pictures: Needs a look")).toBeInTheDocument();
    expect(screen.queryByText("No problems found")).not.toBeInTheDocument();
    expect(screen.getByText("Not measured, so not included: Backups.")).toBeInTheDocument();
    const totals = await screen.findByRole("table", { name: "Totals" });
    expect(within(totals).getByText("People in families").closest("tr")).toHaveTextContent("Not available");
  });

  it("shows visitors, new accounts and how families use it", async () => {
    open("/admin/overview", { "/admin/system/health": () => jsonResponse(health), "/admin/system/reach": () => jsonResponse(reach) });
    const grid = await screen.findByRole("table", { name: "Reach" });
    expect(within(grid).getByText("New accounts").closest("tr")).toHaveTextContent(/1,284.*96.*21/);
    expect(within(grid).getByText("Visitors to the home page").closest("tr")).toHaveTextContent("Not counted");
    expect(screen.getByText(/Visitors are not counted yet/)).toBeInTheDocument();
    const families = screen.getByRole("table", { name: "How families use it" });
    expect(within(families).getByText("People in a family tree").closest("tr")).toHaveTextContent("23.4");
    expect(within(families).getByText("Families with 2 or more members").closest("tr")).toHaveTextContent("41%");
    expect(within(families).getByText(/Days a person came/).closest("tr")).toHaveTextContent("Not available");
  });

  it("says that nothing is wrong, and names what nobody measures", async () => {
    open("/admin/overview", { "/admin/system/health": () => jsonResponse({ ...health, parts: health.parts.slice(2) }), "/admin/system/reach": () => jsonResponse(reach) });
    expect(await screen.findByText("No problems found")).toBeInTheDocument();
    expect(screen.getByText("Not measured, so not included: Backups.")).toBeInTheDocument();
  });

  it("tells each part's state in words, why it failed and what to do", async () => {
    const calls = open("/admin/health", { "/admin/system/health": () => jsonResponse(health) });
    const grid = await screen.findByRole("table", { name: "System health" });
    expect(within(grid).getByText("Email").closest("tr")).toHaveTextContent(/Problem.*1 Jan 2027.*4/);
    expect(within(grid).getByText("Backups").closest("tr")).toHaveTextContent("Not measured");
    expect(within(grid).getByText("SMS").closest("tr")).toHaveTextContent("Not switched on");
    const why = screen.getByRole("table", { name: "Email: why it failed" });
    expect(within(why).getByText("The address was refused").closest("tr")).toHaveTextContent(/3.*Usually nothing/);
    const before = calls.filter((c) => c.endsWith("/health")).length;
    await userEvent.click(screen.getByRole("button", { name: "Check again" }));
    await waitFor(() => expect(calls.filter((c) => c.endsWith("/health")).length).toBe(before + 1));
  });

  it("lists the suggestion lists and their number of words", async () => {
    open("/admin/master-data", { "/admin/system/lists": () => jsonResponse(lists) });
    const grid = await screen.findByRole("table", { name: "Suggestion lists" });
    expect(within(grid).getByRole("link", { name: "Gotra" }).closest("tr")).toHaveTextContent(/3.*1.*1.*Yes/);
    expect(within(grid).getByRole("link", { name: "Kuladevi" }).closest("tr")).toHaveTextContent("None yet");
    expect(within(grid).getByRole("link", { name: "new_list" })).toBeInTheDocument();
  });

  it("shows one list, finds a word by any spelling, and offers no way to change it", async () => {
    open("/admin/master-data/gotra", { "/admin/system/lists/gotra": () => jsonResponse(gotra) });
    const words = () => screen.getByRole("table", { name: "Words" });
    await screen.findByText("4 of 4 words");
    expect(within(words()).getByText("Atri").closest("tr")).toHaveTextContent(/Missing.*Not reviewed yet/);
    expect(screen.getByText("Community-reported seed list")).toBeInTheDocument();
    const box = screen.getByRole("searchbox", { name: "Search these words" });
    await userEvent.type(box, "कश्यप");
    await screen.findByText("1 of 4 words");
    await userEvent.clear(box);
    await userEvent.type(box, "kashyap");
    await screen.findByText("1 of 4 words");
    await userEvent.clear(box);
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Status" }), "No longer suggested");
    await screen.findByText("1 of 4 words");
    expect(within(words()).getByText("Old")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /add|edit|save|delete|retire/i })).not.toBeInTheDocument();
  });

  it("gives a holder of the master-data permission alone the lists and nothing else", async () => {
    const calls = open("/admin", {
      "/auth/me": () => jsonResponse({ ...me, platform_capabilities: ["master_data.admin"] }),
      "/admin/master-data/session": () => jsonResponse({}),
      "/admin/system/session": () => refused("not_found", 404),
      "/admin/system/lists": () => jsonResponse(lists),
    });
    expect(await screen.findByRole("table", { name: "Suggestion lists" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Accounts" })).not.toBeInTheDocument();
    expect(calls.some((c) => /\/(tables|health|reach)/.test(c))).toBe(false);
  });

  it("speaks Hindi", async () => {
    await i18n.changeLanguage("hi");
    localStorage.setItem("vsh.lang", "hi");
    open("/admin/data", { "/auth/me": () => jsonResponse({ ...me, preferred_language: "hi" }) });
    expect(await screen.findByRole("heading", { name: "डेटा तालिकाएँ" })).toBeInTheDocument();
    expect(await screen.findByText("साइन इन कर सकने वाले लोग")).toBeInTheDocument();
    localStorage.removeItem("vsh.lang");
  });

  it("is in the account menu only for a holder", async () => {
    open("/trees/new");
    await userEvent.click(await screen.findByRole("button", { name: "Account: Asha Rao" }));
    expect(screen.getByRole("link", { name: "System administration" })).toHaveAttribute("href", "/admin");
  });
});
