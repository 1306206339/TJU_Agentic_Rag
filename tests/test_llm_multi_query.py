from app.retrieval.llm_multi_query import OpenAIMultiQueryGenerator


def test_parse_queries_from_json_payload():
    generator = OpenAIMultiQueryGenerator()
    parsed = generator._parse_queries('{"queries":["北洋园自习空间位置","北洋园空闲教室地点"]}')
    assert parsed == ["北洋园自习空间位置", "北洋园空闲教室地点"]


def test_parse_queries_from_embedded_json_payload():
    generator = OpenAIMultiQueryGenerator()
    parsed = generator._parse_queries('结果如下：{"queries":["图书馆开放时间","图书馆闭馆时间"]}')
    assert parsed == ["图书馆开放时间", "图书馆闭馆时间"]
