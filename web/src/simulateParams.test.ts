// Run with `npm test`.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { parseMoves, parseTarget, restrictMoves, serializeMoves } from "./simulateParams.ts";

describe("parseMoves", () => {
  it("reads several reserveId:pct pieces", () => {
    assert.deepEqual(parseMoves("3:-20,5:10"), { 3: -20, 5: 10 });
  });
  it("returns nothing for empty or missing input", () => {
    assert.deepEqual(parseMoves(undefined), {});
    assert.deepEqual(parseMoves(""), {});
  });
  it("skips malformed pieces but keeps the good ones", () => {
    assert.deepEqual(parseMoves("abc,3:-20,:5,7:,x:y,4:12"), { 3: -20, 4: 12 });
  });
  it("skips percents outside the slider range", () => {
    assert.deepEqual(parseMoves("1:-81,2:101,3:-80,4:100"), { 3: -80, 4: 100 });
  });
  it("drops zero moves and lets the last duplicate win", () => {
    assert.deepEqual(parseMoves("1:0,2:5,2:-5"), { 2: -5 });
    assert.deepEqual(parseMoves("2:5,2:0"), {});
  });
  it("accepts decimals, plus signs and spaces", () => {
    assert.deepEqual(parseMoves(" 1 : +2.5 , 2:-0.5"), { 1: 2.5, 2: -0.5 });
  });
  it("rejects negative or fractional reserve ids and non-finite numbers", () => {
    assert.deepEqual(parseMoves("-1:5,1.5:5,2:NaN,3:Infinity"), {});
  });
});

describe("serializeMoves", () => {
  it("sorts by reserve id and omits zero moves", () => {
    assert.equal(serializeMoves({ 5: 10, 3: -20, 4: 0 }), "3:-20,5:10");
  });
  it("gives an empty string when nothing moved", () => {
    assert.equal(serializeMoves({}), "");
    assert.equal(serializeMoves({ 1: 0 }), "");
  });
  it("round-trips with parseMoves", () => {
    const m = { 2: -30, 9: 15.5 };
    assert.deepEqual(parseMoves(serializeMoves(m)), m);
  });
});

describe("parseTarget", () => {
  it("normalises numbers and rejects the rest", () => {
    assert.equal(parseTarget("1.2"), "1.2");
    assert.equal(parseTarget("1.20"), "1.2");
    assert.equal(parseTarget("2"), "2.0");
    assert.equal(parseTarget("1"), "1.0");
    assert.equal(parseTarget("0.9"), null);
    assert.equal(parseTarget("5.1"), null);
    assert.equal(parseTarget("abc"), null);
    assert.equal(parseTarget(""), null);
    assert.equal(parseTarget(undefined), null);
  });
});

describe("restrictMoves", () => {
  it("keeps only reserves present in the position", () => {
    assert.deepEqual(restrictMoves({ 1: -10, 2: 5, 9: 7 }, [1, 9]), { 1: -10, 9: 7 });
  });
});
