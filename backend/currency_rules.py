from __future__ import annotations

import re
from typing import Dict, Optional

_LANG_TO_CURRENCY: Dict[str, str] = {
    "zh": "CNY",
    "zh-hant": "TWD",
    "zh-hant-hk": "HKD",
    "zh-hant-tw": "TWD",
    "en": "USD",
    "ja": "JPY",
    "ko": "KRW",
    "de": "EUR",
    "fr": "EUR",
    "it": "EUR",
    "es": "EUR",
    "pt": "EUR",
    "nl": "EUR",
    "ru": "RUB",
    "th": "THB",
    "vi": "VND",
    "id": "IDR",
    "ms": "MYR",
    "tr": "TRY",
    "uk": "UAH",
    "he": "ILS",
    "hi": "INR",
    "ar": "SAR",
}

_SYMBOL_TO_CODE: Dict[str, str] = {
    "$": "USD",
    "¥": "JPY",
    "￥": "CNY",
    "€": "EUR",
    "£": "GBP",
    "₩": "KRW",
    "₹": "INR",
    "₽": "RUB",
    "₫": "VND",
    "฿": "THB",
    "₺": "TRY",
    "₴": "UAH",
    "₪": "ILS",
}

_CURRENCY_CODE_RE = re.compile(r"\b([A-Z]{3})\b")
_DIGIT_RE = re.compile(r"\d")
_SYMBOL_BEFORE_NUMBER_RE = re.compile(
    r"([$¥￥€£₩₹₽₫฿₺₴₪])\s*(\d[\d,]*(?:\.\d+)?)"
)
_NUMBER_BEFORE_SYMBOL_RE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*([$¥￥€£₩₹₽₫฿₺₴₪])"
)
_CODE_BEFORE_NUMBER_RE = re.compile(
    r"\b([A-Z]{3})\b\s*(\d[\d,]*(?:\.\d+)?)"
)
_NUMBER_BEFORE_CODE_RE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*\b([A-Z]{3})\b"
)
_FIRST_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
_WORD_PREFIX_BEFORE_NUMBER_RE = re.compile(
    r"[A-Za-z\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]{1,12}\s*(?=\d[\d,]*(?:\.\d+)?)"
)
_NUMBER_BEFORE_CURRENCY_WORD_RE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*(美元|美金|日元|日圆|韓元|韩元|人民币|港币|円|엔|원|ウォン|ドル|元)"
)


def _has_strict_money_token(text: str) -> bool:
    if not text:
        return False
    return bool(
        _SYMBOL_BEFORE_NUMBER_RE.search(text)
        or _NUMBER_BEFORE_SYMBOL_RE.search(text)
        or _CODE_BEFORE_NUMBER_RE.search(text)
        or _NUMBER_BEFORE_CODE_RE.search(text)
    )


def _has_currency_symbol(text: str) -> bool:
    return any(sym in text for sym in _SYMBOL_TO_CODE)


def _has_currency_code(text: str) -> bool:
    return bool(_CURRENCY_CODE_RE.search(text))


def _has_digit(text: str) -> bool:
    return bool(_DIGIT_RE.search(text))


def _normalize_lang(code: Optional[str]) -> str:
    if not code:
        return ""
    return str(code).strip().lower().replace("_", "-")


def currency_code_for_target_lang(target_lang: Optional[str]) -> Optional[str]:
    key = _normalize_lang(target_lang)
    if not key:
        return None
    if key in _LANG_TO_CURRENCY:
        return _LANG_TO_CURRENCY[key]
    short = key.split("-")[0]
    return _LANG_TO_CURRENCY.get(short)


def should_apply_currency_rule(source_text: str, translated_text: str) -> bool:
    s = source_text or ""
    t = translated_text or ""
    return _has_strict_money_token(s) or _has_strict_money_token(t)


def apply_currency_code_rule(text: str, target_currency_code: str) -> str:
    out = text or ""
    before = out
    out = _SYMBOL_BEFORE_NUMBER_RE.sub(
        lambda m: f"{target_currency_code}{m.group(2)}", out
    )
    out = _NUMBER_BEFORE_SYMBOL_RE.sub(
        lambda m: f"{m.group(1)} {target_currency_code}", out
    )
    out = _CODE_BEFORE_NUMBER_RE.sub(
        lambda m: f"{target_currency_code}{m.group(2)}", out
    )
    out = _NUMBER_BEFORE_CODE_RE.sub(
        lambda m: f"{m.group(1)} {target_currency_code}", out
    )
    out = _NUMBER_BEFORE_CURRENCY_WORD_RE.sub(
        lambda m: f"{target_currency_code}{m.group(1)}", out
    )
    # 若源文是严格金额格式，但译文里被翻译成货币名称（不含代码/符号），兜底在首个数字前补代码。
    if out == before and _FIRST_NUMBER_RE.search(out):
        if _WORD_PREFIX_BEFORE_NUMBER_RE.search(out):
            out = _WORD_PREFIX_BEFORE_NUMBER_RE.sub(target_currency_code, out, count=1)
        else:
            out = _FIRST_NUMBER_RE.sub(
                lambda m: f"{target_currency_code}{m.group(0)}", out, count=1
            )
    return out
