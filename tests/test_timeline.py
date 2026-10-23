from __future__ import annotations

import pytest

from liqex.config.addresses import V3_CORE
from liqex.engine.types import AccountData
from liqex.forensics.timeline import (
    NO_DEBT,
    TimelinePoint,
    blocks_below_one,
    hf_timeline,
    timeline_blocks,
)

WAD = 10**18


def _pt(blocks_before: int, hf: int | None) -> TimelinePoint:
    return TimelinePoint(1000 - blocks_before, blocks_before, hf, 0, 0)


def test_blocks_are_oldest_first_and_end_just_before_the_liquidation():
    assert timeline_blocks(1000, points=4, step=5) == [984, 989, 994, 999]


def test_blocks_never_go_below_zero():
    assert timeline_blocks(3, points=5, step=2) == [0, 2]


def test_rejects_degenerate_window():
    with pytest.raises(ValueError):
        timeline_blocks(1000, points=0, step=5)


def test_timeline_reads_each_block_once_and_masks_no_debt():
    seen = []

    def reader(_rpc, _market, _user, block):
        seen.append(block)
        hf = NO_DEBT if block == 989 else 1_050_000_000_000_000_000 - (block - 984) * 10**16
        return AccountData(10, 5, 0, 0, hf)

    pts = hf_timeline(None, V3_CORE, "0x" + "11" * 20, 1000, points=4, step=5, reader=reader)
    assert seen == [984, 989, 994, 999]
    assert [p.blocks_before for p in pts] == [16, 11, 6, 1]
    assert pts[1].health_factor is None
    assert pts[0].health_factor == 1_050_000_000_000_000_000


class TestBlocksBelowOne:
    def test_unbroken_run_ending_at_newest_sample(self):
        pts = [_pt(16, 11 * 10**17), _pt(11, 99 * 10**16), _pt(6, 98 * 10**16), _pt(1, 97 * 10**16)]
        assert blocks_below_one(pts) == 11

    def test_none_when_newest_sample_is_healthy(self):
        assert blocks_below_one([_pt(6, 9 * 10**17), _pt(1, 12 * 10**17)]) is None

    def test_earlier_dip_does_not_extend_the_run(self):
        pts = [_pt(16, 9 * 10**17), _pt(11, 12 * 10**17), _pt(6, 12 * 10**17), _pt(1, 9 * 10**17)]
        assert blocks_below_one(pts) == 1

    def test_no_debt_breaks_the_run(self):
        assert blocks_below_one([_pt(6, None), _pt(1, 9 * 10**17)]) == 1
