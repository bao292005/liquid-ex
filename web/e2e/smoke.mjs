// Browser smoke test for the real UI against the real API and real chain data.
//
//   terminal 1:  uv run python -m liqex.api        (serves the API and web/dist)
//   terminal 2:  cd web && npm run build && npm run e2e
//
// Needs Chrome/Chromium (CHROME_PATH to override), the RPC keys in .env, and the cohort files in
// data/ (it uses wallets from the study). It reads live data, so a failure can also mean the
// provider is rate limiting: rerun before suspecting the code. Screenshots go to $E2E_SHOTS.
import { chromium } from "playwright-core";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const SHOTS = process.env.E2E_SHOTS ?? path.join(os.tmpdir(), "liqex-e2e");
fs.mkdirSync(SHOTS, { recursive: true });
const CHROME =
  process.env.CHROME_PATH ??
  ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/usr/bin/google-chrome", "/usr/bin/chromium"].find((p) => fs.existsSync(p));
if (!CHROME) throw new Error("No Chrome found: set CHROME_PATH");
const BASE = process.env.E2E_BASE ?? "http://127.0.0.1:8000";
// Chờ đọc ví V4 / RPC. Chậm khi ALCHEMY_RPC_URL là placeholder (rơi về dRPC: ~44–60s mỗi ví). Đổi bằng E2E_RPC_TIMEOUT (ms).
const RPC_TIMEOUT = Number(process.env.E2E_RPC_TIMEOUT ?? 240000);
const TX = "0x938df4dd32ef79315d915e25665a96294bdb34d4daabeb608ecbea31c6e4ef5f";
const FAKE_ACCOUNT = "0x46224aDc611146a0Af57e097D453D93A05cad259";
const browser = await chromium.launch({ executablePath: CHROME, headless: true });
let failed = 0;
const check = (name, ok, extra = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? "  -> " + extra : ""}`); if (!ok) failed++; };

async function fresh(opts = {}) {
  const ctx = await browser.newContext({ viewport: opts.viewport ?? { width: 1440, height: 900 }, acceptDownloads: true });
  if (opts.fakeMetaMask) await ctx.addInitScript((acct) => {
    window.ethereum = { isMetaMask: true, _h: {}, request: async ({ method }) => { if (method === "eth_requestAccounts") return [acct]; throw new Error("unsupported " + method); },
      on(e, h) { this._h[e] = h; }, removeListener() {} };
  }, FAKE_ACCOUNT);
  if (opts.clipboard) await ctx.grantPermissions(["clipboard-read", "clipboard-write"], { origin: BASE });
  const page = await ctx.newPage();
  page.problems = [];
  page.on("pageerror", (e) => page.problems.push("pageerror: " + e.message));
  page.on("console", (m) => { if (m.type() === "error" && !m.text().includes("Failed to load resource")) page.problems.push("console.error: " + m.text()); });
  return page;
}

// 1. Home validation and routing
try {
  const p = await fresh();
  await p.goto(BASE + "/"); await p.waitForSelector(".search-card");
  await p.fill(".search-card input", "hello"); await p.click(".search-card button");
  check("home: bad input shows an error", await p.locator(".search-error.visible").count() === 1);
  await p.fill(".search-card input", "0x" + "ab".repeat(20)); await p.click(".search-card button");
  await p.waitForURL(/#\/lookup\?address=/);
  check("home: a wallet address opens Lookup with the address in the URL", p.url().includes("address=0xabab"));
  await p.goto(BASE + "/"); await p.fill(".search-card input", TX); await p.press(".search-card input", "Enter");
  await p.waitForURL(/#\/case\?tx=/, { timeout: 60000 });
  check("home: a single-liquidation tx goes straight to the case (Enter key works)", p.url().includes("log=101") && p.url().includes("user=0x46224"));
  check("home: no page errors", p.problems.length === 0, p.problems.join(" | "));
  await p.goto(BASE + "/#/learn"); await p.waitForSelector(".lx-learn");
  check("learn: starts safe, no liquidation shown", (await p.locator(".lx-learn-liq").count()) === 0);
  await p.locator(".lx-learn input[type=range]").fill("-30");
  check("learn: a 30% drop shows the liquidator taking collateral", (await p.locator(".lx-learn-liq .lx-flow-bar").count()) === 1);
  check("learn: four concept cards", (await p.locator(".lx-concepts .lx-card").count()) === 4);
} catch (e) { check('section crashed: ' + '// 1. Home validation and routing', false, String(e.message).split('\n')[0]); }

// 2. Unknown tx -> friendly 404 text, not a crash
try {
  const p = await fresh();
  await p.goto(BASE + "/"); await p.fill(".search-card input", "0x" + "ab".repeat(32)); await p.click(".search-card button");
  await p.waitForSelector(".lx-error", { timeout: 60000 });
  const txt = await p.locator(".lx-error").innerText();
  check("unknown tx: friendly not-found message", txt.includes("Không tìm thấy giao dịch"), txt.replace(/\n/g, " "));
} catch (e) { check('section crashed: ' + '// 2. Unknown tx -> friendly 404 text, not a crash', false, String(e.message).split('\n')[0]); }

// 3. Case: tabs update URL, back button, reload keeps state
try {
  const p = await fresh();
  await p.goto(`${BASE}/#/case?tx=${TX}&user=0x46224aDc611146a0Af57e097D453D93A05cad259&log=101`);
  await p.waitForSelector(".case-metrics", { timeout: 90000 });
  await p.click("text=Tài sản & dòng tiền"); await p.waitForSelector(".asset-flow-grid");
  check("case: tab is stored in the URL", p.url().includes("tab=flow"));
  await p.reload(); await p.waitForSelector(".asset-flow-grid", { timeout: 90000 });
  check("case: reload reopens the same tab", await p.locator(".asset-flow-grid").count() === 1);
  await p.click("text=So sánh V3/V4"); await p.waitForSelector(".v4-table", { timeout: 90000 });
  check("case: V4 table lists spokes", (await p.locator(".v4-table tbody tr").count()) >= 2);
  const cell = await p.locator("tr", { hasText: "Main/WETH" }).first().innerText();
  check("case: Main/WETH shows equal bonus rate but a higher total (no verdict badge)", cell.includes("ngang") && cell.includes("cao hơn") && !/V4 (KÉM|TỐT) HƠN/i.test(cell), cell.replace(/\s+/g, " "));
  check("case: no page errors", p.problems.length === 0, p.problems.join(" | "));
} catch (e) { check('section crashed: ' + '// 3. Case: tabs update URL, back button, reload keeps state', false, String(e.message).split('\n')[0]); }

// 4. Lookup with many rows: lazy figures + "compute more"
try {
  const p = await fresh();
  await p.goto(`${BASE}/#/lookup?address=0x8a8743afc23769d5b27fb22af510da3147bb9a55&window=jan2026`);
  await p.waitForSelector("table tbody tr", { timeout: 90000 });
  const rows = await p.locator("table tbody tr").count();
  check("lookup: table appears at once with all rows", rows === 45, `rows=${rows}`);
  await p.waitForFunction(() => document.querySelectorAll("table tbody tr .badge").length >= 5, null, { timeout: RPC_TIMEOUT });
  const early = await p.locator("table tbody tr .badge").count();
  check("lookup: figures arrive progressively (some rows filled)", early >= 5 && early <= 45, `badges=${early}`);
  check("lookup: a 'compute more' button is offered", await p.locator("text=Tính số liệu cho").count() === 1);
  await p.screenshot({ path: SHOTS + "/10-lookup-many.png", fullPage: false });
  // row click opens the case
  await p.locator("table tbody tr").first().click(); await p.waitForURL(/#\/case/);
  check("lookup: clicking a row opens that case", p.url().includes("tx=0x"));
  check("lookup: no page errors", p.problems.length === 0, p.problems.join(" | "));
} catch (e) { check('section crashed: ' + '// 4. Lookup with many rows: lazy figures + "compute more"', false, String(e.message).split('\n')[0]); }

// 5. Wallet export CSV
try {
  const p = await fresh();
  await p.goto(`${BASE}/#/wallet?address=0x4f962bb0ea0785c539f8ab52a17f1f873ddc355f&window=mar2026`);
  await p.waitForSelector(".metric-grid", { timeout: 90000 });
  await p.waitForFunction(() => document.querySelectorAll("table tbody tr .badge").length >= 1, null, { timeout: 90000 });
  const [dl] = await Promise.all([p.waitForEvent("download"), p.click("text=Xuất CSV")]);
  const file = SHOTS + "/export.csv"; await dl.saveAs(file);
  const csv = fs.readFileSync(file, "utf8");
  check("wallet: CSV has header and one data row with real numbers", csv.split("\n").length === 2 && csv.includes("13004487.5"), csv.split("\n")[1].slice(0, 120));
  check("wallet: single-event chart is replaced by a note", (await p.locator(".lx-chart").count()) === 0 && (await p.locator("text=Cần ít nhất 2 vụ").count()) === 1);
} catch (e) { check('section crashed: ' + '// 5. Wallet export CSV', false, String(e.message).split('\n')[0]); }

// 6. Simulate: invalid, empty spoke list, sample, preset + persistence
try {
  const p = await fresh();
  await p.goto(BASE + "/#/simulate"); await p.waitForSelector(".filter-bar");
  await p.fill(".filter-bar input", "nope"); await p.getByRole("button", { name: "Đọc vị thế" }).click();
  check("simulate: bad address is rejected in the page", await p.locator(".filter-feedback.error").count() === 1);
  await p.click("text=Thử một ví thật làm ví dụ"); await p.waitForSelector(".sim-layout", { timeout: RPC_TIMEOUT });
  await p.waitForSelector(".hf-card strong");
  const before = await p.locator(".hf-card strong").innerText();
  await p.click("text=Thế chấp −30%"); await p.waitForFunction((b) => document.querySelector(".hf-card strong")?.textContent !== b, before, { timeout: 30000 });
  const after = await p.locator(".hf-card strong").innerText();
  check("simulate: -30% preset changes the HF card", after !== before, `${before} -> ${after}`);
  check("simulate: preset is written to the URL (move=)", p.url().includes("move="), p.url());
  check("simulate: liquidation + bad-debt card appears", (await p.locator("text=Nếu bị thanh lý trong kịch bản này").count()) === 1 && (await p.locator("text=Có nợ xấu").count()) === 1);
  await p.click("text=Đặt lại"); await p.waitForFunction((a) => document.querySelector(".hf-card strong")?.textContent !== a, after, { timeout: 30000 });
  check("simulate: reset restores the safe state", (await p.locator(".hf-card div > .badge").innerText()).toUpperCase().includes("AN TOÀN"));
  const [dl] = await Promise.all([p.waitForEvent("download"), p.click("text=Xuất kịch bản")]);
  await dl.saveAs(SHOTS + "/scenario.json");
  const sc = JSON.parse(fs.readFileSync(SHOTS + "/scenario.json", "utf8"));
  check("simulate: exported scenario is valid JSON with the result", sc.spoke === "Main" && sc.result && typeof sc.result.hf_scenario === "number");
  await p.goto(BASE + "/#/simulate?address=0x" + "11".repeat(20)); await p.waitForSelector("text=không có vị thế nào", { timeout: RPC_TIMEOUT });
  check("simulate: wallet with no V4 position gets a clear message", await p.locator("text=không có vị thế nào").count() >= 1);
  check("simulate: no page errors", p.problems.length === 0, p.problems.join(" | "));
} catch (e) { check('section crashed: ' + '// 6. Simulate: invalid, empty spoke list, sample, preset + persistence', false, String(e.message).split('\n')[0]); }

// 7. MetaMask flow with a fake provider (only eth_requestAccounts is ever called)
try {
  const p = await fresh({ fakeMetaMask: true });
  await p.goto(BASE + "/"); await p.click("text=Kết nối ví"); await p.waitForSelector(".wallet-options");
  await p.click("text=MetaMask"); await p.waitForSelector(".wallet-pill", { timeout: 10000 });
  check("metamask: header shows the short address after connecting", (await p.locator(".wallet-pill").innerText()).includes("0x4622"));
  await p.click("text=Dùng địa chỉ đang chọn trong ví");
  check("metamask: search box is pre-filled with the address", (await p.locator(".search-card input").inputValue()) === FAKE_ACCOUNT);
  await p.click(".wallet-pill"); await p.click("text=Quên địa chỉ này");
  check("metamask: 'forget' removes the pill", await p.locator(".wallet-pill").count() === 0);
} catch (e) { check('section crashed: ' + '// 7. MetaMask flow with a fake provider (only eth_requestAccounts is ever called)', false, String(e.message).split('\n')[0]); }

// 8. API down -> readable error with retry
try {
  const p = await fresh();
  await p.route("**/api/case**", (r) => r.abort());
  await p.goto(`${BASE}/#/case?tx=${TX}&user=0x46224aDc611146a0Af57e097D453D93A05cad259&log=101`);
  await p.waitForSelector(".lx-error", { timeout: 20000 });
  const t = await p.locator(".lx-error").innerText();
  check("api down: friendly message and a retry button", t.includes("Không kết nối được máy chủ") && t.includes("Thử lại"), t.replace(/\n/g, " ").slice(0, 120));
  await p.unroute("**/api/case**"); await p.click("text=Thử lại"); await p.waitForSelector(".case-metrics", { timeout: 90000 });
  check("api down: retry recovers", await p.locator(".case-metrics").count() === 1);
} catch (e) { check('section crashed: ' + '// 8. API down -> readable error with retry', false, String(e.message).split('\n')[0]); }

// 9. Mobile layout
try {
  const p = await fresh({ viewport: { width: 390, height: 844 } });
  await p.goto(`${BASE}/#/case?tx=${TX}&user=0x46224aDc611146a0Af57e097D453D93A05cad259&log=101`);
  await p.waitForSelector(".lx-chart", { timeout: 90000 });
  const overflow = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check("mobile: no horizontal page overflow", overflow <= 1, `overflow=${overflow}px`);
  await p.screenshot({ path: SHOTS + "/11-mobile-case.png", fullPage: true });
  await p.goto(BASE + "/"); await p.waitForSelector(".event-card");
  const o2 = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check("mobile: home has no horizontal overflow", o2 <= 1, `overflow=${o2}px`);
} catch (e) { check('section crashed: ' + '// 9. Mobile layout', false, String(e.message).split('\n')[0]); }


// 10. Evidence: what a reader can verify without trusting this tool
try {
  const U = "0x46224aDc611146a0Af57e097D453D93A05cad259";
  const p = await fresh({ clipboard: true });
  await p.goto(`${BASE}/#/case?tx=${TX}&user=${U}&log=101`);
  await p.waitForSelector(".case-metrics", { timeout: 90000 });
  await p.waitForSelector(".cause-card", { timeout: 90000 });
  check("evidence: the cause names the asset whose price moved", (await p.locator(".cause-card").innerText()).includes("LINK"));
  // 2026-10-24: Summary is now a 4-step story; the rule scale and the outside quotes moved into closed <details>.
  check("story: a one-sentence summary opens the case", (await p.locator(".lx-story-lead").first().innerText()).includes("bị lấy"));
  check("story: four numbered steps", (await p.locator(".lx-story > .lx-step").count()) === 4);
  check("story: seized collateral is drawn as a stacked bar", (await p.locator(".lx-flow-bar rect").count()) >= 2);
  check("glossary: terms carry a tooltip", (await p.locator(".lx-term [role=tooltip]").count()) > 0);
  await p.click("summary:has-text('Chi tiết số liệu')");
  await p.waitForSelector(".lx-scale", { timeout: 90000 });
  check("rule: the scale shows the actual repayment as ~100% of the maximum", (await p.locator(".lx-scale-block").innerText()).includes("100,00%"));
  await p.click("summary:has-text('Lưu ý & giả định')");
  await p.waitForSelector(".lx-quotes", { timeout: 60000 });
  check("perspectives: three external sources with working links", (await p.locator(".lx-quotes a[href^='https://']").count()) === 3);
  check("perspectives: Aave Labs quote is verbatim", (await p.locator(".lx-quotes").innerText()).includes("The fixed close factor means that borrowers are often over-liquidated."));
  await p.click("text=Tài sản & dòng tiền"); await p.waitForSelector(".lx-parties", { timeout: 60000 });
  const parties = await p.locator(".lx-parties").innerText();
  check("parties: borrower, liquidator and protocol are all shown, with gas", ["Người vay", "Người thanh lý", "Giao thức Aave", "Phí gas"].every((t) => parties.includes(t)));

  await p.click("button[role=tab]:has-text('Kiểm chứng')"); await p.waitForSelector(".lx-claims", { timeout: 60000 });
  await p.waitForSelector(".lx-sidebyside", { timeout: 60000 });
  const kinds = await p.locator(".lx-claims .badge").allInnerTexts();
  check("evidence: every kind of statement is labelled", ["ĐỌC TỪ CHAIN", "SUY RA BẰNG CÔNG THỨC", "GIẢ ĐỊNH"].every((k) => kinds.some((t) => t.toUpperCase().includes(k))), [...new Set(kinds)].join(" | "));
  check("evidence: our health factor equals the contract's, shown digit for digit", (await p.locator(".lx-sidebyside").innerText()).toLowerCase().includes("trùng từng chữ số"));
  const legs = await p.locator("#ev-event tbody .badge").allInnerTexts();
  check("evidence: all three token transfers match the event", legs.length === 3 && legs.every((t) => t.toUpperCase().includes("TRÙNG")), legs.join(","));

  await p.locator(".lx-claims button:has-text('Xem')").first().click(); await p.waitForTimeout(600);
  check("evidence: jump links scroll and do NOT break the hash router", p.url().includes("#/case?") && !p.url().includes("ev-"), p.url().slice(-40));

  const copyBtn = p.locator("#ev-commands .lx-cmd-row button").first();
  await copyBtn.scrollIntoViewIfNeeded(); await copyBtn.click();
  const copied = await p.evaluate(() => navigator.clipboard.readText());
  const shown = await p.locator("#ev-commands .lx-cmd pre").first().innerText();
  check("evidence: the copy button copies exactly the command shown", copied === shown && copied.startsWith("cast "), copied.slice(0, 60));

  // An independent JavaScript implementation recomputes the health factor from the raw strings only.
  const ev = await (await fetch(`${BASE}/api/case/evidence?tx=${TX}&user=${U}&log_index=101`)).json();
  const RAY = 10n ** 27n, WAD = 10n ** 18n;
  let weighted = 0n, debt = 0n;
  for (const r of ev.ledger.rows) {
    const scaled = BigInt(r.scaled.raw), index = BigInt(r.index.raw), price = BigInt(r.price.tx_raw), unit = 10n ** BigInt(r.decimals);
    if (r.role === "collateral") weighted += ((scaled * index) / RAY) * price / unit * BigInt(r.threshold.bps);
    else { const bal = (scaled * index + RAY - 1n) / RAY; debt += (bal * price + unit - 1n) / unit; }
  }
  const hfRaw = ((weighted * WAD + debt / 2n) / debt) / 10000n;
  check("evidence: BigInt recomputation from the raw ledger equals the reported health factor exactly", hfRaw.toString() === ev.ledger.totals.hf_raw, `${hfRaw} vs ${ev.ledger.totals.hf_raw}`);
  check("evidence: LINK price moved in the block, USDC and WETH did not",
    ev.prices.changed_symbols.length === 1 && ev.prices.changed_symbols[0] === "LINK", ev.prices.changed_symbols.join(","));

  await p.click("button[role=tab]:has-text('So sánh V3/V4')"); await p.waitForSelector(".v4-table", { timeout: 90000 });
  const v4 = (await p.locator(".v4-comparison").innerText()).toLowerCase();
  check("v4: no better/worse verdict, several measures instead", !v4.includes("v4 tốt hơn") && !v4.includes("v4 kém hơn") && v4.includes("tỉ lệ thưởng") && v4.includes("hệ số sau thanh lý"));
  check("v4: the summary says when the measures disagree", v4.includes("các thước đo cho kết quả khác nhau"));
  check("v4: a headline sentence and a V3->V4 dot plot sit above the table", (await p.locator(".v4-comparison .lx-story-lead").count()) === 1 && (await p.locator(".lx-dotplot-row").count()) >= 1);
  check("evidence: no page errors", p.problems.length === 0, p.problems.join(" | "));
} catch (e) { check("section crashed: 10. evidence", false, String(e.message).split("\n")[0]); }

// 10b. Readability: text size, tables that must not hide columns, inputs that must show a whole address
try {
  const U = "0x46224aDc611146a0Af57e097D453D93A05cad259";
  const p = await fresh();
  await p.goto(`${BASE}/#/case?tx=${TX}&user=${U}&log=101&tab=evidence`);
  await p.waitForSelector(".lx-ledger", { timeout: 90000 });
  const small = await p.evaluate(() => {
    let total = 0, below13 = 0, below12 = 0;
    const w = document.createTreeWalker(document.querySelector("main"), NodeFilter.SHOW_TEXT);
    for (let n; (n = w.nextNode()); ) {
      const s = n.textContent.trim(); if (!s) continue;
      const fs = parseFloat(getComputedStyle(n.parentElement).fontSize);
      total += s.length; if (fs < 13) below13 += s.length; if (fs < 12) below12 += s.length;
    }
    return { share: below13 / total, below12 };
  });
  check("readability: no text under 12px on the evidence tab", small.below12 === 0, `${small.below12} chars`);
  check("readability: under 15% of the evidence text is below 13px", small.share < 0.15, `${(small.share * 100).toFixed(1)}%`);
  const clipped = await p.evaluate(() => [...document.querySelectorAll(".lx-evidence .table-wrap")].map((w) => w.scrollWidth - w.clientWidth));
  check("readability: no evidence table hides a column behind a horizontal scroll", clipped.length >= 3 && clipped.every((d) => d <= 1), clipped.join(","));
  const wrapped = await p.evaluate(() => [...document.querySelectorAll(".lx-ledger td.lx-mono")].filter((td) => getComputedStyle(td).whiteSpace !== "nowrap").length);
  check("readability: raw integers in the ledger are never broken across lines", wrapped === 0, `${wrapped} cells`);
  const total = await p.evaluate(() => { const r = document.querySelector(".lx-ledger tfoot td:last-child").getBoundingClientRect(), h = document.querySelector(".lx-ledger thead th:last-child").getBoundingClientRect(); return Math.abs(r.left - h.left); });
  check("readability: the totals row lines up with its column", total < 2, `${total}px`);
  for (const [name, url] of [["wallet", `/#/wallet?address=${U}&window=jan2026`], ["simulate", `/#/simulate?address=0xdcb1f9dff7860a9f4df3f3eb944a9a74c6fb42b6`]]) {
    await p.goto(BASE + url); await p.waitForSelector(".filter-bar input.field", { timeout: 30000 });
    const cut = await p.evaluate(() => { const i = document.querySelector(".filter-bar input.field"); return i.scrollWidth - i.clientWidth; });
    check(`readability: the ${name} address box shows the whole address`, cut <= 0, `${cut}px hidden`);
  }
  check("readability: no page errors", p.problems.length === 0, p.problems.join(" | "));
} catch (e) { check("section crashed: 10b. readability", false, String(e.message).split("\n")[0]); }

// 11. Evidence on a phone and the V4 wallet verification panel
try {
  const m = await fresh({ viewport: { width: 390, height: 844 } });
  await m.goto(`${BASE}/#/case?tx=${TX}&user=0x46224aDc611146a0Af57e097D453D93A05cad259&log=101&tab=evidence`);
  await m.waitForSelector(".lx-claims", { timeout: 90000 }); await m.waitForSelector(".lx-sidebyside", { timeout: 60000 });
  const pageOverflow = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check("mobile: the evidence tab does not overflow the page", pageOverflow <= 1, `overflow=${pageOverflow}px`);
  await m.screenshot({ path: SHOTS + "/evidence-mobile.png", fullPage: true });

  const v = await fresh();
  await v.goto(BASE + "/#/simulate?address=0xdcb1f9dff7860a9f4df3f3eb944a9a74c6fb42b6");
  await v.waitForSelector(".sim-layout", { timeout: RPC_TIMEOUT });
  const panel = v.locator(".lx-section", { hasText: "KIỂM CHỨNG VÍ NÀY" });
  const equal = await panel.locator("tbody .badge").allInnerTexts();
  check("v4 wallet: the spoke's health factor, debt and collateral match ours digit for digit", equal.length === 3 && equal.every((t) => t.toUpperCase().includes("TRÙNG")), equal.join(","));
  await panel.locator("summary:has-text('Lệnh để tự đọc lại')").click();
  const cmds = await panel.locator(".lx-cmd pre").allInnerTexts();
  check("v4 wallet: commands read the spoke at the block shown", cmds.length >= 3 && cmds.every((c) => c.startsWith("cast call ") && /--block \d+/.test(c)), `${cmds.length} commands`);
  check("v4 wallet: no page errors", v.problems.length === 0, v.problems.join(" | "));
} catch (e) { check("section crashed: 11. mobile and v4 verification", false, String(e.message).split("\n")[0]); }

// 12a. Stress test (không cần LLM): vị thế mẫu + kịch bản 10/2025, rồi nút "Hỏi Copilot" mang ngữ cảnh sang Chat
try {
  const p = await fresh();
  await p.goto(BASE + "/#/stress"); await p.waitForSelector(".sx-controls");
  await p.click("text=Dùng vị thế mẫu");
  await p.getByRole("button", { name: "Đợt sập 10/2025" }).click();
  await p.waitForSelector(".sx-chart", { timeout: RPC_TIMEOUT });
  check("stress: the HF chart is drawn", (await p.locator(".sx-chart svg").count()) >= 1);
  const ev = (await p.locator(".sx-events").count()) + (await p.locator("text=không bị thanh lý lần nào").count());
  check("stress: an events table (or the 'never liquidated' line) is shown", ev >= 1);
  const miss = await p.locator(".sx-missing").innerText();
  check("stress: the line says what % of position value has no price path", /\d+(,\d+)?\s*%/.test(miss) && miss.includes("không có đường giá"), miss.replace(/\s+/g, " ").slice(0, 100));
  check("stress: every run is labelled (assumed/derived badge)", (await p.locator(".lx-legend .badge").count()) >= 1);
  check("stress: URL keeps sample and scenario", p.url().includes("sample=") && p.url().includes("scenario=oct2025"), p.url());
  check("stress: no page errors", p.problems.length === 0, p.problems.join(" | "));
  await p.getByRole("button", { name: "Hỏi Copilot về kết quả này" }).click();
  await p.waitForSelector(".cx-context");
  check("stress -> chat: URL carries from=stress&sample&scenario", p.url().includes("#/chat") && p.url().includes("from=stress") && p.url().includes("sample=") && p.url().includes("scenario=oct2025"), p.url());
  check("stress -> chat: the 'Đang hỏi về' card is shown", (await p.locator(".cx-context").innerText()).includes("Đang hỏi về"));
} catch (e) { check("section crashed: 12a. stress", false, String(e.message).split("\n")[0]); }

// 12b. Chat với /api/chat bị chặn bằng page.route (không gọi LLM thật). Schema theo src/liqex/api/copilot_routes.py.
const FAKE_FACT = { id: "f1", label: "Hệ số an toàn", value: 1.234, unit: "hf", kind: "observed", source: { tool: "get_v4_position", contract: null, method: null } };
const fakeChat = (extra = {}) => ({
  answer: "Hệ số an toàn của ví là {{f1}}, còn cách mức thanh lý một đoạn.\n\nChỉ là thông tin tham khảo.",
  facts: [FAKE_FACT],
  links: [{ label: "Mở trong Mô phỏng V4", path: "/simulate", params: { address: "0x" + "ab".repeat(20), spoke: "Main" } }],
  tool_calls: [{ name: "get_v4_position", args: { address: "0x" + "ab".repeat(20), spoke: "Main" }, ok: true, ms: 5 }],
  usage: { prompt_tokens: 10, completion_tokens: 10, rounds: 1 },
  model: "fake-model", grounding: { ok: true, ungrounded: [] }, hidden: false, warning: null,
  disclaimer: "Chỉ là thông tin tham khảo.", ...extra,
});
try {
  const p = await fresh();
  let mode = "ok";
  await p.route("**/api/chat", (r) => {
    if (mode === "503") return r.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ error: { code: "llm_unavailable", message: "x" } }) });
    return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(mode === "hidden" ? fakeChat({ hidden: true, warning: "Có số không truy được về dữ liệu.", links: [] }) : fakeChat()) });
  });
  const ask = async (q) => { await p.fill(".cx-form textarea", q); await p.keyboard.press("Enter"); };
  await p.goto(BASE + "/#/chat"); await p.waitForSelector(".cx-form");
  await ask("Ví này thế nào?");
  await p.waitForSelector(".cx-bot");
  check("chat: the figure chip is shown", (await p.locator(".cx-chip").count()) >= 1 && (await p.locator(".cx-chip").first().innerText()).includes("1,23"));
  await p.locator(".cx-chips .cx-chip").first().click();
  check("chat: clicking a chip shows its source", (await p.locator(".cx-detail").innerText()).includes("get_v4_position"));
  await p.getByRole("button", { name: "Mở trong Mô phỏng V4" }).click();
  await p.waitForFunction(() => location.hash.startsWith("#/simulate"));
  check("chat: the link opens #/simulate with address and spoke", p.url().includes("address=0x" + "ab".repeat(20)) && p.url().includes("spoke=Main"), p.url());
  await p.goto(BASE + "/#/chat"); await p.waitForSelector(".cx-form");
  mode = "hidden"; await ask("Câu hỏi bị ẩn");
  await p.waitForSelector(".cx-table");
  const hid = await p.locator(".cx-bot").last().innerText();
  check("chat: hidden answer shows a warning and the facts table", hid.includes("bị ẩn") && (await p.locator(".cx-table tbody tr").count()) === 1 && hid.includes("Hệ số an toàn"));
  mode = "503"; await ask("Câu hỏi lỗi");
  await p.waitForSelector(".lx-error");
  check("chat: a 503 shows a Vietnamese error, no crash", (await p.locator(".lx-error").innerText()).includes("Copilot chưa sẵn sàng") && (await p.locator(".cx-form").count()) === 1);
  check("chat: no page errors", p.problems.length === 0, p.problems.join(" | "));
} catch (e) { check("section crashed: 12b. chat (mocked)", false, String(e.message).split("\n")[0]); }

// 12c. Simulate -> Chat: nút mang kịch bản (address, move) sang Chat
try {
  const p = await fresh();
  await p.goto(BASE + "/#/simulate"); await p.waitForSelector(".filter-bar");
  await p.click("text=Thử một ví thật làm ví dụ"); await p.waitForSelector(".sim-layout", { timeout: RPC_TIMEOUT });
  await p.waitForSelector(".hf-card strong");
  await p.click("text=Thế chấp −30%"); await p.waitForFunction(() => location.hash.includes("move="), null, { timeout: 30000 });
  await p.getByRole("button", { name: "Hỏi Copilot về kịch bản này" }).click();
  await p.waitForSelector(".cx-context");
  const u = p.url();
  check("simulate -> chat: URL carries from=simulate, address and move", u.includes("#/chat") && u.includes("from=simulate") && /address=0x[0-9a-fA-F]{40}/.test(u) && u.includes("move="), u);
  check("simulate -> chat: the 'Đang hỏi về' card is shown", (await p.locator(".cx-context").innerText()).includes("Đang hỏi về"));
  check("simulate -> chat: no page errors", p.problems.length === 0, p.problems.join(" | "));
} catch (e) { check("section crashed: 12c. simulate -> chat", false, String(e.message).split("\n")[0]); }

// 12d. Thanh điều hướng có 'Stress test' và 'Hỏi Copilot'; điện thoại 390px không tràn ngang
try {
  const p = await fresh();
  await p.goto(BASE + "/"); await p.waitForSelector(".topbar");
  const nav = await p.locator(".topbar nav").innerText();
  check("nav: has 'Stress test' and 'Hỏi Copilot'", nav.includes("Stress test") && nav.includes("Hỏi Copilot"), nav.replace(/\n/g, " | "));
  const m = await fresh({ viewport: { width: 390, height: 844 } });
  for (const hash of ["/", "/stress", "/chat"]) {
    await m.goto(BASE + "/#" + hash); await m.waitForSelector(".topbar");
    const o = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    check(`nav: 390px ${hash} has no horizontal overflow`, o <= 1, `overflow=${o}px`);
  }
  await m.goto(BASE + "/#/chat"); await m.screenshot({ path: SHOTS + "/chat-mobile.png" });
  check("nav: no page errors", p.problems.length === 0 && m.problems.length === 0, [...p.problems, ...m.problems].join(" | "));
} catch (e) { check("section crashed: 12d. nav + mobile", false, String(e.message).split("\n")[0]); }

console.log(failed === 0 ? "\nALL PASSED" : `\n${failed} FAILED`);
await browser.close();
process.exit(failed ? 1 : 0);
