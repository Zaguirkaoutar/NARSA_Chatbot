"""General multilingual query understanding for French, Arabic, and Moroccan Darija."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from .language import ARABIC, normalize_text, search_hints
from .lexical import STOP_WORDS, terms_for

QueryLanguage = Literal["fr", "ar", "darija_ar", "darija_lat"]

# General French stop words and conversational fillers (not domain-specific).
EXTRA_FRENCH_FILLERS = frozenset({
    "est", "sont", "etre", "ete", "avoir", "ai", "as", "faut", "peut", "peuvent", "peux",
    "dois", "doit", "doivent", "veut", "veux", "voudrais", "souhaite", "besoin",
    "faire", "fait", "passer", "passe", "quoi", "quand", "pourquoi", "combien",
    "comment", "quel", "quelle", "quels", "quelles", "ou", "si", "alors", "donc",
    "mais", "tres", "plus", "moins", "tout", "tous", "toute", "toutes", "autre",
    "autres", "cas", "apres", "avant", "lors", "pendant", "pour", "dans", "avec",
    "sans", "entre", "contre", "chez", "vers", "aupres", "niveau", "trouver",
    "savoir", "connaitre", "donne", "donner", "dire", "expliquer", "possible",
    "moi", "mon", "ma", "mes", "son", "sa", "ses", "leur", "leurs", "votre",
    "vos", "notre", "nos", "cet", "cette", "ces", "celui", "celle", "ceux",
    "celles", "meme", "encore", "deja", "toujours", "ici", "la", "y", "en",
    "ne", "pas", "personne", "personnes",
})

# General Moroccan Darija markers (Arabic script).
DARIJA_AR_MARKERS = re.compile(
    r"(?<!\w)(?:شحال|فين|كيفاش|شنو|اشنو|شكون|علاش|وقتاش|بغيت|خاصني|ديال|باش|"
    r"كاين|كاينة|كاينين|ندير|نخلص|نجدد|نبدل|نحط|نرجع|بيرمي|البيرمي|لافيزيت|"
    r"توموبيل|الطوموبيل|دوسي|الدوسي|ليا|لي|ف|واش)(?!\w)"
)

# General Moroccan Darija markers (Latin / Arabizi script).
DARIJA_LAT_MARKERS = re.compile(
    r"\b(?:chhal|ch7al|kifach|kifash|chno|achno|shno|chkon|chkoun|3lach|"
    r"wa9tach|wqtach|bghit|brit|khassni|khasni|dial|dyal|bach|bash|kayn|kayna|"
    r"kaynin|ndir|nkhlss|nkhalles|njdded|njedded|nbddel|nbeddel|n7et|n7ot|nhot|"
    r"nrj3|nrje3|lpermi|permi|tsrq|tserq|tsr9|da3|dossie|noqat|no9at|lfahss|"
    r"fahss|tibi|chifor|chifour|tomobil|tonobil|wraq|lwraq|ktar|3ndo|3ndou|3am|"
    r"liya|wach|wash|ila|flous|flouss|taman|taman|kar|lkar|nssayb|nsayb)\b"
)
DARIJA_LAT_FIN_MARKER = re.compile(r"^fin\b")
FRENCH_FIN_CONTEXT = re.compile(
    r"\b(?:a\s+la|la|le|de|du|des|avant|apres)\s+fin\b|\bfin\s+(?:de|du|des)\b"
)

# General Darija (Arabic script) -> canonical French/MSA administrative & everyday equivalents.
DARIJA_AR_LEXICON: dict[str, str] = {
    "شحال خاصني نخلص": "combien tarif payer droits de timbre",
    "شحال تمن": "combien tarif prix",
    "شحال ثمن": "combien tarif prix",
    "شحال من نقطة": "combien points",
    "شحال من عام": "combien ans âge",
    "شنو ندير": "que faire démarche",
    "اشنو ندير": "que faire démarche",
    "شحال": "combien",
    "فين": "où",
    "كيفاش": "comment",
    "شنو": "que",
    "اشنو": "que",
    "شكون": "qui",
    "علاش": "pourquoi",
    "وقتاش": "quand",
    "واش": "est-ce que",
    "نخلص": "tarif droits de timbre payer",
    "تمن": "tarif prix",
    "ثمن": "tarif prix",
    "الفلوس": "tarif prix",
    "فلوس": "tarif prix",
    "نحط": "déposer",
    "ندفع": "déposer",
    "الدوسي": "dossier",
    "دوسي": "dossier",
    "الوريقات": "dossier documents",
    "لوراق": "dossier documents",
    "وراق": "dossier documents",
    "الوراق": "dossier documents",
    "البيرمي": "permis de conduire",
    "بيرمي": "permis de conduire",
    "نجدد": "renouveler renouvellement",
    "تجدد": "renouveler renouvellement",
    "نبدل": "échanger renouveler",
    "تبدل": "échanger renouveler",
    "ضاع": "perte duplicata",
    "مضيع": "perte duplicata",
    "تسرق": "vol duplicata",
    "مسروق": "vol duplicata",
    "مشرق": "vol duplicata",
    "نرجع": "récupérer récupération",
    "نسترجع": "récupérer récupération",
    "النقاط": "points",
    "نقاط": "points",
    "نقطة": "points",
    "لافيزيت": "contrôle technique",
    "الفيزيت": "contrôle technique",
    "الفحص التقني": "contrôle technique",
    "الفحص الطبي": "visite médicale",
    "الطبيب": "médecin agréé",
    "طبيب": "médecin agréé",
    "الطوموبيل": "véhicule",
    "توموبيل": "véhicule",
    "السيارة": "véhicule",
    "الكار": "autocar",
    "كار": "autocar",
    "الحافلة": "autocar",
    "الطاكسي": "taxi",
    "طاكسي": "taxi",
    "المقطورة": "remorque",
    "الورقة الرمادية": "carte grise",
    "كارط غريز": "carte grise",
    "كارت كريز": "carte grise",
    "المخالفة": "infraction",
    "مخالفة": "infraction",
    "الغرامة": "amende",
    "عمري": "âge ans",
    "العمر": "âge ans",
    "ندوز": "obtention examen",
    "يدوز": "obtention examen",
    "العسكري": "militaire",
    "اجنبي": "étranger",
    "برا": "étranger",
    "الخارج": "étranger",
    "ديال": "",
    "باش": "",
    "خاصني": "",
    "بغيت": "",
    "كاين": "",
    "كاينة": "",
    "كاينين": "",
    "ليا": "",
    "لي": "",
    "ف": "",
}
DARIJA_AR_PATTERN = re.compile(
    r"(?<!\w)(" + "|".join(map(re.escape, sorted(DARIJA_AR_LEXICON, key=len, reverse=True))) + r")(?!\w)"
)

# General Darija (Latin / Arabizi script) -> canonical French equivalents.
DARIJA_LAT_LEXICON: dict[str, str] = {
    "chhal": "combien",
    "ch7al": "combien",
    "fin": "où",
    "kifach": "comment",
    "kifash": "comment",
    "chno": "que",
    "achno": "que",
    "shno": "que",
    "chkon": "qui",
    "chkoun": "qui",
    "3lach": "pourquoi",
    "wa9tach": "quand",
    "wqtach": "quand",
    "wach": "est-ce que",
    "wash": "est-ce que",
    "ila": "si",
    "nkhlss": "tarif payer droits de timbre",
    "nkhalles": "tarif payer droits de timbre",
    "khalass": "tarif paiement",
    "taman": "tarif prix",
    "flous": "tarif prix",
    "flouss": "tarif prix",
    "n7et": "déposer",
    "n7ot": "déposer",
    "nhot": "déposer",
    "ndfa3": "déposer",
    "ndir": "faire démarche",
    "dossie": "dossier",
    "dossi": "dossier",
    "wraq": "dossier documents",
    "lwraq": "dossier documents",
    "permi": "permis de conduire",
    "lpermi": "permis de conduire",
    "lbirmi": "permis de conduire",
    "birmi": "permis de conduire",
    "njdded": "renouveler renouvellement",
    "njedded": "renouveler renouvellement",
    "tajdid": "renouvellement",
    "nbddel": "échanger renouveler",
    "nbeddel": "échanger renouveler",
    "da3": "perte duplicata",
    "daa": "perte duplicata",
    "tsrq": "vol duplicata",
    "tserq": "vol duplicata",
    "tsr9": "vol duplicata",
    "msroq": "vol duplicata",
    "nrj3": "récupérer récupération",
    "nrje3": "récupérer récupération",
    "nstarej3": "récupérer récupération",
    "nstarj3": "récupérer récupération",
    "noqat": "points",
    "no9at": "points",
    "nouqat": "points",
    "noqta": "points",
    "lfahss": "visite contrôle",
    "fahss": "visite contrôle",
    "tibi": "médicale médecin agréé",
    "ttibi": "médicale médecin agréé",
    "tbib": "médecin agréé",
    "ltbib": "médecin agréé",
    "visite": "contrôle technique visite",
    "lavisite": "contrôle technique",
    "chifor": "conducteur",
    "chifour": "conducteur",
    "sayeq": "conducteur",
    "tomobil": "véhicule",
    "tonobil": "véhicule",
    "kar": "autocar",
    "lkar": "autocar",
    "taxi": "taxi",
    "ktar": "plus",
    "kter": "plus",
    "qel": "moins",
    "9el": "moins",
    "3am": "ans",
    "3amin": "deux ans",
    "3ndo": "âgé",
    "3ndou": "âgé",
    "3ndi": "âge",
    "3andi": "âge",
    "ndouz": "obtention examen",
    "ndwz": "obtention examen",
    "sinn": "âge",
    "l3omr": "âge",
    "kaydir": "effectuer",
    "kydir": "effectuer",
    "n3ref": "savoir",
    "3askari": "militaire",
    "3skari": "militaire",
    "ajnabi": "étranger",
    "bra": "étranger",
    "lkharij": "étranger",
    "carte": "carte",
    "grise": "grise",
    "cartegrise": "carte grise",
    "dial": "",
    "dyal": "",
    "bach": "",
    "bash": "",
    "khassni": "",
    "khasni": "",
    "bghit": "",
    "brit": "",
    "kayn": "",
    "kayna": "",
    "kaynin": "",
    "liya": "",
    "lia": "",
    "mn": "",
    "men": "",
    "f": "",
    "fi": "",
    "l": "",
    "w": "",
}

# Light French morphological suffix rules (ordered longest first).
FRENCH_SUFFIXES = (
    "issements", "issement", "isations", "isation", "ements", "ement",
    "ations", "ation", "itions", "ition", "ables", "able", "ibles", "ible",
    "iques", "ique", "aires", "aire", "eurs", "euse", "euses", "eur",
    "ants", "ante", "antes", "ant", "ents", "ente", "entes",
    "ees", "ee", "er", "ir", "ez", "ons", "ent", "es", "e", "s", "x",
)

# High-level cross-lingual intent cues (domain-agnostic linguistic categories).
MONETARY_CUE = re.compile(
    r"\b(?:prix|tarif\w*|cout\w*|payer|paiement|frais|montant|droits?\s+de\s+timbre|"
    r"taxe\w*|dh|mad|dirham\w*|taman|flous\w*|nkhlss|nkhalles)\b|"
    r"(?:ثمن|تمن|تكلف|اسعار|سعر|تعريفة|رسوم|ضريبة|مبلغ|نخلص|فلوس)"
)
DOCUMENT_CUE = re.compile(
    r"\b(?:pieces?\s+(?:a\s+fournir|justificatives?|requises?|necessaires?|demandees?)|"
    r"quelles?\s+(?:sont\s+les\s+)?(?:pieces?|papiers?|justificatifs?)|"
    r"quels?\s+(?:sont\s+les\s+)?(?:documents?\s+(?:(?:a\s+)?fournir|requis|necessaires?|demandes?|exiges?)|"
    r"papiers?|justificatifs?)|"
    r"(?:composition|contenu|constitu\w*)\s+du\s+dossier|"
    r"documents?\s+(?:(?:a\s+)?fournir|requis|necessaires?|demandes?|exiges?))\b|"
    r"(?:الوثايق|الوثائق|المستندات|الاوراق).*(?:المطلوب|اللازم)|"
    r"(?:شنو|اشنو).*(?:لوراق|الوراق|وراق|الوريقات|الدوسي)|"
    r"\b(?:chno|achno|shno)\b.*\b(?:wraq|lwraq|dossi\w*)\b"
)
STANDALONE_NUMBER = re.compile(r"(?<![a-zA-Z0-9])\d+(?![a-zA-Z0-9])")


def stem_french(term: str) -> str:
    """Apply light, deterministic French morphological stemming."""
    term = normalize_text(term).strip()
    if not term or term.isdecimal() or ARABIC.search(term) or len(term) <= 3:
        return term
    if term.endswith("aux") and len(term) > 4:
        return term[:-3] + "al"
    if term == "permis" or term == "permi":
        return "permis"
    if term.startswith("paiem") or term in {"payer", "paye", "payee", "payes", "payees"}:
        return "paiement"
    if term in {"vole", "volee", "voles", "volees", "voler", "vol"}:
        return "vol"
    if term in {"perdu", "perdue", "perdus", "perdues", "perdre", "perte", "pertes"}:
        return "pert"
    for suffix in FRENCH_SUFFIXES:
        if term.endswith(suffix) and len(term) - len(suffix) >= 4:
            stem = term[: -len(suffix)]
            if len(stem) >= 4 and stem[-1] == stem[-2] and stem[-1] in "lnrt":
                return stem[:-1]
            return stem
    return term


def stemmed_terms(text: str) -> list[str]:
    """Tokenize and lightly stem text for cross-inflection lexical matching."""
    return [stem_french(term) for term in terms_for(text)]


def content_stems(text: str) -> frozenset[str]:
    """Return meaningful stemmed content concepts, excluding common fillers."""
    return frozenset(
        stem_french(term)
        for term in terms_for(text)
        if term not in EXTRA_FRENCH_FILLERS and term not in STOP_WORDS and len(term) > 1
    )


def detect_query_language(question: str) -> QueryLanguage:
    """Detect French, Modern Standard Arabic, or Moroccan Darija (Arabic or Latin)."""
    normalized = normalize_text(question)
    if ARABIC.search(question):
        if DARIJA_AR_MARKERS.search(normalized):
            return "darija_ar"
        return "ar"
    if DARIJA_LAT_MARKERS.search(normalized) or (
        DARIJA_LAT_FIN_MARKER.search(normalized)
        and not FRENCH_FIN_CONTEXT.search(normalized)
    ):
        return "darija_lat"
    return "fr"


def _normalize_darija_ar(text: str) -> str:
    normalized = normalize_text(text)
    replaced = DARIJA_AR_PATTERN.sub(lambda match: f" {DARIJA_AR_LEXICON[match[1]]} ", normalized)
    msa_hints = search_hints(replaced)
    # Preserve interrogatives ("ou", "quand", "comment", "combien", "qui") alongside
    # translated French tokens, digits, and untranslated Arabic content words.
    raw_tokens = re.findall(r"[^\W_]+", normalize_text(f"{replaced} {msa_hints}"), re.UNICODE)
    interrogatives = {"ou", "quand", "comment", "combien", "qui", "que", "pourquoi"}
    tokens = [
        tok for tok in raw_tokens
        if tok in interrogatives or tok not in STOP_WORDS
    ]
    return " ".join(dict.fromkeys(tokens))


def _normalize_darija_lat(text: str) -> str:
    normalized = normalize_text(text)
    tokens = re.findall(r"[a-z0-9]+", normalized)
    mapped: list[str] = []
    for token in tokens:
        if token in DARIJA_LAT_LEXICON:
            replacement = DARIJA_LAT_LEXICON[token]
            if replacement:
                mapped.extend(replacement.split())
        elif token.isdecimal():
            mapped.append(token)
        elif token.startswith("l") and len(token) > 3 and token[1:] in DARIJA_LAT_LEXICON:
            replacement = DARIJA_LAT_LEXICON[token[1:]]
            if replacement:
                mapped.extend(replacement.split())
        else:
            mapped.append(token)
    return " ".join(dict.fromkeys(mapped))


@dataclass(frozen=True)
class PreparedQuery:
    """Normalized, multi-lingual representation of a user question for retrieval."""

    original: str
    language: QueryLanguage
    canonical_query: str
    hints: str
    lexical_terms: frozenset[str]
    content_concepts: frozenset[str]
    required_numbers: frozenset[str]
    asks_monetary: bool
    asks_documents: bool
    hint_coverage_ratio: float

    @property
    def is_darija(self) -> bool:
        return self.language in {"darija_ar", "darija_lat"}

    @property
    def is_cross_lingual(self) -> bool:
        return self.language != "fr"


def prepare_query(question: str) -> PreparedQuery:
    """Analyze, normalize, and reformulate a question deterministically (no LLM)."""
    language = detect_query_language(question)
    normalized = normalize_text(question)

    # Extract standalone numbers only (avoid Arabizi consonant digits like 3am or n7et).
    required_numbers = frozenset(STANDALONE_NUMBER.findall(normalized))
    asks_monetary = bool(MONETARY_CUE.search(normalized))
    asks_documents = bool(DOCUMENT_CUE.search(normalized))

    if language == "darija_ar":
        canonical = _normalize_darija_ar(question)
        hints = canonical
        raw_tokens = [t for t in terms_for(question) if not t.isdecimal()]
        hint_tokens = terms_for(hints)
        ratio = min(1.0, len(set(hint_tokens)) / max(1, len(set(raw_tokens))))
        lexical_terms = frozenset(stemmed_terms(canonical))
        concepts = content_stems(canonical)
    elif language == "darija_lat":
        canonical = _normalize_darija_lat(question)
        hints = canonical
        raw_tokens = [t for t in terms_for(question) if not t.isdecimal()]
        hint_tokens = terms_for(hints)
        ratio = min(1.0, len(set(hint_tokens)) / max(1, len(set(raw_tokens))))
        lexical_terms = frozenset(stemmed_terms(canonical))
        concepts = content_stems(canonical)
    elif language == "ar":
        canonical = question
        hints = search_hints(question)
        raw_tokens = [t for t in terms_for(question) if not t.isdecimal()]
        hint_tokens = terms_for(hints)
        ratio = min(1.0, len(set(hint_tokens)) / max(1, len(set(raw_tokens))))
        lexical_terms = frozenset(stemmed_terms(hints))
        concepts = content_stems(hints)
    else:
        canonical = question
        hints = search_hints(question)
        combined = f"{question} {hints}".strip()
        ratio = 1.0
        lexical_terms = frozenset(stemmed_terms(combined))
        concepts = content_stems(combined)

    return PreparedQuery(
        original=question,
        language=language,
        canonical_query=canonical or question,
        hints=hints,
        lexical_terms=lexical_terms,
        content_concepts=concepts,
        required_numbers=required_numbers,
        asks_monetary=asks_monetary,
        asks_documents=asks_documents,
        hint_coverage_ratio=ratio,
    )
