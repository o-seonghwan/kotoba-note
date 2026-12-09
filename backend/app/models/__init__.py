"""모든 ORM 모델을 등록한다 (Alembic autogenerate 가 metadata 를 읽을 수 있도록)."""
from app.models.collections import (  # noqa: F401
    ScanHistory, Song, SongWord, Source, Wordbook, WordbookWord, WordSource,
)
from app.models.learning import (  # noqa: F401
    AICache, DailyLearning, QuizResult, QuizSession, ReadingPassage, ReviewCard, ReviewLog, Setting,
)
from app.models.words import (  # noqa: F401
    ORIGINS, STATUSES, Tag, Word, WordConjugation, WordExample, WordMeaning, WordReading,
    WordRelation, WordTag,
)
from app.models.users import Invite, User  # noqa: F401
