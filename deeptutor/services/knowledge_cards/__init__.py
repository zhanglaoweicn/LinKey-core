"""知识卡运行时服务（2026-12-03 Phase 3）。

- ``store``  ：加载 knowledge/cards 产物（多路径解析 + mtime 缓存）；
- ``match``  ：题目 → 知识点归类（确定性 bigram，零 token）；
- ``digest`` ：讲题系统块用的"口径摘要"（只含定义/步骤/错法，不带例题答案）。

详见仓库根 knowledge/cards/README.md 与 docs/note-2026-12-03-knowledge-cards.md。
"""

from deeptutor.services.knowledge_cards.digest import card_digest
from deeptutor.services.knowledge_cards.match import match_question
from deeptutor.services.knowledge_cards.store import cards_by_id, get_card, list_cards

__all__ = ["card_digest", "match_question", "list_cards", "cards_by_id", "get_card"]
