"""Backfill full English translations on existing tickets and incidents."""

from services.common.database import session_scope
from services.common.models import Incident, Ticket
from services.common.schemas import LanguageCode
from services.normalizer.translator import Translator


def main() -> None:
    tr = Translator()
    updated_tickets = 0
    updated_incidents = 0
    with session_scope() as session:
        tickets = session.query(Ticket).all()
        by_incident: dict[str, Ticket] = {}
        for t in tickets:
            if t.incident_id and t.incident_id not in by_incident:
                by_incident[t.incident_id] = t
            if t.detected_language != "en":
                lang = (
                    LanguageCode(t.detected_language)
                    if t.detected_language in ("en", "te", "hi", "mixed")
                    else LanguageCode.UNKNOWN
                )
                new_en, _ = tr.translate(t.original_text, lang)
                if new_en != t.english_translation:
                    t.english_translation = new_en
                    updated_tickets += 1

        for inc in session.query(Incident).all():
            rep = by_incident.get(inc.incident_id)
            if rep and rep.english_translation and inc.title != rep.english_translation[:180]:
                inc.title = rep.english_translation[:180]
                updated_incidents += 1

    print(f"Backfilled tickets={updated_tickets}, incidents={updated_incidents}")


if __name__ == "__main__":
    main()
