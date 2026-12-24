import { expect, test, type Page } from "@playwright/test";
import { WRITE_TOKEN } from "../playwright.config";

// Every page shows the simulation notice and only backend data (checked against the API itself).
const PAGES = ["/", "/live", "/portfolio", "/strategies", "/learning", "/scanner", "/settings"];

async function shot(page: Page, name: string) {
  await page.screenshot({ path: `screenshots/${test.info().project.name}-${name}.png`, fullPage: true });
}

for (const p of PAGES) {
  test(`page ${p} renders with the simulation notice`, async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(p);
    await expect(page.getByRole("note")).toContainText("模擬交易");
    await expect(page.locator("text=載入中…")).toHaveCount(0, { timeout: 20_000 });
    await expect(page.locator(".error")).toHaveCount(0);
    expect(errors).toEqual([]);
    await shot(page, p === "/" ? "dashboard" : p.slice(1));
  });
}

test("dashboard numbers come from the API", async ({ page, request }) => {
  const d = await (await request.get("/api/dashboard")).json();
  await page.goto("/");
  await expect(page.getByTestId("accounts")).toContainText(d.accounts[0].name);
  await expect(page.getByText(d.latest_trade_date).first()).toBeVisible();
  await expect(page.getByTestId("equity-chart")).toBeVisible();
});

test("scanner shows the stored ranking", async ({ page, request }) => {
  const s = await (await request.get("/api/scan/latest?limit=100")).json();
  await page.goto("/scanner");
  await expect(page.getByText(s.scan_date).first()).toBeVisible();
  await expect(page.getByTestId("scan").locator("tbody tr")).toHaveCount(s.data.length);
  await expect(page.getByTestId("scan").locator("tbody tr").first()).toContainText(s.data[0].code);
});

test("decisions, fills and closed trades are listed in full", async ({ page, request }) => {
  const id = (await (await request.get("/api/sim/accounts")).json()).data[0].account_id;
  const dec = (await (await request.get(`/api/sim/accounts/${id}/decisions?limit=200`)).json()).data;
  const tr = await (await request.get(`/api/sim/accounts/${id}/trades`)).json();
  await page.goto("/live");
  await expect(page.getByTestId("decisions").locator("tbody tr")).toHaveCount(dec.length);
  await page.goto("/portfolio");
  await expect(page.getByTestId("fills").locator("tbody tr")).toHaveCount(tr.fills.length);
  if (tr.closed_trades.length) await expect(page.getByTestId("closed").locator("tbody tr")).toHaveCount(tr.closed_trades.length);
  else await expect(page.getByTestId("empty").first()).toBeVisible();
});

test("an empty list says 尚無資料 instead of showing numbers", async ({ page, request }) => {
  const r = await (await request.get("/api/research")).json();
  expect(r.factor_studies).toEqual([]);   // the seed runs no factor study
  await page.goto("/learning");
  await expect(page.getByTestId("empty").first()).toHaveText("尚無資料");
});

test("learning center lists every review, proposal and every gate of each tested version", async ({ page, request }) => {
  const r = await (await request.get("/api/research")).json();
  expect(r.reviews.length).toBeGreaterThan(0);
  const tested = r.proposals.filter((p: { versions: unknown[] }) => p.versions.length);
  expect(tested.length).toBeGreaterThan(0);
  await page.goto("/learning");
  await expect(page.getByTestId("review")).toHaveCount(r.reviews.length);
  await expect(page.getByTestId("proposals").locator("tbody tr")).toHaveCount(r.proposals.length);
  await expect(page.getByTestId("proposal-versions")).toHaveCount(tested.length);
  for (const d of await page.getByTestId("proposal-versions").all()) await d.locator("summary").click();
  for (const p of tested) for (const v of p.versions) {
    await expect(page.getByTestId(`gates-${v.id}`).locator("tbody tr")).toHaveCount(v.gates.length);
    await expect(page.getByTestId(`gates-${v.id}`)).toContainText("登記為候選");
  }
});

test("settings: writes need the token; with it the user opens an account and changes a setting", async ({ page }) => {
  test.skip(test.info().project.name !== "desktop", "writes once");
  await page.goto("/settings");
  await page.getByLabel("名稱").fill("E2E 帳戶");
  await page.getByLabel("模擬本金（新台幣）").fill("2000000");
  await page.getByRole("button", { name: "開始模擬交易" }).click();
  await expect(page.getByRole("status")).toContainText("401");      // no token yet: refused by the backend
  await page.getByLabel("操作權杖").fill(WRITE_TOKEN);
  await page.getByRole("button", { name: "使用" }).click();
  await page.getByRole("button", { name: "開始模擬交易" }).click();
  await expect(page.getByRole("status")).toContainText("已開啟模擬帳戶");
  const opened = Number((await page.getByRole("status").textContent())!.match(/#(\d+)/)![1]);
  await page.getByTestId("account-picker").selectOption(String(opened));
  await page.getByLabel("最大持倉數").fill("4");
  await page.getByRole("button", { name: "儲存設定" }).click();
  await expect(page.getByText("已儲存")).toBeVisible();
  const s = await (await page.request.get(`/api/sim/accounts/${opened}/settings`)).json();
  expect(s.current.max_positions).toBe(4);
  expect(s.history.length).toBe(2);
  await page.getByRole("button", { name: "暫停模擬" }).click();
  await expect(page.getByRole("button", { name: "恢復模擬" })).toBeVisible();
});
