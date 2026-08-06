from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import SectionType
from app.domain.markdown import SectionTypeMatcher, parse_markdown
from app.domain.schemas.document import DocumentContent


async def parse_document_markdown(
    session: AsyncSession,
    markdown: str,
    *,
    metadata: dict | None = None,
) -> DocumentContent:
    rows = list((await session.scalars(select(SectionType).order_by(SectionType.key))).all())
    matchers = [
        SectionTypeMatcher(
            key=row.key,
            display_name=row.display_name,
            aliases=tuple(row.heading_aliases_json or []),
        )
        for row in rows
    ]
    return parse_markdown(markdown, matchers, metadata=metadata)
