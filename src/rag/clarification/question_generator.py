"""Render a stable, bilingual menu without generating documentary claims."""

from .ambiguity_detector import Ambiguity


def clarification_prompt(ambiguity: Ambiguity, *, retry: bool = False) -> str:
    if ambiguity.language == "ar":
        heading = "لم يتضح الاختيار. اختر رقمًا من القائمة." if retry else "ما الإجراء الذي تريد القيام به؟"
    else:
        heading = ("Je n’ai pas compris le choix. Indiquez un numéro de la liste."
                   if retry else "Quelle démarche souhaitez-vous effectuer ?")
    options = [f"{index}. {option.label(ambiguity.language)}"
               for index, option in enumerate(ambiguity.options, 1)]
    return "\n".join([heading, *options])
