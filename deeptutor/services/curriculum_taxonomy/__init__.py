"""课程知识图谱参考服务（cn-math-taxonomy 数学/物理摘要）。

与 ``knowledge_cards`` 分层：
- ``storage``：读取打包后的 ``knowledge/taxonomy/topics.json``（多路径 + mtime 缓存）；
- ``match``  ：题干 → 知识点（确定性 bigram，零 token）；
- ``context``：生成链路的范围/检查点/先修补充块（绝不包含题库答案）。

定位：仅在未命中内置知识卡或内置先修图缺边时作补充参考，不覆盖
知识卡口径，也不改写 ``knowledge/kgraph`` 的建图数据。
"""

from deeptutor.services.curriculum_taxonomy.context import (
    taxonomy_block,
    taxonomy_prerequisite_for_card,
)
from deeptutor.services.curriculum_taxonomy.match import match_topic
from deeptutor.services.curriculum_taxonomy.store import (
    followups_for,
    get_topic,
    list_topics,
    taxonomy_root,
)

__all__ = [
    "taxonomy_block",
    "taxonomy_prerequisite_for_card",
    "match_topic",
    "list_topics",
    "get_topic",
    "followups_for",
    "taxonomy_root",
]
