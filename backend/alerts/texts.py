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


# Browser notifications: a title and a one-line body in the language the device asked for.
PUSH_ROSE = {"en": "Risk up to {level}", "ur": "خطرہ بڑھ کر {level} ہو گیا", "ar": "ارتفع الخطر إلى {level}"}
PUSH_EASED = {"en": "Risk eased to {level}", "ur": "خطرہ کم ہو کر {level} ہو گیا", "ar": "انخفض الخطر إلى {level}"}
PUSH_TEST = {
    "en": ("Notifications are on", "Lanecast will tell you here when the weather risk on a trip changes."),
    "ur": ("اطلاعات آن ہیں", "کسی سفر پر موسم کا خطرہ بدلنے پر Lanecast آپ کو یہاں بتائے گا۔"),
    "ar": ("الإشعارات مفعّلة", "سينبّهك Lanecast هنا عندما يتغيّر خطر الطقس على رحلة."),
}
RTL = {"ur", "ar"}


def push_title(rose: bool, value: int, lang: str = "en") -> str:
    words = PUSH_ROSE if rose else PUSH_EASED
    return words.get(lang, words["en"]).format(level=level(value, lang))


# The morning digest as a notification: how many trips need attention today.
DIGEST_ATTENTION = {
    "en": "Today's trips: {n} need attention",
    "ur": "آج کے سفر: {n} پر توجہ دیں",
    "ar": "رحلات اليوم: {n} تحتاج انتباهًا",
}
DIGEST_CLEAR = {
    "en": "Today's trips: no high risk",
    "ur": "آج کے سفر: کوئی بڑا خطرہ نہیں",
    "ar": "رحلات اليوم: لا خطر مرتفع",
}
DIGEST_CHECKED = {"en": "{n} trips checked", "ur": "{n} سفر چیک ہوئے", "ar": "تم فحص {n} رحلات"}


# A driver's road report, as a notification for the fleet team.
REPORT_KIND = {
    "closed": {"en": "Road closed", "ur": "سڑک بند", "ar": "طريق مغلق"},
    "accident": {"en": "Accident", "ur": "حادثہ", "ar": "حادث"},
    "flooding": {"en": "Flooding", "ur": "سیلابی پانی", "ar": "فيضان"},
    "weather": {"en": "Worse weather than forecast", "ur": "موسم پیش گوئی سے خراب", "ar": "طقس أسوأ من المتوقع"},
    "other": {"en": "Problem on the road", "ur": "راستے میں مسئلہ", "ar": "مشكلة على الطريق"},
}
REPORT_TITLE = {"en": "Driver report: {kind}", "ur": "ڈرائیور کی اطلاع: {kind}", "ar": "بلاغ من السائق: {kind}"}


def report_title(kind: str, lang: str) -> str:
    label = REPORT_KIND.get(kind, REPORT_KIND["other"])
    return REPORT_TITLE.get(lang, REPORT_TITLE["en"]).format(kind=label.get(lang, label["en"]))
