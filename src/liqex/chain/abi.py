"""Minimal ABI encode/decode helpers.

Working at the selector level (rather than with full contract objects) keeps the
cache key for every read explicit and stable.
"""

from __future__ import annotations

from eth_abi import decode as abi_decode
from eth_abi import encode as abi_encode
from eth_utils import keccak


def selector(signature: str) -> bytes:
    """``"getAssetPrice(address)"`` -> 4-byte selector."""
    return keccak(text=signature)[:4]


def event_topic(signature: str) -> str:
    """``"LiquidationCall(address,address,address,uint256,uint256,address,bool)"`` -> topic0."""
    return "0x" + keccak(text=signature).hex()


def _arg_types(signature: str) -> list[str]:
    inner = signature[signature.index("(") + 1 : signature.rindex(")")]
    return [t.strip() for t in inner.split(",") if t.strip()]


def encode_call(signature: str, args: tuple = ()) -> str:
    """Build calldata for a function signature, e.g. ``"balanceOf(address)"``."""
    types = _arg_types(signature)
    if len(types) != len(args):
        raise ValueError(f"{signature} expects {len(types)} args, got {len(args)}")

    data = selector(signature) + (abi_encode(types, list(args)) if types else b"")
    return "0x" + data.hex()


def decode_result(types: list[str], raw: bytes) -> tuple:
    if not raw:
        raise ValueError(f"empty return data, expected {types}")
    return abi_decode(types, raw)


def decode_single(output_type: str, raw: bytes):
    return decode_result([output_type], raw)[0]


def topic_to_address(topic: str) -> str:
    """Indexed address topics are left-padded to 32 bytes."""
    return "0x" + topic[-40:]


def to_checksum(addr: str) -> str:
    from eth_utils import to_checksum_address

    return to_checksum_address(addr)
