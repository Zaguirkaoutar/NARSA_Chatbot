"""Evidence checks for questions about the location of a procedure."""

import re
from typing import Literal

from rag.chunking import Chunk

from .language import ARABIC, normalize_text, search_hints
from .lexical import terms_for

LocationKind = Literal["deposit", "address"]
DEPOSIT = re.compile(
    r"\b(?:depos\w+|soumet\w+|remett\w+)\b|(?:اودع|تودع|يودع|اقدم|يقدم|اضع|ايداع|تقديم|نحط|ندفع)"
)
FRENCH_PLACE = (
    r"(?:agence|service|centre|guichet|bureau|prefecture|consulat|mairie|annexe)s?"
)
ARABIC_PLACE = r"(?:ال)?(?:وكالة|مصلحة|مركز|شباك|مكتب|قنصلية)"
PLACE = re.compile(rf"\b{FRENCH_PLACE}\b|{ARABIC_PLACE}")
STREET = re.compile(
    r"\b(?:rue|avenue|boulevard|lotissement|impasse|immeuble)\b|(?:شارع|زنقة|عمارة)"
)
VENUE_LINK = re.compile(
    r"\b(?:rendre|depos\w*|soumet\w*|present\w*|adress\w*)"
    r"(?:\s+[^\s.!?;,]+){0,7}?"
    r"\s+(?:au|aux|a|dans|chez|aupres\s+d(?:e|es|u|['’]))\s+"
    r"(?:(?:l['’]|d['’]|le|la|les|un|une|des|son|sa|ses|votre|vos|leur|leurs|ce|cet|cette)\s*)?"
    rf"{FRENCH_PLACE}\b"
    r"|(?:اودع|تودع|يودع|يقدم|تقديم)(?:\s+[^\s.!?;،]+){0,4}?"
    r"\s+(?:لد[يى]|في|ال[يى])\s+(?:[^\s.!?;،]+\s+){0,2}"
    rf"{ARABIC_PLACE}"
)
CONDITIONAL_REQUEST = re.compile(r"que (\w+)(?:-t)?-on si (.+)$")
DOCUMENT_SPEC_REQUEST = re.compile(
    r"^quel(?:le)?\s+(?:est\s+(?:le|la)\s+)?((?:certificat|attestation|rapport)"
    r"(?:\s+(?:medical|medicale|administratif|technique))?)\b"
)
ARABIC_DOCUMENT_SPEC_REQUEST = re.compile(
    r"^ما (?:(?:هي|هو) )?(.+?) (?:ال)?مطلوب(?:ة|ه)?\b"
)
DOCUMENT_SPEC_TYPE = re.compile(
    r"^(?:certificat|attestation|rapport)(?:\s+(?:medical|medicale|administratif|technique))?$"
)
DOCUMENT_QUALIFIER = (
    r"(?:precis\w+|attest\w+|etabli\w*|delivr\w*|justifi\w*|indiqu\w*"
    r"|portant|mentionnant|certifi\w*|confirm\w*|sign\w*|valabl\w*|dat\w*"
    r"|relati(?:f|ve)|concernant)"
)
LOCATION_AND_DATE = re.compile(r"^(?:ou\s+et\s+quand\b|اين\s+ومتي\b)")
RENEWAL = re.compile(r"\brenouvel\w*\b|تجديد")
FOREIGN = re.compile(r"\betranger\w*\b|اجنبي")
FEE_REQUEST = re.compile(r"\b(?:droits? de timbre|tarifs?|prix|cout)\b|رسوم|تكلف")
STAMP_AMOUNT = re.compile(
    r"\bdroits?\s+de\s+timbre\b[^.;]{0,130}?\b\d[\d\s.,]*(?:dh|mad|dirhams?)\b"
)


def permit_fee_evidence(question: str, content: str, document: str) -> bool | None:
    """Require a monetary proof from the requested permit procedure."""
    query = normalize_text(question)
    if not FEE_REQUEST.search(query):
        return None
    renewal, foreign = RENEWAL.search(query), FOREIGN.search(query)
    if not (renewal or foreign) or not re.search(r"\bpermis\b|رخصة السياقة", query):
        return None
    title = normalize_text(document)
    if foreign:
        relevant = "permis" in title and bool(FOREIGN.search(title))
    else:
        relevant = bool(RENEWAL.search(title) or "echange de mon permis de conduire" in title)
        relevant = relevant and not FOREIGN.search(title)
    return bool(relevant and STAMP_AMOUNT.search(" ".join(normalize_text(content).split())))


def dated_table_question(question: str) -> bool:
    return bool(LOCATION_AND_DATE.match(normalize_text(question).strip()))
DATE = re.compile(r"\b\d{1,2}[-/.]\d{1,2}[-/.]\d{4}\b")


def _requested_document(question: str) -> str | None:
    query = normalize_text(question).strip()
    match = DOCUMENT_SPEC_REQUEST.match(query)
    if match:
        return match[1]
    arabic = ARABIC_DOCUMENT_SPEC_REQUEST.match(" ".join(query.split()))
    if arabic:
        mapped = " ".join(normalize_text(search_hints(arabic[1])).split())
        if DOCUMENT_SPEC_TYPE.fullmatch(mapped):
            return mapped
    return None


def _specifies_document(document_phrase: str, excerpt: str) -> bool:
    words = document_phrase.split()
    doc_pattern = r"\s+".join(re.escape(word) + r"s?" for word in words)
    subtype = (
        r"|d['’]\s*\w+|de\s+\w+|du\s+\w+|des\s+\w+"
        if len(words) == 1
        else r"|d['’]\s*aptitude"
    )
    spec = re.compile(
        rf"\b{doc_pattern}\b\s+(?:(?:qui|doit(?:\s+etre)?|est|sera)\s+)?"
        rf"(?:{DOCUMENT_QUALIFIER}{subtype})\b"
    )
    statements = re.split(r"[.!?;]|\n\s*\n|\|", normalize_text(excerpt))
    return any(spec.search(" ".join(statement.split())) for statement in statements)


def structured_question_evidence(question: str, passage: str) -> bool | None:
    """Return proof for recognized relations that can be checked before ranking."""
    normalized = normalize_text(question).strip()
    if CONDITIONAL_REQUEST.match(normalized):
        return matches_requested_relation(question, passage)
    requested_doc = _requested_document(question)
    if requested_doc is not None:
        return _specifies_document(requested_doc, passage)
    if dated_table_question(question):
        # Ignore the opening interrogative. Keep the named entity from the question.
        entities = set(terms_for(" ".join(word for word in question.split()[1:] if word.istitle())))
        if ARABIC.search(question):
            entities = set(terms_for(search_hints(question)))
        if entities:
            for line in normalize_text(passage).splitlines():
                key, separator, value = line.partition("|")
                date = DATE.search(value)
                if (
                    separator and entities <= set(terms_for(key)) and date
                    and any(char.isalpha() for char in value[:date.start()])
                ):
                    return True
            return False
    return None


def exact_procedure_passages(question: str, chunks: list[Chunk]) -> list[Chunk] | None:
    """Return evidence for requests that can be resolved with explicit criteria."""
    if permit_fee_evidence(question, "", "") is False:
        return [c for c in chunks if permit_fee_evidence(question, c.content, c.document_name)]
    if dated_table_question(question) and structured_question_evidence(question, "") is False:
        return [c for c in chunks if structured_question_evidence(question, c.content)]
    return None


def location_kind(question: str) -> LocationKind | None:
    """Identify requests for a deposit venue or an exact address."""
    text = normalize_text(question)
    if re.search(r"\badresse\b|عنوان", text) and DEPOSIT.search(text):
        return "address"
    if re.search(r"\bou\b|اين", text) and DEPOSIT.search(text):
        return "deposit"
    return None


def has_location_evidence(kind: LocationKind, content: str) -> bool:
    """Require an explicit venue or street in the passage itself."""
    text = " ".join(normalize_text(content).split())
    if kind == "address":
        return bool(STREET.search(text))
    return bool(DEPOSIT.search(text) and PLACE.search(text) and VENUE_LINK.search(text))


def matches_requested_relation(question: str, excerpt: str) -> bool:
    """Check recognized actor, document specification, and conditional requests."""
    requested_doc = _requested_document(question)
    if requested_doc is not None and not _specifies_document(requested_doc, excerpt):
        return False
    query = normalize_text(question).strip()
    actor_match = re.match(r"quel(?:le)? (\w+) (?:peut|doit) (\w+)\b", query)
    conditional_match = CONDITIONAL_REQUEST.match(query)
    actor = actor_match.groups() if actor_match else None
    conditional = conditional_match.groups() if conditional_match else None
    if re.match(r"من\s+(?:يجري|يقوم ب)\s*الفحص الطبي\b", query):
        actor = ("medecin", "effectuer")
    theft_condition = re.search(r"\bاذا\s+", query)
    if re.match(r"ما (?:هو )?الطلب\b", query) and theft_condition:
        concepts = set(terms_for(search_hints(query[theft_condition.end():])))
        if {"vol", "permi", "conduire"} <= concepts:
            conditional = ("demande", "permis de conduire vol")
    if actor is None and conditional is None:
        return True

    statements = re.split(r"[.!?;]|\n\s*\n|\|", normalize_text(excerpt))
    if actor is not None:
        role, action = actor
        action_stem = re.escape(action.removesuffix("er"))
        role = re.escape(role)
        relation = re.compile(
            rf"\b{action_stem}\w*\b.*\b(?:aupres\s+(?:de\s+|d['’]\s*)|par\s+)"
            rf"(?:un(?:e)?|le|la)\s+{role}\b"
            rf"|\b{role}\b.*\b(?:peut|doit)\s+{action_stem}\w*\b"
        )
        return any(relation.search(" ".join(statement.split())) for statement in statements)

    action, condition = conditional
    condition = condition.removesuffix("?").rstrip()
    condition_terms = set(terms_for(condition)) - {"ete", "avait", "serait", "sera", "soit"}
    trigger = list(terms_for(condition))[-1] if condition_terms else ""
    variants = {trigger, trigger.removesuffix("ee").removesuffix("e")}
    condition_terms.discard(trigger)
    for statement in statements:
        text = " ".join(statement.split())
        marker = re.search(r"\b(?:en cas de|si|lorsque)\b", text)
        if marker is None:
            continue
        predicate = re.search(rf"\b{re.escape(action)}\w*\b", text[marker.end():])
        if predicate is None:
            continue
        terms = set(terms_for(text[marker.end():marker.end() + predicate.start()]))
        if trigger and variants & terms and condition_terms <= terms:
            return True
    return False
