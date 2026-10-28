// Run with `npm test`. Kiểm hàm thuần của trang Chat: context từ URL, href, chip số, markdown.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  blockOf,
  contextFromParams,
  describeContext,
  factSourceText,
  formatFactValue,
  linkHref,
  linkTarget,
  parseInline,
  parseMarkdown,
  parseMoves,
  safeEtherscan,
  splitFactRefs,
} from "./chatContext.ts";

const ADDR = "0xdcb1f9dff7860a9f4df3f3eb944a9a74c6fb42b6";
const TX = "0x938df4dd32ef79315d915e25665a96294bdb34d4daabeb608ecbea31c6e4ef5f";

describe("contextFromParams", () => {
  it("không có tham số hợp lệ thì trả undefined", () => {
    assert.equal(contextFromParams({}), undefined);
    assert.equal(contextFromParams({ foo: "bar", address: "0x123" }), undefined);
  });
  it("đọc ví, spoke, block, nguồn trang", () => {
    const c = contextFromParams({ from: "simulate", address: ADDR, spoke: "Main", block: "26170919" });
    assert.deepEqual(c, { from: "simulate", address: ADDR, spoke: "Main", block: 26170919 });
  });
  it("bỏ địa chỉ và tx sai định dạng", () => {
    const c = contextFromParams({ address: "0xabc", tx: "0x12", user: ADDR + "ff", spoke: "Main" });
    assert.deepEqual(c, { spoke: "Main" });
  });
  it("đọc tx, user, log", () => {
    const c = contextFromParams({ tx: TX, user: ADDR, log: "101" });
    assert.deepEqual(c, { tx: TX, user: ADDR, log: 101 });
  });
  it("bỏ nguồn trang lạ, block 0 hoặc không phải số", () => {
    assert.equal(contextFromParams({ from: "evil" }), undefined);
    assert.equal(contextFromParams({ block: "0" }), undefined);
    assert.equal(contextFromParams({ block: "12abc", log: "-1" }), undefined);
  });
  it("target nằm trong 1–3, ngoài khoảng thì bỏ", () => {
    assert.deepEqual(contextFromParams({ target: "1.5" }), { target: 1.5 });
    assert.equal(contextFromParams({ target: "0.5" }), undefined);
    assert.equal(contextFromParams({ target: "abc" }), undefined);
  });
  it("scenario và sample chỉ nhận mã an toàn", () => {
    assert.deepEqual(contextFromParams({ scenario: "oct2025", sample: "eth_usdc_hf15" }), {
      scenario: "oct2025",
      sample: "eth_usdc_hf15",
    });
    assert.equal(contextFromParams({ scenario: "../x", sample: "A B" }), undefined);
  });
  it("move biến thành moves", () => {
    assert.deepEqual(contextFromParams({ move: "2:-20" })?.moves, [{ reserve_id: 2, pct: -20 }]);
  });
});

describe("parseMoves", () => {
  it("nhận pct trần và reserveId:pct, nhiều mục cách nhau dấu phẩy", () => {
    assert.deepEqual(parseMoves("-20"), [{ pct: -20 }]);
    assert.deepEqual(parseMoves("0:-20,1:10.5"), [
      { reserve_id: 0, pct: -20 },
      { reserve_id: 1, pct: 10.5 },
    ]);
  });
  it("bỏ mục sai và pct ngoài khoảng -95..500", () => {
    assert.deepEqual(parseMoves("x:-20,3:abc,-96,501,1:2:3"), []);
    assert.deepEqual(parseMoves("-95,500"), [{ pct: -95 }, { pct: 500 }]);
    assert.deepEqual(parseMoves(undefined), []);
  });
  it("tối đa 8 mục", () => {
    assert.equal(parseMoves("1,2,3,4,5,6,7,8,9,10").length, 8);
  });
});

describe("linkHref / linkTarget", () => {
  it("dựng #path?query và mã hóa giá trị", () => {
    assert.equal(linkHref({ path: "/simulate", params: { address: ADDR, spoke: "Main" } }), `#/simulate?address=${ADDR}&spoke=Main`);
    assert.equal(linkHref({ path: "/stress", params: { scenario: "a b&c" } }), "#/stress?scenario=a+b%26c");
  });
  it("path ngoài danh sách trắng bị từ chối", () => {
    assert.equal(linkHref({ path: "/chat", params: {} }), null);
    assert.equal(linkHref({ path: "https://evil.example", params: {} }), null);
    assert.equal(linkTarget({ path: "/x", params: {} }), null);
  });
  it("không params thì không có dấu ?", () => {
    assert.equal(linkHref({ path: "/case", params: {} }), "#/case");
    assert.deepEqual(linkTarget({ path: "/case", params: { tx: TX, log: "" } }), { path: "/case", params: { tx: TX } });
  });
});

describe("chip số", () => {
  it("định dạng theo đơn vị như máy chủ", () => {
    assert.equal(formatFactValue({ value: 1.23456, unit: "hf" }), "1,23456");
    assert.equal(formatFactValue({ value: 62304.77, unit: "usd" }), "$62.304,77");
    assert.equal(formatFactValue({ value: -20, unit: "pct" }), "-20,00%");
    assert.equal(formatFactValue({ value: 0.5, unit: "token" }), "0,50000");
    assert.equal(formatFactValue({ value: 26170919, unit: "block" }), "26.170.919");
    assert.equal(formatFactValue({ value: 50, unit: "bps" }), "50 bps");
    assert.equal(formatFactValue({ value: "2026-02-02T06:09:00Z", unit: "date" }), "02/02/2026 · 06:09 UTC");
  });
  it("nguồn gồm công cụ, hợp đồng, hàm, block", () => {
    const s = { tool: "get_positions", contract: "0xAbC", method: "getUserAccountData" };
    assert.equal(factSourceText({ source: s }, 26170919), "Công cụ get_positions · hợp đồng 0xAbC · hàm getUserAccountData · block 26.170.919");
    assert.equal(factSourceText({ source: { tool: "t", contract: null, method: null } }), "Công cụ t");
  });
  it("blockOf lấy block từ tool call đúng tên", () => {
    const calls = [{ name: "a", args: { block: 5 } }, { name: "b", args: { block: 7 } }];
    assert.equal(blockOf(calls, "b"), 7);
    assert.equal(blockOf(calls, "c"), null);
  });
  it("splitFactRefs tách placeholder còn sót", () => {
    assert.deepEqual(splitFactRefs("HF {{f3}} và {{ f12 }}."), [
      { type: "text", value: "HF " },
      { type: "fact", value: "f3" },
      { type: "text", value: " và " },
      { type: "fact", value: "f12" },
      { type: "text", value: "." },
    ]);
  });
});

describe("describeContext", () => {
  it("rỗng khi không có context, đủ dòng khi có", () => {
    assert.deepEqual(describeContext(undefined), []);
    const rows = describeContext({ from: "simulate", spoke: "Main", moves: [{ pct: -20 }] });
    assert.deepEqual(rows, [
      { label: "Từ trang", value: "Mô phỏng V4" },
      { label: "Spoke", value: "Main" },
      { label: "Giá thay đổi", value: "-20,0%" },
    ]);
  });
});

describe("markdown tối thiểu", () => {
  it("đoạn, đậm và danh sách", () => {
    const b = parseMarkdown("Mở đầu **quan trọng**.\n\n- một\n- hai\n\n1. x\n2. y");
    assert.equal(b.length, 3);
    assert.deepEqual(b[0], {
      type: "p",
      inline: [
        { type: "text", text: "Mở đầu " },
        { type: "bold", text: "quan trọng" },
        { type: "text", text: "." },
      ],
    });
    assert.equal(b[1].type === "ul" && b[1].items.length, 2);
    assert.equal(b[2].type, "ol");
  });
  it("chỉ etherscan.io qua https mới thành link", () => {
    assert.equal(safeEtherscan(`https://etherscan.io/tx/${TX}`), `https://etherscan.io/tx/${TX}`);
    assert.equal(safeEtherscan("https://etherscan.io.evil.com/x"), null);
    assert.equal(safeEtherscan("http://etherscan.io/x"), null);
    assert.equal(safeEtherscan("https://user@etherscan.io/x"), null);
    assert.equal(safeEtherscan("javascript:alert(1)"), null);
  });
  it("link ngoài danh sách giữ là chữ thường; HTML không được diễn giải", () => {
    const i = parseInline("[xem](https://evil.example/a) và <b>x</b> https://etherscan.io/address/0x1");
    assert.equal(i.filter((p) => p.type === "link").length, 1);
    assert.ok(i.some((p) => p.type === "text" && p.text.includes("<b>x</b>")));
  });
});
