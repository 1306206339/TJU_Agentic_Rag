from scripts.tjubot_wiki_common import split_section_aware_chunks


def test_split_section_aware_chunks_keeps_heading_metadata():
    text = """1. 概述
北洋园校区提供若干服务。
2. 办理流程
2.1. 入口
进入融合门户。
2.2. 步骤
按提示提交申请。"""

    chunks = split_section_aware_chunks(text, max_chars=80, overlap_chars=10)

    assert chunks
    assert "概述" in chunks[0].section_title
    assert any("入口" in chunk.section_title for chunk in chunks)
    assert any("步骤" in chunk.section_title for chunk in chunks)
    assert any(chunk.section_level == 2 for chunk in chunks)
