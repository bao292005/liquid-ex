import type { CaseRef } from "./api";

// Real cases from this project's own data, used by the "try an example" buttons.

/** 2026-02-01: oracle update in the same block, 275x the minimum repaid, $2,967 bonus. */
export const SAMPLE_CASE: CaseRef = {
  tx: "0x938df4dd32ef79315d915e25665a96294bdb34d4daabeb608ecbea31c6e4ef5f",
  user: "0x46224aDc611146a0Af57e097D453D93A05cad259",
  logIndex: 101,
};

/** 2026-03-10: wstETH was priced 2.85% below its real exchange rate; the liquidation was wrongful. */
export const INCIDENT_CASE: CaseRef = {
  tx: "0x9064b507f16bd8b85fb5aea0185153b01fa23b3205f7153f986e5107ce988a9c",
  user: "0x4f962BB0EA0785c539f8ab52a17f1f873DDc355f",
  logIndex: 17,
};

/** A public wallet that was liquidated on Aave V4 before and still had an open position when checked. */
export const SAMPLE_V4_WALLET = "0xdcb1f9dff7860a9f4df3f3eb944a9a74c6fb42b6";

export const ETHERSCAN = "https://etherscan.io";
