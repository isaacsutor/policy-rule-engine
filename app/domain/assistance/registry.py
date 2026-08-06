from app.core.config import Settings
from app.domain.assistance.base import AssistanceProvider
from app.domain.assistance.disabled import DisabledAssistanceProvider


def build_assistance_provider(settings: Settings) -> AssistanceProvider:
    if settings.assistance_provider == "google_adk":
        from app.integrations.google_adk.assistance_provider import GoogleAdkAssistanceProvider

        return GoogleAdkAssistanceProvider(settings)
    return DisabledAssistanceProvider()
