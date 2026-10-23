"""Every UI string must exist in both languages and use the same format placeholders."""

import string

from liqex.app.i18n import LANGS, STRINGS


def _fields(text: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(text) if f}


def test_every_key_has_every_language():
    for key, variants in STRINGS.items():
        assert set(variants) == set(LANGS), key


def test_placeholders_match_across_languages():
    for key, variants in STRINGS.items():
        assert _fields(variants["vi"]) == _fields(variants["en"]), key
