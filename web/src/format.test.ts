// Run with `npm test` (Node's built-in runner; Node 22.18+ strips the types itself).
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  DASH,
  amount,
  changePct,
  dateSpan,
  dateTime,
  excessLevel,
  exact,
  hf,
  isAddress,
  isTx,
  num,
  pct,
  shortAddr,
  signedPctText,
  times,
  usd,
  usdShort,
} from "./format.ts";

// Window start/end exactly as the API serves them (UTC times of the first and last block).
const WINDOWS = {
  oct2025: ["2025-10-09T00:00:11Z", "2025-10-11T23:59:59Z"],
  dec2025: ["2025-12-01T00:00:11Z", "2025-12-06T23:59:59Z"],
  jan2026: ["2026-01-31T00:00:11Z", "2026-02-06T00:00:11Z"],
  mar2026: ["2026-03-10T10:59:59Z", "2026-03-10T16:00:35Z"],
};

describe("dateSpan", () => {
  it("same month", () => assert.equal(dateSpan(...(WINDOWS.oct2025 as [string, string])), "09–11/10/2025"));
  it("same month, ends late on the last day", () => assert.equal(dateSpan(...(WINDOWS.dec2025 as [string, string])), "01–06/12/2025"));
  it("across a month boundary", () => assert.equal(dateSpan(...(WINDOWS.jan2026 as [string, string])), "31/01–06/02/2026"));
  it("inside one day shows the time span", () => assert.equal(dateSpan(...(WINDOWS.mar2026 as [string, string])), "10/03/2026 · 10:59–16:00 UTC"));
  it("across a year boundary", () => assert.equal(dateSpan("2025-12-30T00:00:00Z", "2026-01-02T12:00:00Z"), "30/12/2025–02/01/2026"));
  it("an end exactly at midnight belongs to the previous day", () => assert.equal(dateSpan("2026-02-01T00:00:00Z", "2026-02-04T00:00:00Z"), "01–03/02/2026"));
});

describe("dateTime", () => {
  it("is UTC, zero-padded, day first", () => assert.equal(dateTime("2026-02-01T23:09:59Z"), "01/02/2026 · 23:09 UTC"));
  it("does not shift with the machine's time zone", () => assert.equal(dateTime("2026-01-01T00:00:00Z"), "01/01/2026 · 00:00 UTC"));
});

describe("numbers (vi-VN: dot for thousands, comma for decimals)", () => {
  it("usd", () => assert.equal(usd(2966.89384847), "$2.966,89"));
  it("usd with no decimals", () => assert.equal(usd(1234.5, 0), "$1.235"));
  it("null becomes a dash, never 'NaN' or 'null'", () => {
    for (const f of [num, usd, hf, pct, times, amount, usdShort]) assert.equal(f(null), DASH);
    assert.equal(hf(undefined), DASH);
  });
  it("health factor keeps five decimals", () => assert.equal(hf(0.9997663621999989), "0,99977"));
  it("times", () => assert.equal(times(274.9983), "275,0×"));
  it("pct", () => assert.equal(pct(4.99), "4,99%"));
  it("usdShort", () => {
    assert.equal(usdShort(112377425.46), "$112,4M");
    assert.equal(usdShort(5540081.47), "$5,5M");
    assert.equal(usdShort(25000), "$25,0K");
    assert.equal(usdShort(950), "$950");
  });
  it("amount scales its precision to the size", () => {
    assert.equal(amount(59354.595972), "59.354,60");
    assert.equal(amount(27.84608), "27,8461");
    assert.equal(amount(0.01493034), "0,01493");
    assert.equal(amount(0.000123), "0,000123");
  });
});

describe("input checks", () => {
  const tx = "0x" + "ab".repeat(32);
  const addr = "0x" + "AB".repeat(20);
  it("tx hash", () => {
    assert.ok(isTx(tx) && isTx(`  ${tx}  `));
    assert.ok(!isTx(addr) && !isTx("0x12") && !isTx(tx + "0"));
  });
  it("address", () => {
    assert.ok(isAddress(addr) && isAddress(` ${addr} `));
    assert.ok(!isAddress(tx) && !isAddress("vitalik.eth") && !isAddress("0x" + "g".repeat(40)));
  });
  it("shortAddr", () => assert.equal(shortAddr("0x46224aDc611146a0Af57e097D453D93A05cad259"), "0x4622…d259"));
});

describe("excessLevel", () => {
  it("not reachable means insolvent whatever the ratio", () => assert.equal(excessLevel(false, 50), "insolvent"));
  it("thresholds", () => {
    assert.equal(excessLevel(true, 275), "high");
    assert.equal(excessLevel(true, 10), "high");
    assert.equal(excessLevel(true, 9.99), "some");
    assert.equal(excessLevel(true, 1.05), "some");
    assert.equal(excessLevel(true, 1.04), "tight");
    assert.equal(excessLevel(true, null), "tight");
  });
});

describe("exact (digit for digit, no floating point)", () => {
  it("keeps every digit of a 6-decimal token amount", () => assert.equal(exact("59354595972", 6), "59.354,595972"));
  it("keeps all 18 digits of a WAD health factor", () => assert.equal(exact("999766362199999028", 18), "0,999766362199999028"));
  it("a number above 2**53 loses nothing", () => assert.equal(exact("1058622038444905205058795059", 27), "1,058622038444905205058795059"));
  it("pads small values", () => assert.equal(exact("5", 6), "0,000005"));
  it("exactly one", () => assert.equal(exact("1000000000000000000", 18), "1,000000000000000000"));
  it("no decimals", () => assert.equal(exact("1234567", 0), "1.234.567"));
  it("negative values", () => assert.equal(exact("-1500", 3), "-1,500"));
  it("anything that is not an integer string is a dash, never NaN", () => {
    for (const bad of [null, undefined, "", "1.5", "abc", "0x10"]) assert.equal(exact(bad as string, 6), DASH);
  });
  it("a float would have been wrong here", () => assert.notEqual(String(Number("999766362199999028")), "999766362199999028"));
});

describe("changePct", () => {
  it("computes the move", () => assert.ok(Math.abs((changePct(9.36701, 9.2544) as number) - -1.2025) < 0.001));
  it("is null without a base or a previous value", () => {
    assert.equal(changePct(null, 1), null);
    assert.equal(changePct(0, 1), null);
    assert.equal(changePct(1, undefined), null);
  });
});

describe("signedPctText", () => {
  it("uses a real minus sign and an explicit plus", () => {
    assert.equal(signedPctText(-1.2025), "−1,20%");
    assert.equal(signedPctText(0.5), "+0,50%");
    assert.equal(signedPctText(0), "0,00%");
  });
  it("is a dash for missing or non-finite values", () => {
    assert.equal(signedPctText(null), DASH);
    assert.equal(signedPctText(Number.NaN), DASH);
  });
});
