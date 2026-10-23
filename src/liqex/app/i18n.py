"""Two-language UI strings (Vietnamese default, English). ``t(key, **fmt)`` looks up by key."""

from __future__ import annotations

import streamlit as st

LANGS = {"vi": "Tiếng Việt", "en": "English"}

STRINGS: dict[str, dict[str, str]] = {
    "app_title": {"vi": "Giải thích thanh lý Aave", "en": "Aave Liquidation Explainer"},
    "app_intro": {
        "vi": (
            "Công cụ này giải thích một vụ **thanh lý** trên Aave bằng ngôn ngữ dễ hiểu: người vay "
            "mất bao nhiêu, tiền đi đâu, và có bị lấy thừa so với mức cần thiết hay không. "
            "**Bạn không cần biết gì về crypto.** Hãy đọc từ đầu phần bên dưới, rồi dùng thanh bên: "
            "**Explain** giải thích một vụ thật từ mã giao dịch, **Wallet** tìm các vụ thanh lý "
            "của một ví, **Cohort** cho bức tranh tổng thể qua hai đợt cascade và Aave V4."
        ),
        "en": (
            "This tool explains an Aave **liquidation** in plain language: how much the borrower "
            "lost, where the money went, and whether more was taken than necessary. "
            "**You do not need to know anything about crypto.** Read the section below from the "
            "top, then use the sidebar: **Explain** walks through one real case from a tx hash, "
            "**Wallet** finds a wallet's liquidations, and **Cohort** gives the big picture "
            "across two cascades and Aave V4."
        ),
    },
    "language": {"vi": "Ngôn ngữ", "en": "Language"},
    "page_title": {"vi": "Giải thích một vụ thanh lý", "en": "Explain a liquidation"},
    "tx_input": {
        "vi": "Mã giao dịch thanh lý (V3 Core, Ethereum)",
        "en": "Liquidation tx hash (V3 Core, Ethereum)",
    },
    "tx_error": {
        "vi": "Không đọc được giao dịch: {err}",
        "en": "Could not read the transaction: {err}",
    },
    "tx_none": {
        "vi": "Giao dịch này không có sự kiện LiquidationCall của V3 Core.",
        "en": "No V3 Core LiquidationCall in this transaction.",
    },
    "tx_several": {
        "vi": "Giao dịch này có nhiều vụ thanh lý",
        "en": "Several liquidations in this tx",
    },
    "spinner": {
        "vi": "Đang dựng lại vị thế tại block N-1 với giá mà giao dịch thực sự đã đọc...",
        "en": "Rebuilding the position at block N-1 with the prices the tx actually saw...",
    },
    "subheader": {
        "vi": "Tài sản thế chấp {coll} / nợ {debt}  -  block {block}",
        "en": "{coll} collateral / {debt} debt  -  block {block}",
    },
    "m_hf": {"vi": "HF lúc bị thanh lý", "en": "Health factor when liquidated"},
    "m_debt": {"vi": "Nợ đã trả", "en": "Debt repaid"},
    "m_seized": {"vi": "Tài sản thế chấp bị lấy", "en": "Collateral seized"},
    "m_bonus": {"vi": "Bonus của liquidator", "en": "Liquidator bonus"},
    "oracle_note": {
        "vi": (
            "Cuối block N-1, HF là {chain} (còn an toàn). Một lần cập nhật oracle trong block N, "
            "trước giao dịch thanh lý, đã kéo HF xuống {tx}."
        ),
        "en": (
            "End-of-block N-1 shows HF {chain} (healthy). An oracle update earlier in "
            "block N pushed it to {tx} before the liquidation ran."
        ),
    },
    "h_money": {"vi": "Tiền đã đi đâu", "en": "Where the money went"},
    "row_debt": {"vi": "Nợ liquidator đã trả", "en": "Debt repaid by liquidator"},
    "row_bonus_liq": {"vi": "Bonus: về liquidator", "en": "Bonus: to liquidator"},
    "row_bonus_fee": {"vi": "Bonus: về treasury của Aave", "en": "Bonus: to Aave treasury"},
    "row_total": {
        "vi": "Tổng tài sản thế chấp người vay mất",
        "en": "Total collateral lost by borrower",
    },
    "h_excess": {"vi": "Có bị lấy quá mức cần thiết không?", "en": "Was it more than necessary?"},
    "excess_text": {
        "vi": (
            "Để đưa HF về 1.0 chỉ cần trả **{minimum} {sym}**. Liquidator đã trả **{actual}** "
            "(gấp **{ratio}** lần mức tối thiểu)."
        ),
        "en": (
            "Restoring HF to 1.0 needed repaying only **{minimum} {sym}**. The liquidator repaid "
            "**{actual}** (**{ratio}x** the minimum)."
        ),
    },
    "m_excess_coll": {"vi": "Tài sản thế chấp bị lấy thừa", "en": "Excess collateral taken"},
    "m_excess_bonus": {"vi": "Bonus trả thừa", "en": "Excess bonus paid"},
    "bar_n1": {"vi": "Cuối block N-1", "en": "End of N-1"},
    "bar_tx": {"vi": "Lúc thanh lý", "en": "At liquidation"},
    "bar_actual": {"vi": "Sau thanh lý thực tế", "en": "After actual"},
    "bar_min": {"vi": "Sau mức tối thiểu", "en": "After minimum"},
    "axis_hf": {"vi": "Hệ số sức khỏe (HF)", "en": "Health factor"},
    "unreachable": {
        "vi": (
            "Dù thanh lý toàn bộ cặp tài sản này cũng không đưa HF về mức mục tiêu, nên "
            "không có lần gọi đơn lẻ nào là đủ."
        ),
        "en": (
            "Even liquidating this entire collateral/debt pair cannot restore the target "
            "health factor, so no single call was sufficient."
        ),
    },
    "h_v4": {"vi": "Nếu vụ này xảy ra trên Aave V4", "en": "If this had been on Aave V4"},
    "v4_caption": {
        "vi": (
            "Công thức V4 đã được đối chiếu với 235/235 vụ thanh lý V4 thật (khớp từng wei). "
            "Phần ánh xạ vị thế V3 sang V4 là một giả định (không có phần lãi premium, giá cổ phiếu hub 1:1). "
            "Tham số là giá trị đang chạy trên mainnet của từng spoke; kết quả khác nhau theo spoke."
        ),
        "en": (
            "The V4 formulas reproduce 235/235 real V4 liquidations wei-for-wei. "
            "Mapping a V3 position onto V4 is an assumption (no premium debt, 1:1 hub share price). "
            "Parameters are the live mainnet values of each spoke; the answer differs by spoke."
        ),
    },
    "v4_none": {
        "vi": "Không có spoke V4 nào nhận {sym} làm tài sản thế chấp, hoặc thiếu `data/v4_params.json`.",
        "en": "No live V4 spoke lists {sym} as collateral, or `data/v4_params.json` is missing.",
    },
    "col_spoke": {"vi": "Spoke", "en": "Spoke"},
    "col_loss_v3": {"vi": "Người vay mất (V3)", "en": "V3 borrower loss"},
    "col_loss_v4": {"vi": "Người vay mất (V4)", "en": "V4 borrower loss"},
    "col_saves": {"vi": "Chênh lệch mất mát (V3 - V4)", "en": "Loss difference (V3 - V4)"},
    "col_debt_v3": {"vi": "Nợ trả (V3)", "en": "V3 debt repaid"},
    "v4_scale_caveat": {
        "vi": (
            "Lưu ý: V4 thường trả NHIỀU nợ hơn V3 trong một lệnh (đưa vị thế lên target health "
            "factor). Bonus tính trên khoản nợ lớn hơn nên số tiền 'mất' tuyệt đối có thể lớn "
            "hơn dù tỷ lệ bonus thấp hơn, và đổi lại vị thế an toàn hơn. So sánh cột 'Nợ trả' "
            "và 'Bonus' trước khi đọc kết luận."
        ),
        "en": (
            "Note: V4 usually repays MORE debt than V3 in one call (it restores the target "
            "health factor). The bonus applies to a larger debt, so the absolute 'loss' can be "
            "larger even at a lower bonus rate, in exchange for a safer position. Compare the "
            "debt-repaid and bonus columns before reading the verdict."
        ),
    },
    "col_seized_v3": {"vi": "Thế chấp bị lấy (V3)", "en": "V3 collateral seized"},
    "col_seized_v4": {"vi": "Thế chấp bị lấy (V4)", "en": "V4 collateral seized"},
    "col_debt_v4": {"vi": "Nợ trả (V4)", "en": "V4 debt repaid"},
    "col_bonus_v4": {"vi": "Bonus (V4)", "en": "V4 bonus"},
    "col_verdict": {"vi": "Kết luận", "en": "Verdict"},
    "v4_better": {"vi": "V4 tốt hơn", "en": "V4 better"},
    "v4_worse": {"vi": "V4 tệ hơn", "en": "V4 worse"},
    "v4_na": {"vi": "không áp dụng ({why})", "en": "not applicable ({why})"},
    "v4_flip": {
        "vi": "Kết luận đổi dấu giữa các spoke, nên không thể kết luận chung cho vị thế này.",
        "en": "The verdict flips between spokes, so no single conclusion holds for this position.",
    },
    "h_verify": {"vi": "Kiểm chứng", "en": "Verification"},
    "verify_engine": {
        "vi": "Engine tái tạo đúng event tới từng wei: **{ok}**",
        "en": "Engine reproduces the event to the wei: **{ok}**",
    },
    "verify_transfers": {
        "vi": (
            "Log Transfer ERC20 khớp - trả nợ: {debt}, nhận tài sản thế chấp: {coll}, "
            "phí giao thức đã chuyển: {fee}"
        ),
        "en": (
            "ERC20 Transfer logs agree - debt paid: {debt}, collateral received: {coll}, "
            "protocol fee moved: {fee}"
        ),
    },
    # ---- Home page primer: 7 steps from zero, then a glossary -------------------------------
    "primer_h": {"vi": "Giải thích từ đầu", "en": "Explained from scratch"},
    "p1_title": {
        "vi": "1. Aave là gì? Một tiệm cầm đồ do phần mềm điều hành",
        "en": "1. What is Aave? A pawn shop run by software",
    },
    "p1_body": {
        "vi": (
            "Aave là một chương trình chạy trên blockchain Ethereum (một cuốn sổ cái công khai, "
            "không ai sở hữu, ai cũng xem được). Nó hoạt động như một tiệm cầm đồ tự động:\n\n"
            "- Người **gửi tiền** bỏ tiền vào quỹ chung và nhận lãi.\n"
            "- Người **vay** lấy tiền từ quỹ đó, nhưng phải đặt một món **tài sản thế chấp** "
            "(collateral) có giá trị **lớn hơn** số tiền vay.\n\n"
            "Không có nhân viên nào duyệt hồ sơ. Mọi quy tắc nằm trong code (gọi là *smart "
            "contract*) và code tự thi hành. Vì vậy hệ thống phải tự bảo vệ mình: nếu tài sản thế "
            "chấp mất giá, nó phải có cách thu hồi nợ ngay, không thể gọi điện đòi."
        ),
        "en": (
            "Aave is a program running on the Ethereum blockchain (a public ledger that nobody "
            "owns and anyone can inspect). It works like an automated pawn shop:\n\n"
            "- **Lenders** put money into a shared pool and earn interest.\n"
            "- **Borrowers** take money from that pool, but must lock up **collateral** worth "
            "**more** than the loan.\n\n"
            "No clerk reviews applications. All rules live in code (a *smart contract*) that "
            "enforces itself. So the system has to protect itself: if the collateral loses "
            "value, it needs a way to recover the debt immediately, without phoning anyone."
        ),
    },
    "p2_title": {
        "vi": "2. Một ví dụ: Lan đi vay tiền",
        "en": "2. An example: Lan takes out a loan",
    },
    "p2_body": {
        "vi": (
            "Lan có 10 ETH (đồng tiền của Ethereum). Giá 1 ETH đang là 2,000 USD, nên số ETH "
            "này đáng 20,000 USD. Lan gửi 10 ETH vào Aave làm thế chấp và vay 12,000 USDC. "
            "USDC là *stablecoin*, luôn xấp xỉ 1 USD, nên nợ của Lan là 12,000 USD.\n\n"
            "Rủi ro: giá ETH có thể giảm trong khi khoản nợ 12,000 USD không đổi. Nếu ETH giảm "
            "quá sâu, thế chấp không còn đủ để trả nợ và quỹ sẽ lỗ. Aave cần một chỉ số cho "
            "biết lúc nào phải ra tay."
        ),
        "en": (
            "Lan owns 10 ETH (Ethereum's currency). One ETH is worth 2,000 USD, so her ETH is "
            "worth 20,000 USD. She deposits the 10 ETH into Aave as collateral and borrows "
            "12,000 USDC. USDC is a *stablecoin*, always about 1 USD, so Lan owes 12,000 USD.\n\n"
            "The risk: ETH can fall while the 12,000 USD debt stays the same. If ETH falls far "
            "enough, the collateral no longer covers the debt and the pool takes a loss. Aave "
            "needs a gauge that says when to step in."
        ),
    },
    "p3_title": {
        "vi": "3. Health factor (HF): đèn báo an toàn",
        "en": "3. Health factor (HF): the safety light",
    },
    "p3_body": {
        "vi": (
            "HF là một con số Aave tính liên tục cho mỗi người vay:\n\n"
            "`HF = (giá trị thế chấp × ngưỡng thanh lý) ÷ giá trị nợ`\n\n"
            "Ngưỡng thanh lý là tỷ lệ Aave đặt cho từng loại tài sản; với ETH là 83%.\n\n"
            "- **HF lớn hơn 1**: an toàn.\n"
            "- **HF nhỏ hơn 1**: ai cũng được phép thanh lý vị thế này.\n\n"
            "Lúc đầu Lan có 20,000 × 0.83 ÷ 12,000 = **1.38** (an toàn). Giá ETH rơi xuống "
            "1,400 USD: 14,000 × 0.83 ÷ 12,000 = **0.97**. Đèn đỏ."
        ),
        "en": (
            "HF is a number Aave computes continuously for every borrower:\n\n"
            "`HF = (collateral value × liquidation threshold) ÷ debt value`\n\n"
            "The liquidation threshold is a ratio Aave sets per asset; for ETH it is 83%.\n\n"
            "- **HF above 1**: safe.\n"
            "- **HF below 1**: anyone is allowed to liquidate this position.\n\n"
            "At first Lan has 20,000 × 0.83 ÷ 12,000 = **1.38** (safe). ETH drops to 1,400 USD: "
            "14,000 × 0.83 ÷ 12,000 = **0.97**. Red light."
        ),
    },
    "p4_title": {
        "vi": "4. Thanh lý (liquidation): ai làm và được gì?",
        "en": "4. Liquidation: who does it and what do they get?",
    },
    "p4_body": {
        "vi": (
            "Khi HF dưới 1, bất kỳ ai cũng có thể gọi hàm thanh lý. Trên thực tế đó là các "
            "**bot** chạy 24/7, gọi là *liquidator*. Cách hoạt động:\n\n"
            "1. Bot **trả hộ một phần nợ** của Lan bằng tiền của bot.\n"
            "2. Đổi lại, bot được **lấy một phần ETH thế chấp của Lan**, với giá rẻ hơn thị "
            "trường. Phần rẻ hơn gọi là **bonus** (với ETH ở V3 là 5%).\n\n"
            "Ví dụ: bot trả 6,000 USDC nợ và nhận ETH trị giá 6,300 USD. Phần chênh 300 USD là "
            "bonus. **Bonus do người vay chịu**, vì nó được lấy từ thế chấp của họ. Một phần "
            "nhỏ bonus (10% với ETH) đi vào kho của Aave (*treasury*), phần còn lại là lợi "
            "nhuận của bot.\n\n"
            "Bonus tồn tại để bot có lý do chạy thật nhanh và dọn nợ trước khi thế chấp mất hết "
            "giá trị."
        ),
        "en": (
            "When HF is below 1, anyone can call the liquidation function. In practice these are "
            "**bots** running 24/7, called *liquidators*. How it works:\n\n"
            "1. The bot **repays part of Lan's debt** with its own money.\n"
            "2. In return it **takes part of Lan's ETH collateral** at a discount to market "
            "price. The discount is the **bonus** (5% for ETH on V3).\n\n"
            "Example: the bot repays 6,000 USDC of debt and receives ETH worth 6,300 USD. The "
            "300 USD difference is the bonus. **The borrower pays the bonus**, because it comes "
            "out of their collateral. A small share of the bonus (10% for ETH) goes to Aave's "
            "*treasury*; the rest is the bot's profit.\n\n"
            "The bonus exists so bots have a reason to act fast and clear the debt before the "
            "collateral loses all its value."
        ),
    },
    "p5_title": {
        "vi": "5. Close factor: luật 'được trả tối đa bao nhiêu'",
        "en": "5. Close factor: the rule for 'how much may be repaid'",
    },
    "p5_body": {
        "vi": (
            "Aave V3 giới hạn mỗi lần thanh lý bằng một **close factor** cố định: bot được trả "
            "tối đa **50% tổng nợ** của người vay. Nếu HF dưới 0.95, hoặc vị thế nhỏ (thế chấp "
            "hoặc nợ dưới 2,000 USD) thì tối đa là 100%.\n\n"
            "Vấn đề: luật này **không hỏi** người vay cần trả bao nhiêu để quay lại an toàn.\n\n"
            "Với Lan, chỉ cần trả khoảng **2,960 USD** nợ là HF về lại 1.0. Nhưng bot được phép "
            "trả tới 50% = **6,000 USD**. Bot thường trả mức tối đa vì bonus tính theo số tiền "
            "trả: trả càng nhiều, bonus càng lớn. Phần dư ra là **thanh lý thừa** "
            "(*over-liquidation*). Bonus trả cho phần thừa này (khoảng 150 USD trong ví dụ) là "
            "thiệt hại thật của người vay mà lẽ ra không cần xảy ra.\n\n"
            "(Các con số của Lan là ví dụ giả định để dễ hình dung.) Chính Aave Labs cũng thừa "
            "nhận điều này trong blog ngày 11/12/2025: *'The fixed close factor means that "
            "borrowers are often over-liquidated.'*"
        ),
        "en": (
            "Aave V3 caps each liquidation with a fixed **close factor**: the bot may repay at "
            "most **50% of the borrower's total debt**. If HF is below 0.95, or the position is "
            "small (collateral or debt under 2,000 USD), the cap is 100%.\n\n"
            "The catch: this rule **never asks** how much the borrower needs to repay to become "
            "safe again.\n\n"
            "For Lan, repaying only about **2,960 USD** of debt brings HF back to 1.0. But the "
            "bot may repay up to 50% = **6,000 USD**. Bots usually take the maximum because the "
            "bonus scales with the amount repaid: more repaid, bigger bonus. The surplus is "
            "**over-liquidation**. The bonus paid on that surplus (about 150 USD in the "
            "example) is a real loss to the borrower that did not need to happen.\n\n"
            "(Lan's numbers are a made-up example for illustration.) Aave Labs itself admitted "
            "this in its 11 Dec 2025 blog post: *'The fixed close factor means that borrowers "
            "are often over-liquidated.'*"
        ),
    },
    "p6_title": {
        "vi": "6. Aave V4 và câu hỏi của dự án này",
        "en": "6. Aave V4 and the question this project asks",
    },
    "p6_body": {
        "vi": (
            "Aave V4 ra mắt trên Ethereum ngày 30/03/2026 với cách thanh lý khác: thay vì close "
            "factor cố định, nó chỉ thanh lý cho tới khi HF chạm một mức mục tiêu (*target "
            "health factor*), và bonus có thể thay đổi theo mức độ nguy hiểm. V4 chia thị "
            "trường thành nhiều **spoke**, mỗi spoke có tham số riêng.\n\n"
            "Nghe như V4 chắc chắn có lợi cho người vay, nhưng thực tế không đơn giản. Mức HF "
            "mục tiêu đang chạy trên mainnet khá cao (từ 1.01 đến 1.31), nên khi vị thế mới "
            "chớm nguy hiểm, V4 có thể bắt trả **nhiều hơn** V3. Kết quả đổi dấu tùy spoke và "
            "tùy vị thế. Công cụ này tính cụ thể cho từng vụ để bạn tự xem.\n\n"
            "Mục tiêu của dự án: với mỗi vụ thanh lý V3 thật, (a) đo mức thanh lý thừa so với "
            "mức tối thiểu, (b) tính xem nếu chạy theo luật V4 thì người vay mất bao nhiêu."
        ),
        "en": (
            "Aave V4 launched on Ethereum on 30 Mar 2026 with a different liquidation design: "
            "instead of a fixed close factor it liquidates only until HF reaches a *target "
            "health factor*, and the bonus can vary with how distressed the position is. V4 "
            "splits the market into many **spokes**, each with its own parameters.\n\n"
            "It sounds like V4 must be better for borrowers, but it is not that simple. The "
            "target HF running on mainnet is fairly high (1.01 to 1.31), so when a position is "
            "only mildly distressed, V4 can demand **more** repayment than V3. The result flips "
            "sign depending on the spoke and the position. This tool computes it case by case "
            "so you can see for yourself.\n\n"
            "The project's goal: for each real V3 liquidation, (a) measure the over-liquidation "
            "against the minimum, and (b) compute how much the borrower would have lost under "
            "V4 rules."
        ),
    },
    "p7_title": {"vi": "7. Cách dùng công cụ", "en": "7. How to use the tool"},
    "p7_body": {
        "vi": (
            "Mở trang **Explain** ở thanh bên và dán *mã giao dịch* (tx hash) của một vụ thanh "
            "lý. Tx hash là chuỗi dài bắt đầu bằng `0x`, định danh duy nhất của một giao dịch "
            "trên blockchain; bạn tìm được nó trên etherscan.io.\n\n"
            "Muốn thử ngay, dùng ca mẫu:\n\n"
            "`0x938df4dd32ef79315d915e25665a96294bdb34d4daabeb608ecbea31c6e4ef5f`"
        ),
        "en": (
            "Open the **Explain** page in the sidebar and paste the *transaction hash* (tx "
            "hash) of a liquidation. A tx hash is a long string starting with `0x` that uniquely "
            "identifies one transaction on the blockchain; you can find it on etherscan.io.\n\n"
            "To try it right away, use the sample case:\n\n"
            "`0x938df4dd32ef79315d915e25665a96294bdb34d4daabeb608ecbea31c6e4ef5f`"
        ),
    },
    "glossary_h": {"vi": "Bảng thuật ngữ", "en": "Glossary"},
    "glossary": {
        "vi": (
            "- **Blockchain / Ethereum**: sổ cái công khai ghi mọi giao dịch, không ai sở hữu.\n"
            "- **Smart contract**: chương trình nằm trên blockchain, tự chạy đúng như code, "
            "không ai sửa được từng giao dịch.\n"
            "- **Giao dịch (tx) và tx hash**: một lệnh gửi lên blockchain; tx hash là mã định "
            "danh của nó.\n"
            "- **Block**: cứ khoảng 12 giây Ethereum gom các giao dịch vào một 'trang' gọi là "
            "block, đánh số tăng dần. Trang Explain dùng *block N* (lúc thanh lý) và *block N-1* "
            "(block ngay trước đó).\n"
            "- **Oracle**: dịch vụ báo giá cho Aave. Giá được cập nhật theo thời gian; đôi khi "
            "một lần cập nhật nằm ngay trước giao dịch thanh lý và làm HF tụt xuống dưới 1.\n"
            "- **Stablecoin (USDC…)**: tiền số bám sát 1 USD.\n"
            "- **Tài sản thế chấp (collateral)**: món người vay phải khóa lại để được vay.\n"
            "- **Health factor (HF)**: đèn báo an toàn; dưới 1 là bị thanh lý được.\n"
            "- **Liquidator**: người (thường là bot) trả nợ hộ để nhận thế chấp kèm bonus.\n"
            "- **Bonus**: phần thế chấp liquidator nhận thêm so với số nợ họ trả; do người vay "
            "chịu.\n"
            "- **Treasury**: kho của Aave, nhận một phần nhỏ của bonus.\n"
            "- **Close factor**: tỷ lệ nợ tối đa được trả trong một lần thanh lý (V3: 50%).\n"
            "- **Thanh lý thừa**: phần trả/lấy vượt mức tối thiểu cần để HF về 1.\n"
            "- **Spoke**: một thị trường con của Aave V4, có luật riêng.\n"
            "- **Wei**: đơn vị nhỏ nhất của ETH (1 ETH = 10^18 wei). 'Khớp tới từng wei' nghĩa "
            "là khớp tuyệt đối, không sai số."
        ),
        "en": (
            "- **Blockchain / Ethereum**: a public ledger recording every transaction, owned by "
            "no one.\n"
            "- **Smart contract**: a program living on the blockchain that runs exactly as "
            "coded; nobody can alter individual transactions.\n"
            "- **Transaction (tx) and tx hash**: one instruction sent to the blockchain; the "
            "tx hash is its unique ID.\n"
            "- **Block**: roughly every 12 seconds Ethereum bundles transactions into a "
            "numbered 'page' called a block. The Explain page uses *block N* (when the "
            "liquidation ran) and *block N-1* (the block right before).\n"
            "- **Oracle**: the service that gives Aave prices. Prices update over time; "
            "sometimes an update lands right before the liquidation transaction and drops HF "
            "below 1.\n"
            "- **Stablecoin (USDC…)**: a digital currency pegged to 1 USD.\n"
            "- **Collateral**: what the borrower locks up in order to borrow.\n"
            "- **Health factor (HF)**: the safety light; below 1 the position can be "
            "liquidated.\n"
            "- **Liquidator**: the party (usually a bot) that repays debt to receive collateral "
            "plus a bonus.\n"
            "- **Bonus**: the extra collateral the liquidator receives beyond the debt it "
            "repaid; paid by the borrower.\n"
            "- **Treasury**: Aave's own fund, which receives a small share of the bonus.\n"
            "- **Close factor**: the maximum share of debt repayable in one liquidation (V3: "
            "50%).\n"
            "- **Over-liquidation**: repaying/seizing beyond the minimum needed to bring HF "
            "back to 1.\n"
            "- **Spoke**: a sub-market of Aave V4 with its own rules.\n"
            "- **Wei**: the smallest unit of ETH (1 ETH = 10^18 wei). 'Matches to the wei' "
            "means an exact match with zero error."
        ),
    },
    # ---- Explain page: plain-language narration of this specific case -----------------------
    "hint_primer": {
        "vi": "Mới biết về Aave? Đọc phần **Giải thích từ đầu** ở trang chủ trước, rồi quay lại đây.",
        "en": "New to Aave? Read **Explained from scratch** on the home page first, then come back.",
    },
    "story_h": {"vi": "Câu chuyện của vụ này", "en": "The story of this case"},
    "story": {
        "vi": (
            "Ví `{user}` đã gửi tài sản thế chấp tổng trị giá **{tc}** vào Aave và đang vay "
            "**{td}**. Tại thời điểm giao dịch này chạy, health factor (HF) của ví là "
            "**{hf}**, tức dưới 1.0: Aave coi khoản vay không còn đủ an toàn nên cho phép bất "
            "kỳ ai thanh lý.\n\n"
            "Một liquidator (`{liq}`) đã trả hộ **{debt_amt} {debt_sym}** nợ (trị giá "
            "**{repaid}**). Đổi lại, liquidator nhận **{coll_amt} {coll_sym}** từ thế chấp của "
            "ví này. Giá trị thế chấp bị lấy cao hơn số nợ được trả **{bonus}**: đó là bonus, "
            "và nó do người vay chịu. Trong số đó **{fee}** chảy về treasury của Aave và "
            "**{liq_bonus}** là lợi nhuận của liquidator."
        ),
        "en": (
            "Wallet `{user}` had deposited collateral worth **{tc}** into Aave and owed "
            "**{td}**. When this transaction ran, the wallet's health factor (HF) was "
            "**{hf}**, below 1.0: Aave considered the loan no longer safe, so anyone was "
            "allowed to liquidate it.\n\n"
            "A liquidator (`{liq}`) repaid **{debt_amt} {debt_sym}** of the debt (worth "
            "**{repaid}**). In return the liquidator received **{coll_amt} {coll_sym}** from "
            "this wallet's collateral. The collateral taken was worth **{bonus}** more than "
            "the debt repaid: that is the bonus, and the borrower pays it. Of that, **{fee}** "
            "flowed to Aave's treasury and **{liq_bonus}** was the liquidator's profit."
        ),
    },
    "help_hf": {
        "vi": "Dưới 1.0 là bị thanh lý được. Tính bằng giá mà giao dịch thực sự đọc được.",
        "en": "Below 1.0 the position can be liquidated. Computed with the prices the tx saw.",
    },
    "help_debt": {
        "vi": "Số nợ của người vay được xóa nhờ liquidator trả hộ.",
        "en": "The borrower's debt that got wiped because the liquidator repaid it.",
    },
    "help_seized": {
        "vi": "Toàn bộ thế chấp rời khỏi ví người vay: phần trả nợ + bonus.",
        "en": "All collateral leaving the borrower: debt repaid + bonus.",
    },
    "help_bonus": {
        "vi": "Phần thế chấp liquidator nhận thêm so với nợ đã trả (chưa tính phần về treasury).",
        "en": "Extra collateral the liquidator gets beyond the debt repaid (excluding treasury).",
    },
    "money_howto": {
        "vi": (
            "Cách đọc: người vay mất tổng cộng dòng cuối. Phần lớn chỉ là **đổi thế chấp lấy "
            "việc xóa nợ** theo giá thị trường (dòng đầu). Phần **thiệt hại thật** là bonus "
            "(hai dòng giữa)."
        ),
        "en": (
            "How to read: the borrower loses the last row in total. Most of it is just "
            "**swapping collateral for wiped debt** at market price (first row). The **real "
            "cost** is the bonus (the two middle rows)."
        ),
    },
    "excess_howto": {
        "vi": (
            "'Mức tối thiểu' là số nợ nhỏ nhất cần trả để HF vừa về lại 1.0, tính với cùng "
            "luật bonus và phí. Phần chênh giữa thực tế và tối thiểu là **thanh lý thừa**, "
            "do close factor cho phép chứ không do nhu cầu an toàn."
        ),
        "en": (
            "The 'minimum' is the smallest debt repayment that brings HF just back to 1.0, "
            "under the same bonus and fee rules. The gap between actual and minimum is the "
            "**over-liquidation**, allowed by the close factor rather than needed for safety."
        ),
    },
    "excess_real": {
        "vi": (
            "Thiệt hại thật của người vay là **bonus**, không phải toàn bộ thế chấp bị bán, vì "
            "mỗi đồng thế chấp bị bán đã xóa một khoản nợ có giá trị tương đương. Trong vụ "
            "này, bonus trả thừa so với mức tối thiểu là **{xb}** (kèm **{xc}** thế chấp bị "
            "bán thừa). Ngoài ra người vay còn mất cơ hội hưởng lợi nếu giá thế chấp hồi lại "
            "sau đó."
        ),
        "en": (
            "The borrower's real loss is the **bonus**, not all the collateral sold, because "
            "every unit of collateral sold wiped out debt of equal value. In this case the "
            "bonus paid beyond the minimum is **{xb}** (with **{xc}** of collateral sold "
            "unnecessarily). The borrower also forfeits any upside if the collateral price "
            "recovers later."
        ),
    },
    "chart_howto": {
        "vi": (
            "Biểu đồ so sánh HF ở bốn thời điểm. Đường đứt nét là mốc 1.0 (ranh giới an toàn). "
            "Thanh lý thực tế thường đẩy HF vượt xa 1.0, còn mức tối thiểu chỉ vừa chạm 1.0."
        ),
        "en": (
            "The chart compares HF at four moments. The dashed line is 1.0 (the safety "
            "boundary). The actual liquidation usually pushes HF far above 1.0, while the "
            "minimum only just reaches it."
        ),
    },
    "h_timeline": {
        "vi": "HF của ví này trước khi bị thanh lý",
        "en": "This wallet's health factor before the liquidation",
    },
    "timeline_howto": {
        "vi": (
            "Mỗi chấm là HF cuối một block, lấy mẫu mỗi {step} block (khoảng {minutes} phút "
            "trước thanh lý). Ngôi sao đỏ là HF mà giao dịch thanh lý thực sự nhìn thấy: nó có "
            "thể thấp hơn chấm cuối vì giá oracle đôi khi được cập nhật ngay trong cùng block, "
            "trước lệnh thanh lý."
        ),
        "en": (
            "Each dot is the end-of-block HF, sampled every {step} blocks (about {minutes} "
            "minutes before the liquidation). The red star is the HF the liquidation tx "
            "actually saw: it can sit below the last dot because the oracle price is sometimes "
            "updated in the same block, just before the liquidation call."
        ),
    },
    "timeline_empty": {
        "vi": "Không có khoản nợ nào trong khoảng thời gian này để vẽ HF.",
        "en": "No debt existed in this window, so there is no HF to plot.",
    },
    "timeline_below": {
        "vi": "HF đã nằm dưới 1.0 từ khoảng **{n}** block trước thanh lý (≈ {sec} giây).",
        "en": "HF had been below 1.0 for about **{n}** blocks before the liquidation (≈ {sec} s).",
    },
    "timeline_tx": {"vi": "HF tại giao dịch", "en": "HF at the liquidation tx"},
    "timeline_block": {"vi": "Số block trước thanh lý", "en": "Blocks before liquidation"},
    "w_title": {"vi": "Ví này từng bị thanh lý chưa?", "en": "Was this wallet ever liquidated?"},
    "w_intro": {
        "vi": (
            "Nhập địa chỉ ví để liệt kê các lần bị thanh lý trên Aave V3 (Ethereum, thị trường "
            "Core) trong một khoảng thời gian bạn chọn. Công cụ **không quét toàn bộ lịch sử**: "
            "dữ liệu miễn phí chỉ cho đọc vài chục block mỗi lần, nên mỗi lần tìm là một cửa sổ "
            "thời gian. Không thấy kết quả nghĩa là *không có trong cửa sổ này*, chưa chắc là "
            "chưa từng bị thanh lý."
        ),
        "en": (
            "Enter a wallet address to list its liquidations on Aave V3 (Ethereum, Core market) "
            "inside a time window you choose. The tool **does not scan the full history**: free "
            "data access only allows a few dozen blocks per request, so each search covers one "
            "window. An empty result means *none in this window*, not that the wallet was never "
            "liquidated."
        ),
    },
    "w_address": {"vi": "Địa chỉ ví (0x...)", "en": "Wallet address (0x...)"},
    "w_window": {"vi": "Khoảng thời gian cần tìm", "en": "Time window to search"},
    "w_recent": {"vi": "N ngày gần nhất", "en": "Last N days"},
    "w_days": {"vi": "Số ngày", "en": "Number of days"},
    "w_search": {"vi": "Tìm", "en": "Search"},
    "w_bad_address": {
        "vi": "Địa chỉ không hợp lệ: cần dạng 0x kèm 40 ký tự hex (chưa hỗ trợ tên ENS).",
        "en": "Invalid address: expected 0x followed by 40 hex characters (ENS names are not supported).",
    },
    "w_searched": {
        "vi": "Đã tìm trong **{label}** (block {lo:,} đến {hi:,}, {n} block).",
        "en": "Searched **{label}** (blocks {lo:,} to {hi:,}, {n} blocks).",
    },
    "w_none": {
        "vi": "Không có vụ thanh lý nào của ví này trong cửa sổ trên.",
        "en": "No liquidations of this wallet in that window.",
    },
    "w_found": {
        "vi": "Tìm thấy **{n}** vụ thanh lý của ví này.",
        "en": "Found **{n}** liquidations of this wallet.",
    },
    "w_col_time": {"vi": "Thời gian (UTC)", "en": "Time (UTC)"},
    "w_col_block": {"vi": "Block", "en": "Block"},
    "w_col_collateral": {"vi": "Thế chấp bị bán", "en": "Collateral sold"},
    "w_col_debt": {"vi": "Nợ được trả", "en": "Debt repaid"},
    "w_col_tx": {"vi": "Mã giao dịch", "en": "Tx hash"},
    "w_pick": {"vi": "Chọn vụ để xem giải thích", "en": "Pick a case to explain"},
    "w_open": {"vi": "Xem giải thích", "en": "Explain this case"},
    "capo_wrongful": {
        "vi": (
            "**Cảnh báo oracle: vụ thanh lý này có thể là oan.** Oracle định giá {sym} thấp hơn "
            "tỷ giá thật của chính token này **{dev}%** (oracle {oracle} so với thật {real}). "
            "Với giá oracle, HF là **{hf_priced}** (bị thanh lý); nếu định giá đúng tỷ giá thật, "
            "HF là **{hf_fixed}** (còn an toàn)."
        ),
        "en": (
            "**Oracle warning: this liquidation may have been wrongful.** The oracle priced "
            "{sym} **{dev}%** away from the token's own exchange rate (oracle {oracle} vs real "
            "{real}). At the oracle price the HF was **{hf_priced}** (liquidatable); at the real "
            "rate it would have been **{hf_fixed}** (still safe)."
        ),
    },
    "capo_anomaly": {
        "vi": (
            "Lưu ý oracle: giá {sym} lệch **{dev}%** so với tỷ giá thật (oracle {oracle}, thật "
            "{real}). Nếu sửa lại, HF là **{hf_fixed}**, vẫn dưới 1.0 nên lệch giá này không phải "
            "nguyên nhân duy nhất của vụ thanh lý."
        ),
        "en": (
            "Oracle note: the {sym} price is **{dev}%** away from its real exchange rate (oracle "
            "{oracle}, real {real}). Corrected, the HF is **{hf_fixed}**, still below 1.0, so this "
            "mispricing was not the only cause of the liquidation."
        ),
    },
    "capo_howto": {
        "vi": (
            "Cách kiểm tra: với token sinh lãi (wstETH, weETH, cbETH, rETH, sUSDe), giá hợp lệ "
            "phải bằng tỷ giá của token nhân giá tài sản gốc. Công cụ đọc tỷ giá thật từ chính "
            "hợp đồng token và cảnh báo khi lệch quá 0.1%."
        ),
        "en": (
            "How it is checked: for a yield-bearing token (wstETH, weETH, cbETH, rETH, sUSDe) "
            "the fair price is the token's exchange rate times the base asset price. The tool "
            "reads the real rate from the token contract and warns beyond a 0.1% gap."
        ),
    },
    "h4_title": {
        "vi": "Ví của bạn trên Aave V4 có an toàn không?",
        "en": "Is your wallet safe on Aave V4?",
    },
    "h4_intro": {
        "vi": (
            "Nhập địa chỉ ví để xem vị thế của ví trên Aave V4: chỉ số sức khỏe (HF), giá giảm bao "
            "nhiêu thì bị thanh lý, cần nạp thêm bao nhiêu để an toàn hơn, và chuyện gì xảy ra nếu "
            "giá đổi. Công cụ chỉ **đọc** dữ liệu công khai trên blockchain: không cần kết nối ví, "
            "không gửi giao dịch. Địa chỉ bạn nhập chỉ nằm trong bộ nhớ đệm trên máy đang chạy công "
            "cụ."
        ),
        "en": (
            "Enter a wallet address to see its Aave V4 positions: the health factor (HF), how far "
            "prices can fall before liquidation, how much to add to be safer, and what happens if "
            "prices move. The tool only **reads** public blockchain data: no wallet connection, no "
            "transactions. The address you type is kept only in the cache on the machine running "
            "the tool."
        ),
    },
    "h4_address": {"vi": "Địa chỉ ví (0x...)", "en": "Wallet address (0x...)"},
    "h4_check": {"vi": "Kiểm tra", "en": "Check"},
    "h4_bad_address": {
        "vi": "Địa chỉ không hợp lệ: cần dạng 0x kèm 40 ký tự hex (chưa hỗ trợ tên ENS).",
        "en": "Invalid address: expected 0x followed by 40 hex characters (ENS names are not supported).",
    },
    "h4_reading": {
        "vi": "Đang đọc {n} thị trường con (spoke) của Aave V4...",
        "en": "Reading {n} Aave V4 spokes (sub-markets)...",
    },
    "h4_none": {
        "vi": "Ví này không có vị thế nào trên Aave V4 ở block {block}.",
        "en": "This wallet has no Aave V4 position at block {block}.",
    },
    "h4_block": {
        "vi": (
            "Dữ liệu đọc ở block **{block}**. Giá và lãi vẫn thay đổi sau block này, nên hãy kiểm tra "
            "lại ngay trước khi hành động."
        ),
        "en": (
            "Data read at block **{block}**. Prices and interest keep moving after this block, so "
            "check again right before acting."
        ),
    },
    "h4_hf": {"vi": "Chỉ số sức khỏe (HF)", "en": "Health factor (HF)"},
    "h4_collateral": {"vi": "Thế chấp", "en": "Collateral"},
    "h4_debt": {"vi": "Nợ", "en": "Debt"},
    "h4_no_debt": {
        "vi": "Ví này chưa vay trong thị trường con này, nên ở đây không có rủi ro bị thanh lý.",
        "en": "This wallet has no debt in this spoke, so there is no liquidation risk here.",
    },
    "h4_band_liq": {
        "vi": "HF dưới 1.0: ví **có thể bị thanh lý ngay bây giờ**.",
        "en": "HF is below 1.0: the wallet **can be liquidated right now**.",
    },
    "h4_band_edge": {
        "vi": "HF rất sát ngưỡng (dưới 1.1): một biến động nhỏ của giá là đủ để bị thanh lý.",
        "en": "HF is right at the edge (below 1.1): a small price move is enough to be liquidated.",
    },
    "h4_band_watch": {
        "vi": "HF từ 1.1 đến dưới 1.3: còn đệm, nhưng nên theo dõi nếu thị trường biến động mạnh.",
        "en": "HF between 1.1 and 1.3: some cushion, but keep watching if the market gets volatile.",
    },
    "h4_band_ok": {
        "vi": "HF từ 1.3 trở lên: đệm khá rộng so với biến động thông thường.",
        "en": "HF of 1.3 or more: a fairly wide cushion against ordinary moves.",
    },
    "h4_band_note": {
        "vi": "Các mốc 1.1 và 1.3 là mốc tham khảo của công cụ này, không phải quy định của Aave. Ngưỡng thanh lý thật là 1.0.",
        "en": "The 1.1 and 1.3 marks are this tool's rule of thumb, not an Aave rule. The real liquidation line is 1.0.",
    },
    "h4_target_note": {
        "vi": "Nếu bị thanh lý ở thị trường con này, Aave V4 sẽ trả nợ vừa đủ để đưa HF lên **{target}** (mục tiêu của riêng thị trường này).",
        "en": "If liquidated in this spoke, Aave V4 repays just enough to bring HF to **{target}** (this spoke's own target).",
    },
    "h4_check_ok": {
        "vi": "Đã đối chiếu: HF, tổng nợ và tổng thế chấp tính ở đây **trùng từng chữ số** với số mà chính hợp đồng báo.",
        "en": "Cross-checked: the HF, total debt and total collateral computed here are **identical to the digit** to what the contract itself reports.",
    },
    "h4_check_bad": {
        "vi": "Cảnh báo: số tính ở đây **lệch** với số hợp đồng báo (HF ở đây {local}, hợp đồng báo {chain}). Đừng dựa vào các phần bên dưới cho ví này.",
        "en": "Warning: the numbers computed here **differ** from what the contract reports (HF here {local}, contract says {chain}). Do not rely on the sections below for this wallet.",
    },
    "h4_premium_warn": {
        "vi": "Ví này có phí rủi ro (premium) trong khoản nợ. Phần mô phỏng thanh lý khi có premium chưa từng được kiểm chứng bằng dữ liệu thật (cả 235 sự kiện thanh lý V4 đã kiểm chứng đều không có premium). Hãy xem kết quả mô phỏng thanh lý như ước lượng thô.",
        "en": "This wallet carries a risk premium in its debt. The liquidation simulation with a premium has never been verified on real data (none of the verified V4 liquidation events had one). Treat the liquidation simulation as a rough estimate.",
    },
    "h4_fall": {
        "vi": "Nếu **toàn bộ thế chấp** cùng giảm khoảng **{pct}%** so với giá hiện tại thì HF xuống dưới 1.0 và ví có thể bị thanh lý.",
        "en": "If **all collateral** falls by about **{pct}%** from today's price, HF drops below 1.0 and the wallet can be liquidated.",
    },
    "h4_rise": {
        "vi": "Nếu giá của **{sym}** (khoản nợ) tăng khoảng **{pct}%** thì cũng bị thanh lý.",
        "en": "If the price of **{sym}** (the debt) rises by about **{pct}%**, the wallet is liquidated as well.",
    },
    "h4_holdings": {"vi": "Ví đang có gì", "en": "What the wallet holds"},
    "h4_col_asset": {"vi": "Tài sản", "en": "Asset"},
    "h4_col_role": {"vi": "Vai trò", "en": "Role"},
    "h4_col_amount": {"vi": "Số lượng", "en": "Amount"},
    "h4_col_usd": {"vi": "Giá trị (USD)", "en": "Value (USD)"},
    "h4_col_price": {"vi": "Giá (USD)", "en": "Price (USD)"},
    "h4_role_collateral": {"vi": "Thế chấp", "en": "Collateral"},
    "h4_role_debt": {"vi": "Đang vay", "en": "Borrowed"},
    "h4_rescue_h": {"vi": "Cần làm gì để an toàn hơn?", "en": "What would make it safer?"},
    "h4_rescue_howto": {
        "vi": (
            "Mỗi hàng là một cách riêng lẻ (không cộng dồn) để đưa HF lên mức bạn chọn: nạp thêm một "
            "loại thế chấp, hoặc trả bớt một khoản nợ. Số lượng là mức tối thiểu tính ở đúng thời "
            "điểm đọc dữ liệu. Chưa tính giới hạn nạp/vay của thị trường, số dư ví của bạn, hay việc "
            "giá tiếp tục thay đổi, nên nên để dư một chút."
        ),
        "en": (
            "Each row is a separate way (not cumulative) to lift HF to the level you pick: supply more "
            "of one collateral, or repay part of one debt. Amounts are the minimum at the moment the "
            "data was read. Market supply/borrow limits, your wallet balance and further price moves "
            "are not accounted for, so leave some margin."
        ),
    },
    "h4_rescue_target": {"vi": "HF mục tiêu", "en": "Target HF"},
    "h4_rescue_safe": {
        "vi": "HF hiện tại đã đạt mức này, không cần làm gì thêm.",
        "en": "HF is already at this level, nothing more is needed.",
    },
    "h4_rescue_none": {
        "vi": "Không có cách đơn lẻ nào đạt mức này (xem ghi chú ở cột cuối).",
        "en": "No single action reaches this level (see the note in the last column).",
    },
    "h4_col_action": {"vi": "Hành động", "en": "Action"},
    "h4_col_note": {"vi": "Ghi chú", "en": "Note"},
    "h4_col_hf_after": {"vi": "HF sau đó", "en": "HF afterwards"},
    "h4_act_topup": {"vi": "Nạp thêm", "en": "Supply more"},
    "h4_act_repay": {"vi": "Trả bớt", "en": "Repay"},
    "h4_stress_h": {"vi": "Thử kịch bản giá", "en": "Try a price scenario"},
    "h4_stress_howto": {
        "vi": "Kéo thanh trượt để đổi giá từng tài sản (âm là giảm, dương là tăng) và xem HF thay đổi thế nào. Không có gì được gửi lên blockchain.",
        "en": "Drag the sliders to change each asset's price (negative = down, positive = up) and see how HF responds. Nothing is sent to the blockchain.",
    },
    "h4_quick": {
        "vi": "Nếu toàn bộ thế chấp cùng giảm",
        "en": "If all collateral falls together",
    },
    "h4_col_drop": {"vi": "Giá thế chấp", "en": "Collateral price"},
    "h4_col_state": {"vi": "Tình trạng", "en": "Status"},
    "h4_state_ok": {"vi": "An toàn", "en": "Safe"},
    "h4_state_liq": {"vi": "Bị thanh lý", "en": "Liquidated"},
    "h4_slider": {"vi": "{sym}: đổi giá (%)", "en": "{sym}: price change (%)"},
    "h4_scenario_hf": {
        "vi": "HF theo kịch bản này: **{hf}** (hiện tại {now})",
        "en": "HF in this scenario: **{hf}** (now {now})",
    },
    "h4_scenario_safe": {
        "vi": "Trong kịch bản này ví vẫn an toàn.",
        "en": "In this scenario the wallet stays safe.",
    },
    "h4_liq_h": {
        "vi": "Nếu bị thanh lý trong kịch bản này",
        "en": "If liquidated in this scenario",
    },
    "h4_liq_text": {
        "vi": (
            "Người thanh lý trả **{debt}** {dsym} nợ và lấy **{coll}** {csym} thế chấp (khoảng {coll_usd}), "
            "tức thưởng khoảng **{bonus}%**. Sau đó HF còn **{hf_after}**."
        ),
        "en": (
            "The liquidator repays **{debt}** {dsym} of debt and takes **{coll}** {csym} of collateral "
            "(about {coll_usd}), a bonus of about **{bonus}%**. Afterwards HF is **{hf_after}**."
        ),
    },
    "h4_liq_closed": {
        "vi": (
            "Người thanh lý trả **{debt}** {dsym} nợ và lấy **{coll}** {csym} thế chấp (khoảng {coll_usd}), "
            "tức thưởng khoảng **{bonus}%**. Toàn bộ nợ được trả hết."
        ),
        "en": (
            "The liquidator repays **{debt}** {dsym} of debt and takes **{coll}** {csym} of collateral "
            "(about {coll_usd}), a bonus of about **{bonus}%**. All debt is repaid."
        ),
    },
    "h4_liq_taken": {
        "vi": (
            "Người thanh lý trả **{debt}** {dsym} nợ và lấy **{coll}** {csym} thế chấp (khoảng {coll_usd}), "
            "tức thưởng khoảng **{bonus}%**."
        ),
        "en": (
            "The liquidator repays **{debt}** {dsym} of debt and takes **{coll}** {csym} of collateral "
            "(about {coll_usd}), a bonus of about **{bonus}%**."
        ),
    },
    "h4_liq_bad": {
        "vi": "Thế chấp bị lấy hết mà nợ vẫn còn khoảng **{unpaid}**: phần này thành **nợ xấu**, không ai trả, giao thức chịu lỗ.",
        "en": "All collateral is taken and about **{unpaid}** of debt remains: it becomes **bad debt**, nobody pays it and the protocol takes the loss.",
    },
    "h4_liq_pair": {
        "vi": "Mô phỏng cho cặp lớn nhất ({csym} làm thế chấp, {dsym} làm nợ). Người thanh lý thực tế có thể chọn cặp khác.",
        "en": "Simulated for the largest pair ({csym} as collateral, {dsym} as debt). A real liquidator may pick another pair.",
    },
    "h4_liq_error": {
        "vi": "Không mô phỏng được thanh lý: {err}",
        "en": "Could not simulate the liquidation: {err}",
    },
    "h4_disclaimer": {
        "vi": "Đây là công cụ tham khảo, không phải lời khuyên tài chính. Số liệu là ước tính ở một thời điểm và có thể sai lệch so với thực tế khi bạn hành động.",
        "en": "This is a reference tool, not financial advice. Figures are estimates at one point in time and may differ from reality when you act.",
    },
    "c_title": {
        "vi": "Bức tranh tổng thể: hai đợt cascade và V4",
        "en": "The big picture: two cascades and Aave V4",
    },
    "c_intro": {
        "vi": (
            "Trang này gom **toàn bộ** các vụ thanh lý trên Aave V3 (Ethereum, thị trường Core) "
            "trong ba cửa sổ: cascade 10/2025, một giai đoạn yên tĩnh 12/2025 để đối chứng, và "
            "cascade 01–02/2026. Mỗi vụ được dựng lại đúng trạng thái trước giao dịch, rồi so với "
            "mức thanh lý **tối thiểu** cần để đưa vị thế về an toàn, và với những gì Aave V4 sẽ "
            "làm trên cùng vị thế."
        ),
        "en": (
            "This page aggregates **every** liquidation on Aave V3 (Ethereum, Core market) in "
            "three windows: the 10/2025 cascade, a quiet 12/2025 control period, and the "
            "01-02/2026 cascade. Each case is rebuilt to the exact state before the transaction, "
            "then compared with the **minimum** liquidation that would have restored safety, and "
            "with what Aave V4 would have done to the same position."
        ),
    },
    "c_missing": {
        "vi": "Chưa có dữ liệu cohort. Chạy `scripts/cohort.py` trước (xem README).",
        "en": "No cohort data yet. Run `scripts/cohort.py` first (see the README).",
    },
    "c_win_control": {"vi": "12/2025 (yên tĩnh)", "en": "12/2025 (quiet)"},
    "c_win_oct": {"vi": "10/2025 (cascade)", "en": "10/2025 (cascade)"},
    "c_win_jan": {"vi": "01-02/2026 (cascade)", "en": "01-02/2026 (cascade)"},
    "c_h_v3": {"vi": "1. V3 có thanh lý thừa không?", "en": "1. Does V3 over-liquidate?"},
    "c_v3_howto": {
        "vi": (
            "'Vượt mức tối thiểu' nghĩa là số nợ bị trả lớn hơn 1.05 lần số nợ tối thiểu cần để "
            "HF về 1.0. Phần thiệt hại thật của người vay là **bonus thừa** (phần thưởng trả cho "
            "người thanh lý vượt mức cần thiết), không phải toàn bộ thế chấp bị bán, vì thế chấp "
            "bị bán đã xóa một khoản nợ cùng giá trị."
        ),
        "en": (
            "'Beyond the minimum' means the debt repaid exceeded 1.05x the least debt needed to "
            "bring HF back to 1.0. The borrower's real loss is the **excess bonus** (the reward "
            "paid to the liquidator beyond what was needed), not all the collateral sold, since "
            "the collateral sold cleared debt of equal value."
        ),
    },
    "c_row_cases": {"vi": "Số vụ phân tích", "en": "Cases analysed"},
    "c_row_repaid": {"vi": "Nợ đã trả", "en": "Debt repaid"},
    "c_row_over": {"vi": "Vượt mức tối thiểu", "en": "Beyond the minimum"},
    "c_row_ratio": {
        "vi": "Gấp bao nhiêu lần mức tối thiểu (trung vị)",
        "en": "Times the minimum (median)",
    },
    "c_row_bonus": {"vi": "Bonus thừa", "en": "Excess bonus"},
    "c_row_bonus_rate": {"vi": "Bonus thừa / nợ đã trả", "en": "Excess bonus / debt repaid"},
    "c_row_hf": {"vi": "HF lúc bị thanh lý (trung vị)", "en": "HF at liquidation (median)"},
    "c_row_deep": {"vi": "Vụ có HF dưới 0.95", "en": "Cases with HF below 0.95"},
    "c_row_after": {"vi": "HF sau thanh lý (trung vị)", "en": "HF after liquidation (median)"},
    "c_row_unsafe": {"vi": "Vẫn dưới 1.0 sau thanh lý", "en": "Still below 1.0 afterwards"},
    "c_cascade_note": {
        "vi": (
            "Tỉ lệ 'gấp bao nhiêu lần' ở cửa sổ yên tĩnh cao vì vị thế chỉ vừa chạm ngưỡng, "
            "nên mức tối thiểu rất nhỏ. Ở cascade có nhiều vụ HF dưới 0.95, nơi Aave bắt buộc "
            "thanh lý 100%, nên tỉ lệ thấp hơn. Đừng đọc đó là 'ít thừa hơn'."
        ),
        "en": (
            "The 'times the minimum' ratio is high in the quiet window because positions only "
            "just crossed the threshold, so the minimum is tiny. Cascades have many cases below "
            "HF 0.95, where Aave requires 100% liquidation, so the ratio is lower. Do not read "
            "that as 'less excessive'."
        ),
    },
    "c_h_v4": {"vi": "2. Nếu là Aave V4 thì sao?", "en": "2. What if it had been Aave V4?"},
    "c_v4_howto": {
        "vi": (
            "Mỗi hàng là một spoke (thị trường con) của V4 liệt kê tài sản thế chấp đó. 'Tỉ lệ "
            "bonus' là bonus chia cho số nợ đã trả, nên so sánh được dù V4 trả nợ nhiều hơn mỗi "
            "lần. Kết quả **đổi dấu theo spoke**: V4 rẻ hơn V3 ở BlueChip, nhưng ngang hoặc đắt "
            "hơn ở Main. Ánh xạ từ vị thế V3 sang V4 là một giả định chưa được kiểm chứng."
        ),
        "en": (
            "Each row is a V4 spoke (sub-market) that lists the collateral. 'Bonus rate' is bonus "
            "divided by debt repaid, so it is comparable even though V4 repays more per call. The "
            "result **flips sign by spoke**: V4 is cheaper than V3 on BlueChip but equal or "
            "dearer on Main. Mapping a V3 position onto V4 is an assumption that has not been "
            "validated."
        ),
    },
    "c_window": {"vi": "Cửa sổ", "en": "Window"},
    "c_col_spoke": {"vi": "Spoke / tài sản", "en": "Spoke / asset"},
    "c_col_n": {"vi": "Số vụ", "en": "Cases"},
    "c_col_repaid_x": {"vi": "V4 trả nợ gấp (lần)", "en": "V4 repays (x)"},
    "c_col_rate_v3": {"vi": "Tỉ lệ bonus V3 (%)", "en": "V3 bonus rate (%)"},
    "c_col_rate_v4": {"vi": "Tỉ lệ bonus V4 (%)", "en": "V4 bonus rate (%)"},
    "c_col_worse": {"vi": "Tỉ lệ vụ V4 tệ hơn", "en": "Share where V4 is worse"},
    "c_chart_rate": {"vi": "Tỉ lệ bonus (%)", "en": "Bonus rate (%)"},
    "c_regime": {
        "vi": (
            "Theo từng vị thế, qua các spoke: **{better}** vị thế V4 luôn tốt hơn, **{worse}** "
            "vị thế V4 luôn tệ hơn, **{dep}** vị thế phụ thuộc vào spoke."
        ),
        "en": (
            "Per position, across spokes: V4 is always better for **{better}**, always worse for "
            "**{worse}**, and depends on the spoke for **{dep}**."
        ),
    },
    "c_h_after": {
        "vi": "3. Sau thanh lý, vị thế an toàn đến đâu?",
        "en": "3. How safe is the position afterwards?",
    },
    "c_after_howto": {
        "vi": (
            "V4 đưa HF về đúng mức mục tiêu của spoke (ví dụ 1.174 ở BlueChip, 1.24 ở Main). "
            "'Đóng hẳn' là nợ được trả hết hoặc bị xóa vì hết thế chấp. 'Vẫn dưới 1.0' là vị thế "
            "có thể bị thanh lý lại."
        ),
        "en": (
            "V4 returns HF to the spoke's own target (for example 1.174 on BlueChip, 1.24 on "
            "Main). 'Closed' means the debt was repaid in full or written off because no "
            "collateral remained. 'Still below 1.0' means the position can be liquidated again."
        ),
    },
    "c_col_scenario": {"vi": "Kịch bản", "en": "Scenario"},
    "c_col_closed": {"vi": "Đóng hẳn (%)", "en": "Closed (%)"},
    "c_col_median_hf": {"vi": "HF trung vị", "en": "Median HF"},
    "c_col_p10_hf": {"vi": "HF phân vị 10", "en": "HF 10th percentile"},
    "c_col_unsafe": {"vi": "Vẫn dưới 1.0 (%)", "en": "Still below 1.0 (%)"},
    "c_h_rescue": {
        "vi": "4. Cần nạp thêm bao nhiêu để không bị thanh lý?",
        "en": "4. How much would it take to avoid it?",
    },
    "c_rescue_howto": {
        "vi": (
            "Với mỗi vụ, lượng thế chấp tối thiểu cần nạp thêm để HF lên 1.0 tại đúng thời điểm "
            "giao dịch thanh lý. Tiền nạp thêm vẫn là của người vay, còn bonus là giá trị mất đi, "
            "nên đây không phải phép so sánh chi phí. Bỏ qua các vị thế 'vô vọng' (cần nạp nhiều "
            "hơn cả khoản nợ). Chưa tính giới hạn supply cap và số dư ví."
        ),
        "en": (
            "For each case, the least extra collateral that lifts HF to 1.0 at the moment of the "
            "liquidation tx. A top-up stays the borrower's own money while the bonus is value "
            "lost, so this is not a cost comparison. 'Hopeless' positions (needing more than "
            "their whole debt) are left out. Supply caps and wallet balances are not checked."
        ),
    },
    "c_rescue_median": {
        "vi": "Nạp thêm / thế chấp, trung vị (%)",
        "en": "Top-up / collateral, median (%)",
    },
    "c_rescue_p90": {
        "vi": "Nạp thêm / thế chấp, phân vị 90 (%)",
        "en": "Top-up / collateral, 90th pct (%)",
    },
    "c_rescue_hf_hi": {"vi": "Chỉ cần (%) khi HF 0.99-1.0", "en": "Needed (%) when HF is 0.99-1.0"},
    "c_rescue_hf_lo": {
        "vi": "Chỉ cần (%) khi HF dưới 0.95",
        "en": "Needed (%) when HF is below 0.95",
    },
    "c_rescue_share": {
        "vi": "Thiệt hại tránh được lớn hơn vốn cần nạp",
        "en": "Loss avoided exceeds capital needed",
    },
    "c_rescue_hopeless": {"vi": "Vị thế vô vọng", "en": "Hopeless positions"},
    "c_h_real": {
        "vi": "5. V4 thật đã làm gì? (235 sự kiện)",
        "en": "5. What V4 actually did (235 events)",
    },
    "c_real_body": {
        "vi": (
            "Từ khi V4 chạy trên mainnet có **{n}** sự kiện thanh lý thật ({repaid} nợ). Mẫu rất "
            "êm: **{calm}** vụ có HF trước thanh lý từ 0.99 đến 1.0, chỉ {deep} vụ dưới 0.95. "
            "Sau thanh lý, HF trung vị là **{hf_after}** và {unsafe} vụ còn dưới 1.0. Bonus "
            "thực nhận trung vị {bonus}%. Bonus thừa trên mỗi đô nợ trả là **{excess}%** "
            "(khoảng tin cậy 95%: {lo}% đến {hi}%), so với {v3q}% ({v3lo}% đến {v3hi}%) ở V3 "
            "giai đoạn yên tĩnh."
        ),
        "en": (
            "Since V4 went live on mainnet there have been **{n}** real liquidation events "
            "({repaid} of debt). The sample is calm: **{calm}** cases had HF between 0.99 and "
            "1.0 before the liquidation, only {deep} below 0.95. Afterwards the median HF is "
            "**{hf_after}** and {unsafe} case(s) are still below 1.0. The median realised bonus "
            "is {bonus}%. Excess bonus per dollar repaid is **{excess}%** (95% confidence "
            "interval {lo}% to {hi}%), against {v3q}% ({v3lo}% to {v3hi}%) for V3 in the quiet "
            "period."
        ),
    },
    "c_real_overlap": {
        "vi": "Hai khoảng tin cậy chồng nhau: **chưa đủ bằng chứng để nói V4 làm giảm hay tăng thanh lý thừa**.",
        "en": "The intervals overlap: **there is not enough evidence to say V4 reduced or increased over-liquidation**.",
    },
    "c_real_differ": {
        "vi": "Hai khoảng tin cậy không chồng nhau: sự khác biệt giữa V3 và V4 có ý nghĩa thống kê trên mẫu này.",
        "en": "The intervals do not overlap: the V3-V4 difference is statistically meaningful on this sample.",
    },
    "c_real_caveat": {
        "vi": (
            "Hạn chế: mẫu nhỏ (chỉ 5/13 spoke có sự kiện), vị thế nhỏ, không có premium debt, và "
            "chưa có đợt sụp mạnh nào trên V4 để so với hai cascade của V3."
        ),
        "en": (
            "Limits: small sample (only 5 of 13 spokes have events), small positions, no premium "
            "debt, and no sharp crash on V4 yet to compare with the two V3 cascades."
        ),
    },
    "h_rescue": {
        "vi": "Cần làm gì để không bị thanh lý?",
        "en": "What would have prevented the liquidation?",
    },
    "rescue_howto": {
        "vi": (
            "Mỗi hàng là một cách riêng lẻ (không cộng dồn) để đưa HF về 1.0 vào đúng thời điểm "
            "giao dịch thanh lý: nạp thêm một loại tài sản thế chấp, hoặc trả bớt một khoản nợ. "
            "Con số là mức tối thiểu tính đến từng wei bằng cùng công thức đã đối chiếu với "
            "Aave. Vì đây là thời điểm HF thấp nhất của đợt giá giảm, lượng này cũng đủ cho "
            "mọi block trước đó. Công cụ không kiểm tra giới hạn supply/borrow, trạng thái "
            "đóng băng của reserve hay số dư ví của người vay."
        ),
        "en": (
            "Each row is a separate way (not cumulative) to bring HF back to 1.0 at the exact "
            "moment of the liquidation tx: supply more of one collateral asset, or repay part "
            "of one debt. Amounts are the exact minimum, computed with the same formula that "
            "was checked against Aave. Since this is the lowest point of the price drop, the "
            "amount is also enough for every earlier block. The tool does not check supply/"
            "borrow caps, frozen reserves, or the borrower's wallet balance."
        ),
    },
    "rescue_topup": {"vi": "Nạp thêm thế chấp", "en": "Supply more collateral"},
    "rescue_repay": {"vi": "Trả bớt nợ", "en": "Repay debt"},
    "col_action": {"vi": "Hành động", "en": "Action"},
    "col_asset": {"vi": "Tài sản", "en": "Asset"},
    "col_amount": {"vi": "Số lượng tối thiểu", "en": "Minimum amount"},
    "col_usd": {"vi": "Giá trị (USD)", "en": "Value (USD)"},
    "col_hf_after": {"vi": "HF sau đó", "en": "HF afterwards"},
    "rescue_none": {
        "vi": "Vị thế này đã an toàn ở thời điểm giao dịch, không cần thêm gì.",
        "en": "This position was already safe at the time of the tx; nothing is needed.",
    },
    "rescue_vs_loss": {
        "vi": (
            "Để so sánh: nạp **{topup}** thế chấp (rẻ nhất trong các cách trên) là thứ người "
            "vay cần để giữ nguyên vị thế, còn thanh lý đã khiến họ mất **{bonus}** tiền bonus "
            "và buộc bán **{seized}** thế chấp."
        ),
        "en": (
            "For scale: supplying **{topup}** more collateral (the cheapest option above) was "
            "what the borrower needed to keep the position, while the liquidation cost them "
            "**{bonus}** in bonus and forced the sale of **{seized}** of collateral."
        ),
    },
    "v4_howto": {
        "vi": (
            "Mỗi hàng là một spoke (thị trường con) của V4 có luật riêng. 'V4 giúp bạn tiết "
            "kiệm' là số dương nếu người vay mất ít hơn ở V4, số âm nếu mất nhiều hơn. Hai "
            "spoke có thể cho kết luận ngược nhau."
        ),
        "en": (
            "Each row is a V4 spoke (sub-market) with its own rules. 'V4 saves you' is "
            "positive if the borrower loses less on V4 and negative if more. Two spokes can "
            "give opposite verdicts."
        ),
    },
    "verify_howto": {
        "vi": (
            "Để không phải tin lời công cụ, chúng tôi tính lại vụ này bằng công thức của Aave "
            "rồi đối chiếu với dữ liệu thật ghi trên blockchain (sự kiện thanh lý và các lệnh "
            "chuyển token). Hai bên khớp tới từng wei."
        ),
        "en": (
            "So you do not have to take the tool's word for it, we recompute this case with "
            "Aave's formulas and compare against the real data recorded on the blockchain (the "
            "liquidation event and the token transfers). They match to the wei."
        ),
    },
}


def lang() -> str:
    return st.session_state.get("lang", "vi")


def language_selector() -> None:
    """Sidebar picker; the choice lives in ``session_state`` so every page shares it."""
    codes = list(LANGS)
    st.sidebar.selectbox(
        STRINGS["language"][lang()],
        codes,
        index=codes.index(lang()),
        format_func=LANGS.get,
        key="lang",
    )


def t(key: str, **fmt) -> str:
    text = STRINGS[key][lang()]
    return text.format(**fmt) if fmt else text
