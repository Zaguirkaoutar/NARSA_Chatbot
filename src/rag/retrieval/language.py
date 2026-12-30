"""Language normalization and a small bilingual retrieval vocabulary."""

import re
import unicodedata

ARABIC = re.compile(r"[\u0621-\u064a]")
ARABIC_LETTERS = str.maketrans("أإآٱى", "ااااي")

# These are query hints. The original question still goes to the encoder,
# and the response is always taken from documentary evidence.
ARABIC_HINTS = {
    "الفحص التقني": "contrôle technique",
    "الفحص الطبي": "visite médicale",
    "الفحص التكميلي": "contrôle complémentaire",
    "الفحص التقني التكميلي": "contrôle complémentaire",
    "التكميلي": "complémentaire",
    "تكلفة": "tarif",
    "تكلفه": "tarif",
    "اسعار": "tarif",
    "التعريفة": "tarif",
    "ثمن": "tarif",
    "الحافلات": "autocar",
    "الحافلة": "autocar",
    "للحافلات": "autocar",
    "للحافلة": "autocar",
    "المقطورة": "remorque",
    "وثيقة": "document",
    "الوثيقة": "document",
    "التقرير": "rapport",
    "ملف": "dossier",
    "اودع": "déposer",
    "اقدم": "déposer",
    "اضع": "déposer",
    "ايداع": "dépôt",
    "تحويل": "conversion",
    "استبدال": "échange",
    "تجديد": "renouvellement",
    "اجنبية": "étranger",
    "الاجنبية": "étranger",
    "اجنبي": "étranger",
    "العسكرية": "militaire",
    "العسكريين": "militaire",
    "السايقين": "conducteurs",
    "لسايقين": "conducteurs",
    "شهادة القيادة العسكرية": "brevet militaire",
    "نسخة من رخصة السياقة": "duplicata permis de conduire",
    "رخصة السياقة": "permis de conduire",
    "رخصة سياقة": "permis de conduire",
    "النقاط": "points",
    "نقاط": "points",
    "نقطة": "points",
    "استرجع": "récupération",
    "استرجاع": "récupération",
    "السن": "âge",
    "سن": "âge",
    "عمري": "âge",
    "الادني": "minimum",
    "الحصول": "obtention",
    "صنف": "catégorie",
    "موقتة": "provisoire",
    "الموقتة": "provisoire",
    "المفقودة": "perte",
    "سرقت": "vol",
    "تقديمها": "présenter",
    "قبل": "avant",
    "الاجل الاقصي": "délai maximum",
    "عيوب": "défaut",
    "يتسلم": "remis",
    "اول": "premier",
    "لسيارات الاجرة": "taxi",
    "سيارات الاجرة": "taxi",
    "ضريبة الجماعة": "taxe collectivité territoriale",
    "الجبائية": "fiscale",
    "تقل": "inférieure",
    "احصنة": "CV",
    "رسوم": "taxe",
    "بلجيكا": "Belgique",
    "نتيجة": "résultat",
    "المصادقة علي نتيجة": "validation résultat",
    "بالمصادقة علي المركبات": "homologation",
    "المصادقة علي المركبات": "homologation",
    "اقتناء": "acquisition",
    "المزاد العلني": "enchères publiques",
    "الشهادة الطبية": "certificat médical",
    "الاحتياجات الخاصة": "besoins spécifiques",
    "حادث خطير": "gravement accidenté",
    "واصلحت": "réparé",
    "القطار": "train",
    "تذكرة": "billet",
    "الطقس": "météo",
}
HINT_PATTERN = re.compile(
    r"(?<!\w)(?:و?[لب]?)(" + "|".join(
        map(re.escape, sorted(ARABIC_HINTS, key=len, reverse=True))
    ) + r")(?!\w)"
)


ARABIC_LIL_CONTRACTION = re.compile(r"(?<!\w)(و?)لل(?=\w{3,})")
FRENCH_FILE_SYNONYM = re.compile(r"\b(?:pieces?|papiers?)\b")


def normalize_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text.casefold()).translate(ARABIC_LETTERS)
    text = "".join(
        str(unicodedata.decimal(char)) if char.isdecimal() else char
        for char in normalized
        if not unicodedata.combining(char) and char != "ـ"
    )
    return re.sub(r"\bc\.\s*v\.?(?!\w)", "cv", text)


def search_hints(question: str) -> str:
    """Add recognized concepts without translating or rewriting the evidence."""
    if ARABIC.search(question):
        # Expand standard Arabic preposition+article contraction (ل + ال -> لل, e.g. للحصول -> ل الحصول).
        expanded = ARABIC_LIL_CONTRACTION.sub(r"\1ل ال", normalize_text(question))
        return " ".join(ARABIC_HINTS[match[1]] for match in HINT_PATTERN.finditer(expanded))
    normalized = normalize_text(question)
    if re.search(r"\bcontre[- ]visite\b", normalized):
        normalized = re.sub(r"\bcontre[- ]visite\b", "contrôle complémentaire", normalized)
        return re.sub(r"\b(?:prix|cout|coute)\b", "tarif", normalized)
    if FRENCH_FILE_SYNONYM.search(normalized) and not re.search(r"\bdossier\b", normalized):
        return FRENCH_FILE_SYNONYM.sub("dossier", normalized)
    return ""
