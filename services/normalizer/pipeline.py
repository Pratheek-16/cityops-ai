"""End-to-end complaint normalizer pipeline."""

from services.common.schemas import ComplaintCreate, ComplaintNormalized
from services.normalizer.geocoder import WardGeocoder
from services.normalizer.language import detect_language
from services.normalizer.pii import mask_pii
from services.normalizer.translator import Translator


class NormalizerPipeline:
    """Runs PII masking -> language detection -> translation -> ward geocoding."""

    def __init__(
        self,
        translator: Translator | None = None,
        geocoder: WardGeocoder | None = None,
    ) -> None:
        self.translator = translator or Translator()
        self.geocoder = geocoder or WardGeocoder()

    def normalize(self, complaint: ComplaintCreate) -> ComplaintNormalized:
        """Normalize a raw complaint into ComplaintNormalized."""
        masked = mask_pii(complaint.text)
        lang = detect_language(masked, hint=complaint.language_hint)
        translation, is_machine = self.translator.translate(masked, lang)
        ward_id, ward_name = self.geocoder.lookup(
            complaint.latitude, complaint.longitude
        )
        return ComplaintNormalized(
            external_id=complaint.external_id,
            ingestion_id=complaint.ingestion_id,
            source=complaint.source,
            original_text=complaint.text,
            masked_text=masked,
            detected_language=lang,
            english_translation=translation,
            translation_is_machine=is_machine,
            latitude=complaint.latitude,
            longitude=complaint.longitude,
            ward_id=ward_id,
            ward_name=ward_name,
            is_synthetic=complaint.is_synthetic,
            reported_at=complaint.reported_at,
        )
