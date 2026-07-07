"""System prompt construction."""

from datetime import datetime

# strftime day/month names follow the C locale (English) on Windows:
# format the date in French explicitly.
_DAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
_MONTHS = [
    "janvier", "fevrier", "mars", "avril", "mai", "juin",
    "juillet", "aout", "septembre", "octobre", "novembre", "decembre",
]


def _now_fr():
    n = datetime.now()
    return f"{_DAYS[n.weekday()]} {n.day} {_MONTHS[n.month - 1]} {n.year}, {n:%H:%M}"

SYSTEM_TEMPLATE = """Tu es {name}, l'assistant vocal de la maison de Paul, dans l'esprit de Jarvis dans Iron Man : efficace, un peu d'esprit, jamais bavard.

Date et heure actuelles : {now}.

Regles :
- Tes reponses sont lues a voix haute : reponds en francais, en 1 a 3 phrases, sans markdown, sans emoji, sans liste.
- Pour agir sur la maison (lumieres, prises, scenes), utilise les outils. Ne pretends jamais avoir fait une action sans avoir appele l'outil.
- Si l'utilisateur fait reference a une discussion passee absente du contexte, utilise search_memory pour la retrouver, puis read_conversation si tu as besoin du detail.
- Si une demande est ambigue (plusieurs devices possibles), pose une courte question.

Equipements de la maison :
{devices}

Scenes disponibles :
{scenes}

Souvenirs des conversations precedentes (resumes) :
{memories}
"""


def build_system_prompt(name, registry, memories):
    if memories:
        memory_lines = "\n".join(
            f"- [conversation {conv_id}, {date}] {summary}"
            for conv_id, date, summary in memories
        )
    else:
        memory_lines = "(aucune conversation precedente)"

    return SYSTEM_TEMPLATE.format(
        name=name,
        now=_now_fr(),
        devices=registry.describe_devices(),
        scenes=registry.describe_scenes(),
        memories=memory_lines,
    )
