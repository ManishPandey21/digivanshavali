"""The common suggestion lists, view only (ADR-0057 §2, ADR-0028 increment 2).

Only the two global tables are read. What a family added for itself, or offered to the common lists,
is family data: it is not counted or mentioned here.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFound
from app.models import Vocabulary, VocabularyTerm
from app.models.enums import VocabularyTermStatus
from app.modules.sysadmin.schemas import ListDetailOut, ListOut, ListsOut, ListTermOut

Counts = dict[VocabularyTermStatus, int]


def _out(v: Vocabulary, counts: Counts) -> ListOut:
    return ListOut(
        key=v.key,
        description=v.description,
        version=v.version,
        source=v.source,
        licence=v.licence,
        allows_custom=v.allows_custom,
        reviewed=counts.get(VocabularyTermStatus.REVIEWED, 0),
        draft=counts.get(VocabularyTermStatus.DRAFT, 0),
        retired=counts.get(VocabularyTermStatus.RETIRED, 0),
        updated_at=v.updated_at,
    )


def all_lists(db: Session) -> ListsOut:
    counts: dict[str, Counts] = {}
    for key, status, n in db.execute(
        select(VocabularyTerm.vocabulary_key, VocabularyTerm.status, func.count()).group_by(
            VocabularyTerm.vocabulary_key, VocabularyTerm.status
        )
    ):
        counts.setdefault(key, {})[status] = n
    return ListsOut(
        suggestions_on=get_settings().masterdata_enabled,
        items=[
            _out(v, counts.get(v.key, {})) for v in db.scalars(select(Vocabulary).order_by(Vocabulary.key))
        ],
    )


def one_list(db: Session, key: str) -> ListDetailOut:
    """A list and all its terms: a few hundred at most, kept in the repository's packs."""
    v = db.get(Vocabulary, key)
    if v is None:
        raise NotFound("Not found")
    terms = db.scalars(
        select(VocabularyTerm)
        .where(VocabularyTerm.vocabulary_key == key)
        .order_by(VocabularyTerm.sort_order, VocabularyTerm.code)
    ).all()
    counts: Counts = {}
    for t in terms:
        counts[t.status] = counts.get(t.status, 0) + 1
    return ListDetailOut(
        **_out(v, counts).model_dump(),
        suggestions_on=get_settings().masterdata_enabled,
        terms=[
            ListTermOut(
                code=t.code,
                labels=t.labels,
                aliases=t.aliases,
                parent=t.parent_code,
                source_url=t.source_url,
                status=t.status.value,
            )
            for t in terms
        ],
    )
