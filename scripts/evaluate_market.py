"""Run synthetic shelf probes against a local market page. Never reads account data."""

import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

import httpx
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import get_settings

# Each query has exactly one expected passage. All values are fictional.
CASES = [
    ("星桥读书会暗号是银杏", "星桥读书会暗号", "银杏"),
    ("北岸活动室编号为B321", "北岸活动室编号", "B321"),
    ("课程答疑安排在周四", "课程答疑时间", "周四"),
    ("遗失物品请去青楼台登记", "东西丢了", "青楼台"),
    ("借阅上限是七册", "借书", "七册"),
    ("开放时间为九点", "开馆", "九点"),
    ("网络故障请拨打7123", "断网", "7123"),
    ("DNS实验使用紫竹服务器", "域名解析", "紫竹"),
    ("食堂代金券是三元", "饭堂", "三元"),
    ("绘画组集合地点为东塔", "画画在哪集合", "东塔"),
    ("机器人协会会长是林澄", "机器人协会会长", "林澄"),
    ("跑步社团每次训练五公里", "跑步社团训练距离", "五公里"),
]

PROBE = """async cases=>{
 state={me:{id:'synthetic'}};
 const pack={id:'fixture',version:1,title:'模拟材料',facts:cases.map(([text])=>({text,topic:''}))};
 const packs=[pack], rows=[];
 const worker=new Worker(base+'/semantic/worker.js',{type:'module'});
 for(const [index,[_,q]] of cases.entries()){
   const start=performance.now();
   const basic=rank(packs,q,[]), t1=performance.now();
   const agent=basic.length?basic:rank(packs,expandTerms(q),[]),t2=performance.now();
   const scores=await new Promise((resolve,reject)=>{
     worker.onerror=e=>reject(Error(e.message));
     worker.onmessage=({data})=>{
       if(data.error)reject(Error(data.error));
       if(data.cache)Object.assign(pack,data.cache);
       if(data.scores)resolve(data.scores);
     };
     worker.postMessage({packs,query:q});
   });
   const vector=scores.slice().sort((a,b)=>b.score-a.score);
   const hybrid=rank(packs,q,scores);
   const t3=performance.now();
   rows.push({keyword:basic[0]?.index??-1,agent:agent[0]?.index??-1,
     vector:vector[0].index,hybrid:hybrid[0]?.index??-1,
     keyword_ms:t1-start,agent_ms:t2-start,embedding_and_rank_ms:t3-t2});
 }
 worker.terminate();return rows;
}"""


def compare_model(rows):
    settings = get_settings()
    if not settings.openai_api_key:
        return {"status": "missing_key"}
    results = {}
    with httpx.Client(timeout=60) as client:
        for strategy in ("direct", "keyword", "agent"):
            prompts = []
            for i, (_, q, _) in enumerate(CASES):
                ref = rows[i].get(strategy, -1)
                prompts.append(
                    {"id": i, "question": q, "passage": CASES[ref][0] if ref >= 0 else ""}
                )
            start = perf_counter()
            try:
                response = client.post(
                    settings.openai_base_url.rstrip("/") + "/chat/completions",
                    headers={"Authorization": "Bearer " + settings.openai_api_key},
                    json={
                        "model": settings.openai_model,
                        "messages": [
                            {
                                "role": "system",
                                "content": "每题独立，只答最短答案，优先使用该题资料。未知写空字符串。严格输出 JSON 对象，键为题号字符串，值为答案字符串。",
                            },
                            {"role": "user", "content": json.dumps(prompts, ensure_ascii=False)},
                        ],
                    },
                )
                response.raise_for_status()
                answers = json.loads(
                    response.json()["choices"][0]["message"]["content"]
                    .strip()
                    .removeprefix("```json")
                    .removesuffix("```")
                )
                values = [answers[str(i)].strip() for i in range(len(CASES))]
            except (
                httpx.HTTPError,
                ValueError,
                KeyError,
                IndexError,
                TypeError,
                AttributeError,
            ) as exc:
                return {
                    "status": type(exc).__name__,
                    "code": getattr(getattr(exc, "response", None), "status_code", None),
                    "partial": results,
                }
            results[strategy] = {
                "correct": sum(
                    gold in answer for answer, (_, _, gold) in zip(values, CASES, strict=True)
                ),
                "wrong_nonempty": sum(
                    bool(answer) and gold not in answer
                    for answer, (_, _, gold) in zip(values, CASES, strict=True)
                ),
                "batch_ms": round(1000 * (perf_counter() - start)),
            }
    return {"status": "ok", "model": settings.openai_model, "scores": results}


def local_comparison(path, rows):
    """Run each question independently, with identical decoding in all arms."""
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch.set_num_threads(4)
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, padding_side="left")
    model = AutoModelForCausalLM.from_pretrained(
        path, local_files_only=True, dtype=torch.float32
    ).eval()
    results = {}
    for strategy in ("direct", "keyword", "agent"):
        texts = []
        for i, (_, q, _) in enumerate(CASES):
            ref = rows[i].get(strategy, -1)
            passage = CASES[ref][0] if ref >= 0 else ""
            texts.append(
                tokenizer.apply_chat_template(
                    [
                        {
                            "role": "system",
                            "content": "只回答问题所需的关键词。优先使用给定资料。无法确定就回答未知。",
                        },
                        {"role": "user", "content": f"资料：{passage}\n问题：{q}？"},
                    ],
                    tokenize=False,
                    add_generation_prompt=True,
                )
            )
        batch = tokenizer(texts, padding=True, return_tensors="pt")
        start = perf_counter()
        with torch.inference_mode():
            output = model.generate(**batch, max_new_tokens=20, do_sample=False)
        elapsed = perf_counter() - start
        answers = [
            a.strip()
            for a in tokenizer.batch_decode(
                output[:, batch.input_ids.shape[1] :], skip_special_tokens=True
            )
        ]
        results[strategy] = {
            "answers": answers,
            "correct": sum(gold in a for a, (_, _, gold) in zip(answers, CASES, strict=True)),
            "wrong_nonempty": sum(
                bool(a) and "未知" not in a and gold not in a
                for a, (_, _, gold) in zip(answers, CASES, strict=True)
            ),
            "batch_ms": round(elapsed * 1000),
        }
    return {
        "status": "ok",
        "model": model.config.model_type,
        "parameters": model.num_parameters(),
        "scores": results,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000/api/v1/market")
    parser.add_argument("--model", action="store_true")
    parser.add_argument("--local-model", type=Path)
    args = parser.parse_args()
    with sync_playwright() as pl:
        browser = pl.chromium.launch()
        page = browser.new_page()
        page.goto(args.url)
        rows = page.evaluate(PROBE, CASES)
        browser.close()
    print(
        json.dumps(
            {
                "examples": len(rows),
                "top1_correct": {
                    k: sum(r[k] == i for i, r in enumerate(rows))
                    for k in ["keyword", "agent", "vector", "hybrid"]
                },
                "rows": rows,
                "model": local_comparison(args.local_model, rows)
                if args.local_model
                else compare_model(rows)
                if args.model
                else {"status": "skipped"},
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
