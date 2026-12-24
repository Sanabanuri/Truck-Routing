"""Words for messages that leave the app (email, WhatsApp), in the driver's language.

The web app has its own translations; these few cover what the server writes.
"""

from __future__ import annotations

LEVELS = {
    "en": ["Low", "Moderate", "High", "Severe", "Do not travel"],
    "ur": ["کم", "درمیانہ", "زیادہ", "شدید", "سفر نہ کریں"],
    "ar": ["منخفض", "متوسط", "مرتفع", "شديد", "لا تسافر"],
}

FACTORS = {
    "en": {
        "wind": "strong wind",
        "rain": "heavy rain",
        "snow": "snow",
        "visibility": "fog / low visibility",
        "heat": "extreme heat",
        "dust": "dust storm",
        "flood": "flooding",
    },
    "ur": {
        "wind": "تیز ہوا",
        "rain": "شدید بارش",
        "snow": "برف باری",
        "visibility": "دھند / کم نظر",
        "heat": "شدید گرمی",
        "dust": "آندھی / گرد",
        "flood": "سیلاب",
    },
    "ar": {
        "wind": "رياح قوية",
        "rain": "أمطار غزيرة",
        "snow": "ثلوج",
        "visibility": "ضباب / رؤية ضعيفة",
        "heat": "حرارة شديدة",
        "dust": "عاصفة ترابية",
        "flood": "سيول",
    },
}

NONE = {"en": "none", "ur": "کوئی نہیں", "ar": "لا يوجد"}


def level(value: int, lang: str = "en") -> str:
    names = LEVELS.get(lang, LEVELS["en"])
    return names[max(0, min(value, len(names) - 1))]


def factors(names: list[str], lang: str = "en") -> str:
    words = FACTORS.get(lang, FACTORS["en"])
    sep = "، " if lang in {"ur", "ar"} else ", "
    return sep.join(words.get(n, n) for n in names) or NONE.get(lang, NONE["en"])
