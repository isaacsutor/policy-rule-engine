from app.domain.schemas.writer import WriterAgentOutput, WriterRequest
from app.domain.writer.base import WriterExecutionContext


class WriterUnavailableError(RuntimeError):
    pass


class DisabledWriterProvider:
    name = "disabled"

    async def generate(
        self,
        request: WriterRequest,
        context: WriterExecutionContext,
    ) -> WriterAgentOutput:
        raise WriterUnavailableError(
            "Writer agents are disabled. Set WRITER_PROVIDER=google_adk and configure Google credentials."
        )
