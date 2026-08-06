from app.core.config import Settings
from app.domain.writer.base import WriterProvider
from app.domain.writer.disabled import DisabledWriterProvider


def build_writer_provider(settings: Settings) -> WriterProvider:
    if settings.writer_provider == "google_adk":
        from app.integrations.google_adk.writer_provider import GoogleAdkWriterProvider

        return GoogleAdkWriterProvider(settings)
    return DisabledWriterProvider()
