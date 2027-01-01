"""Small text helpers for Indian-language name matching.

Hindi speech recognition returns Devanagari, while saved names are usually typed
in Roman Hinglish (``Ramu``). These helpers convert Devanagari to a rough Latin
form and build a phonetic key so ``रामू``, ``raamoo`` and ``Ramu`` match.
"""

from __future__ import annotations

import re
import unicodedata

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h", "ळ": "l",
    "क़": "q", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "r", "ढ़": "rh", "फ़": "f",
}
_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o",
}
_MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o",
}
_IGNORED = {"\u093c", "\u0902", "\u0901", "\u0903"}  # nukta, anusvara, chandrabindu, visarga
_VIRAMA = "\u094d"


def normalise_digits(text: str) -> str:
    return (text or "").translate(_DEVANAGARI_DIGITS)


def has_devanagari(text: str) -> bool:
    return bool(re.search(r"[\u0900-\u097F]", text or ""))


def transliterate_devanagari(text: str) -> str:
    """Rough Latin reading of Devanagari text. Good enough for name matching."""
    out: list[str] = []
    chars = list(unicodedata.normalize("NFC", text or ""))
    i = 0
    while i < len(chars):
        ch = chars[i]
        if ch in _IGNORED:
            i += 1
            continue
        if ch in _CONSONANTS:
            out.append(_CONSONANTS[ch])
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if nxt in _MATRAS:
                out.append(_MATRAS[nxt])
                i += 2
                continue
            if nxt == _VIRAMA:
                i += 2
                continue
            out.append("a")
            i += 1
            continue
        if ch in _VOWELS:
            out.append(_VOWELS[ch])
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def phonetic_key(text: str) -> str:
    """Collapse common spelling variants: aa->a, ee->i, oo->u, w->v, etc."""
    raw = transliterate_devanagari(text or "") if has_devanagari(text or "") else (text or "")
    raw = raw.lower()
    raw = re.sub(r"[^a-z0-9]+", " ", raw).strip()
    raw = re.sub(r"chh", "ch", raw)
    raw = re.sub(r"ph", "f", raw)
    raw = raw.replace("w", "v").replace("z", "j")
    raw = re.sub(r"aa+", "a", raw)
    raw = re.sub(r"ee+", "i", raw)
    raw = re.sub(r"oo+", "u", raw)
    raw = re.sub(r"ii+", "i", raw)
    raw = re.sub(r"uu+", "u", raw)
    # Devanagari's inherent final 'a' (मोहन -> mohana) is usually silent in names.
    raw = " ".join(re.sub(r"a$", "", tok) for tok in raw.split() if tok)
    raw = re.sub(r"\s+", " ", raw).strip()
    return raw


def name_key(text: str) -> str:
    return phonetic_key(text)


def key_tokens(text: str) -> list[str]:
    return [tok for tok in name_key(text).split() if tok]
