"""Every scope section ID and in-protocol item must come from the protocols.
Needs the index: run `python -m ai.build_index` first."""

import json
import re

from ai import scope
from config import INDEX

SECTIONS = {s["id"]: s for s in json.loads((INDEX / "sections.json").read_text(encoding="utf-8"))}
CORPUS = " ".join(re.sub(r"[\s*_`]+", " ", s["title"] + " " + s["text"]).lower() for s in SECTIONS.values())


def test_scp_ids_are_real_leaf_sections():
    for topic, leaf in scope.SCP_IDS.items():
        assert leaf in SECTIONS, f"SCP_IDS[{topic}] = {leaf} is not a real leaf section"


def test_in_protocol_items_appear_in_the_protocols():
    for item in scope.IN_PROTOCOL_ITEMS:
        assert re.search(rf"(?<!\w){re.escape(item)}(?!\w)", CORPUS), f"'{item}' does not appear in any protocol"


def test_every_topic_has_an_scp_id():
    for topic in scope.OOS_TOPICS:
        assert topic in scope.SCP_IDS, f"OOS_TOPICS has '{topic}' but SCP_IDS does not"
