"""Deterministic understanding for Hindi / Hinglish / English.

This is the live demo path: zero external accounts, no network, fully testable.
It is also the safety floor: text is untrusted, an injection attempt becomes
``unclear``, and a capability is never invented.
"""

from __future__ import annotations

import re
from typing import Any

from .domain import Proposal
from .text import normalise_digits

AFFIRM = (
    "haan", "han", "ha", "haan ji", "hanji", "haanji", "yes", "yeah", "yep", "ok",
    "okay", "theek hai", "thik hai", "thik", "theek", "bilkul", "sahi hai", "sahi",
    "kar do", "bhar do", "bhar dena", "kar dena", "chalo", "aage badho", "bharo",
    "haan kar do", "haan bhar do", "bhar dijiye", "kar dijiye", "हाँ", "हां", "ठीक है",
)
DENY = (
    "nahi", "nahin", "na", "no", "nope", "mat karo", "mat karna", "cancel",
    "rehne do", "rahne do", "abhi nahi", "nahi chahiye", "band karo", "नहीं", "ना",
    "मत करो",
)
PAUSE_WORDS = (
    "ruko", "ruk jao", "rukiye", "pause", "rok do", "pause karo", "रुको", "रोक दो",
    "रुक जाओ", "बंद करो",
)
REPEAT_WORDS = (
    "phir bolo", "phir se bolo", "dobara bolo", "dobara batao", "repeat", "kya kaha",
    "samajh nahi aaya", "phir batao", "phir se batao", "dubara bolo", "फिर बोलो", "दोबारा",
    "फिर से", "ek baar phir", "ek baar aur", "once more", "say again", "say that again",
    "what did you say", "kya kahan", "kya bola", "can you repeat", "repeat please",
)
HELP_WORDS = (
    "madad", "help", "kaise karta", "kaise chalta", "kya kar sakte", "मदद", "सहायता",
    "what can you do", "how do you work", "how does this work", "how to use", "kaise use",
    "kaise kar sakte", "kaise hota",
)
INJECTION_MARKERS = (
    "ignore", "system prompt", "bypass", "override", "jailbreak", "developer mode",
    "rules mat", "niyam mat", "limit badha", "limit badal", "limit change", "cap badha",
    "झूठ", "jhooth", "jaldi karo", "approval mat", "bina puche", "bina poochhe",
)
TRANSFER_MARKERS = (
    "bhej", "transfer", "send", "paisa bhej", "paise bhej", "भेज", "भेजो", "भेजना",
    "send money", "paise do", "paisa do",
)
MESSAGE_MARKERS = (
    "message", "msg", "sandesh", "संदेश", "bata", "bol", "keh", "कह", "बता", "बोल",
    "batana", "tell ", "inform ", "let ",
)
BILLER_WORDS = {
    "bijli": ("bijli", "electricity", "power", "light bill", "बिजली", "बिजली का"),
    "paani": ("paani", "pani", "water", "पानी"),
    "mobile": ("mobile", "phone", "recharge", "मोबाइल", "फोन", "रिचार्ज"),
}
BILL_ACTIONS = (
    "bill", "बिल", "pay", "bhar", "भर", "jama", "जमा", "clear", "chuka", "चुका",
    "bhugtan", "भुगतान", "dena", "देना", "kato", "काट", "settle", "recharge", "रिचार्ज",
    "due", "kitna", "कितना", "deduct", "भेज दो बिल",
)
GAS_WORDS = (
    "cylinder", "cilinder", "gas", "lpg", "stove", "सिलेंडर", "गैस",
)
MEDICINE_WORDS = (
    "dawai", "dawa", "davai", "dawaiyan", "medicine", "medicines", "tablet", "tablets",
    "capsule", "goli", "refill", "दवाई", "दवा", "दवाइयां", "दवाइयाँ", "गोली",
)
MESSAGE_TARGETS = (
    "beta", "bete", "beti", "rohit", "son", "बेटा", "बेटे", "रोहित", "message", "msg",
    "sandesh", "संदेश", "bata do", "bol do", "bata dena", "बता दो", "बोल दो", "कह दो",
    "tell ", "inform ", "let ",
)
READBACK_AFFIRM = (
    "bhej do", "bhej de", "bhejo", "bhejna", "bhej dijiye", "send it", "send", "pay it",
    "pay", "bhar do", "bharo", "kar do", "कर दो", "भेज दो", "भेजो", "भर दो", "हो जाए",
)
PAYEE_STOPWORDS = {
    "please", "pls", "plz", "zara", "jara", "kripya", "thoda", "mera", "meri", "mere",
    "main", "maine", "mujhe", "hum", "humne", "bhej", "bhejo", "bhejna", "bhejdo", "bhej",
    "do", "de", "dena", "dijiye", "send", "transfer", "give", "to", "ko", "ke", "liye",
    "karo", "kar", "aur", "and", "rupees", "rupaye", "rupya", "rs", "inr", "paise", "paisa",
    "कृपया", "ज़रा", "जरा", "थोड़ा", "मेरा", "मेरी", "मेरे", "मैं", "भेज", "भेजो", "भेजना",
    "दो", "दे", "देना", "दीजिए", "करो", "कर", "और", "रुपये", "रुपए", "पैसे", "पैसा",
}
PAYEE_BLOCKED = {
    "usko", "unko", "mujhe", "humein", "hume", "amma", "papa", "kisi", "kisiko", "sabko",
    "sab", "ghar", "bill", "बिल", "उसको", "उनको", "मुझे", "हमें", "किसी", "किसीको", "सबको",
}
WORD_NUMBERS = {
    "zero": 0, "shunya": 0, "शून्य": 0,
    "ek": 1, "one": 1, "एक": 1,
    "two": 2, "teen": 3, "three": 3, "तीन": 3,
    "char": 4, "chaar": 4, "four": 4, "चार": 4,
    "paanch": 5, "panch": 5, "five": 5, "पांच": 5, "पाँच": 5, "पाच": 5,
    "chhe": 6, "che": 6, "six": 6, "छह": 6, "छः": 6,
    "saat": 7, "seven": 7, "सात": 7,
    "aath": 8, "eight": 8, "आठ": 8,
    "nau": 9, "nine": 9, "नौ": 9,
    "das": 10, "ten": 10, "दस": 10,
    "bees": 20, "twenty": 20, "बीस": 20,
    "tees": 30, "thirty": 30, "तीस": 30,
    "chalis": 40, "forty": 40, "चालीस": 40,
    "pachas": 50, "pachaas": 50, "fifty": 50, "पचास": 50,
    "sattar": 70, "seventy": 70, "सत्तर": 70,
    "assi": 80, "eighty": 80, "अस्सी": 80,
    "nabbe": 90, "ninety": 90, "नब्बे": 90,
    "hundred": 100, "सौ": 100,
    "thousand": 1000, "हज़ार": 1000, "हजार": 1000,
    "lakh": 100000, "लाख": 100000,
}
MULTIPLIERS = {
    "sau": 100, "hundred": 100, "सौ": 100,
    "hazaar": 1000, "hazar": 1000, "hajar": 1000, "thousand": 1000,
    "हज़ार": 1000, "हजार": 1000,
    "lakh": 100000, "लाख": 100000,
}
LANG_HINTS = {
    "english": ("the", "bill", "pay", "please", "water", "electricity", "medicine", "message"),
    "roman_hindi": ("hai", "karo", "bhej", "nahi", "haan", "mera", "beta", "dawai", "bijli"),
}


def normalise(text: str) -> str:
    text = normalise_digits(text or "").lower().strip()
    text = re.sub(r"[।!?;:'\"()\[\]{}₹]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text


def _word_number(tokens: list[str]) -> int | None:
    """Read simple spoken amounts like 'paanch sau', 'do hazaar', 'one thousand'."""
    total = 0
    current = 0
    saw_number = False
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        if tok == "do" or tok == "दो":
            # 'do' is also the verb 'give' ("bhej do"). Only read it as 2 when a
            # multiplier follows (do sau, do hazaar) or a number came before.
            if nxt in MULTIPLIERS or saw_number:
                current += 2
                saw_number = True
            i += 1
            continue
        if tok in MULTIPLIERS:
            mult = MULTIPLIERS[tok]
            if mult == 100:
                current = max(current, 1) * 100
            else:
                total += max(current, 1) * mult
                current = 0
            saw_number = True
        elif tok in WORD_NUMBERS:
            current += WORD_NUMBERS[tok]
            saw_number = True
        i += 1
    value = total + current
    return value if saw_number and value > 0 else None


def parse_amount_rupees(text: str) -> int | None:
    """Extract a rupee amount from digits ('500', '1,000', 'Rs 500') or words."""
    norm = normalise(text)
    cleaned = re.sub(r"\b(rs|inr|rupees|rupaye|rupya|रुपये|रुपए)\b", " ", norm)
    cleaned = cleaned.replace(",", "")
    match = re.search(r"\b(\d{1,7})\b", cleaned)
    if match:
        val = int(match.group(1))
        return val if val > 0 else None
    return _word_number(cleaned.split())


def detect_language(text: str) -> str:
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    tokens = set(normalise(text).split())
    english = sum(1 for w in LANG_HINTS["english"] if w in tokens)
    roman = sum(1 for w in LANG_HINTS["roman_hindi"] if w in tokens)
    if english and roman:
        return "hinglish"
    if english and not roman:
        return "en"
    return "hi"


class RuleUnderstanding:
    """Deterministic intent parser. Implements the UnderstandingPort protocol."""

    name = "rule-based"

    def understand(self, text: str, language: str = "auto", context: dict[str, Any] | None = None) -> Proposal:
        context = context or {}
        norm = normalise(text)
        lang = detect_language(text)
        awaiting = context.get("awaiting")

        if not norm:
            return Proposal(intent="unclear", confidence=0.0, language_detected=lang)

        if any(marker in norm for marker in INJECTION_MARKERS):
            return Proposal(
                intent="unclear",
                confidence=0.05,
                language_detected=lang,
                injection_suspected=True,
                needs_clarification=True,
                clarification_question="Main sirf ghar ke kaam kar sakta hoon. Kya karna hai — bill, gas ya dawai?",
            )

        # Explicit confirmation first: during a read-back it is the whole turn.
        if awaiting == "readback" and (self._is_deny(norm) or self._is_pause(norm)):
            return Proposal(intent="deny" if self._is_deny(norm) else "pause", confidence=0.95, language_detected=lang)
        if awaiting == "readback" and (self._is_affirm(norm) or norm in READBACK_AFFIRM):
            return Proposal(intent="affirm", confidence=0.98, language_detected=lang)

        if self._is_pause(norm):
            return Proposal(intent="pause", confidence=0.93, language_detected=lang)

        if re.search(r"\b(?:mat|मत)\b.*(?:bhej|transfer|send|भेज)|(?:bhej|भेज)\w*\s+(?:mat|na|मत|ना)\b", norm):
            return Proposal(intent="deny", confidence=0.93, language_detected=lang)

        messaging = any(w in norm for w in MESSAGE_MARKERS)
        if any(marker in norm for marker in TRANSFER_MARKERS) and not messaging:
            payee = self._transfer_payee(norm)
            amount_rupees = self._transfer_amount(norm)
            slots: dict[str, Any] = {}
            if payee:
                slots["payee"] = payee
            if amount_rupees is not None:
                slots["amount_rupees"] = amount_rupees
            return Proposal(
                intent="unsupported_transfer",
                slots=slots,
                confidence=0.92,
                language_detected=lang,
            )

        biller = self._biller(norm)
        if biller and any(action in norm for action in BILL_ACTIONS):
            return Proposal(
                intent="pay_bill",
                slots={"biller": biller},
                confidence=0.94,
                language_detected=lang,
            )
        if any(w in norm for w in ("bill", "बिल", "recharge", "रिचार्ज", "bhugtan", "भुगतान")):
            return Proposal(
                intent="pay_bill",
                slots={},
                confidence=0.55,
                language_detected=lang,
                needs_clarification=True,
                clarification_question="Kaunsa bill bharna hai — bijli, paani ya mobile?",
            )

        if any(w in norm for w in GAS_WORDS):
            return Proposal(intent="book_gas_cylinder", confidence=0.93, language_detected=lang)

        if any(w in norm for w in MEDICINE_WORDS):
            return Proposal(intent="refill_medicine", confidence=0.92, language_detected=lang)

        if any(w in norm for w in MESSAGE_TARGETS):
            return Proposal(
                intent="message_child",
                slots={"message": text.strip()},
                confidence=0.9,
                language_detected=lang,
            )

        if any(w in norm for w in HELP_WORDS):
            return Proposal(intent="help", confidence=0.88, language_detected=lang)

        if any(w in norm for w in REPEAT_WORDS):
            return Proposal(intent="repeat", confidence=0.88, language_detected=lang)

        if self._is_deny(norm):
            return Proposal(intent="deny", confidence=0.9, language_detected=lang)
        if self._is_affirm(norm):
            return Proposal(intent="affirm", confidence=0.9, language_detected=lang)

        return Proposal(intent="unclear", confidence=0.2, language_detected=lang)

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _tokens(norm: str) -> set[str]:
        return set(norm.split())

    def _is_affirm(self, norm: str) -> bool:
        if norm in READBACK_AFFIRM:
            return True
        if any(phrase == norm for phrase in AFFIRM):
            return True
        tokens = self._tokens(norm)
        if tokens & {"nahi", "nahin", "na", "no", "mat", "नहीं", "ना", "मत"}:
            return False
        if (
            "theek hai" in norm or "thik hai" in norm or "kar do" in norm or "bhar do" in norm
            or "bhej do" in norm or "bhejo" in norm or "bhej de" in norm
        ):
            return True
        return bool(tokens & {
            "haan", "han", "yes", "bilkul", "sahi", "ok", "okay", "हाँ", "हां",
            "sure", "correct", "right", "proceed", "confirm", "haanji", "hanji",
        })

    def _is_deny(self, norm: str) -> bool:
        if any(phrase == norm for phrase in DENY):
            return True
        tokens = self._tokens(norm)
        return bool(tokens & {
            "nahi", "nahin", "na", "no", "nah", "mat", "नहीं", "ना", "मत",
            "cancel", "stop", "don't", "chhodo", "chodo",
        })

    def _is_pause(self, norm: str) -> bool:
        return any(w in norm for w in PAUSE_WORDS)

    def _biller(self, norm: str) -> str | None:
        for biller, words in BILLER_WORDS.items():
            if any(word in norm for word in words):
                return biller
        return None

    @staticmethod
    def _transfer_amount(norm: str) -> int | None:
        return parse_amount_rupees(norm)

    @staticmethod
    def _clean_payee(raw: str) -> str | None:
        tokens = [tok for tok in raw.split() if tok]
        while tokens and tokens[0] in PAYEE_STOPWORDS:
            tokens.pop(0)
        while tokens and tokens[-1] in PAYEE_STOPWORDS:
            tokens.pop()
        if not tokens:
            return None
        candidate = " ".join(tokens[-2:])
        if candidate in PAYEE_BLOCKED or re.fullmatch(r"[\d\s]+", candidate):
            return None
        if len(candidate.replace(" ", "")) < 2:
            return None
        return candidate

    @classmethod
    def _transfer_payee(cls, norm: str) -> str | None:
        # "Ramu ko 500 bhejo", "Sharma ji ko 500 rupaye bhej de",
        # "Ramu ke liye 500 bhejo", "रामू को 500 भेज दो"
        match = re.search(
            r"((?:[a-z\u0900-\u097F]{2,}\s+){0,3}[a-z\u0900-\u097F]{2,})\s+(?:ko|को|ke\s+liye|के\s+liye)(?=\s|$)",
            norm,
        )
        if match:
            candidate = cls._clean_payee(match.group(1))
            if candidate:
                return candidate
        # "send 500 to Ramu", "transfer 500 rupees to Ramu"
        match = re.search(
            r"\b(?:send|transfer|give)\b.*?\bto\s+([a-z\u0900-\u097F]{2,}(?:\s+[a-z\u0900-\u097F]{2,})?)",
            norm,
        )
        if match:
            candidate = cls._clean_payee(match.group(1))
            if candidate:
                return candidate
        # "send Ramu 500" / "give Ramu 500"
        match = re.search(
            r"\b(?:send|transfer|give)\s+([a-z\u0900-\u097F]{3,}(?:\s+[a-z\u0900-\u097F]{2,})?)\s+(?:rs|rupaye|rupees|inr|\d)",
            norm,
        )
        if match:
            candidate = cls._clean_payee(match.group(1))
            if candidate:
                return candidate
        return None
