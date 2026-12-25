"""Optional end-to-end check. Run explicitly after installing the browser model."""

import socket
import threading
import time
from uuid import uuid4

import pytest
import uvicorn
from playwright.sync_api import sync_playwright

from app.main import app
from app.market.routes import ASSETS, MODEL_FILES


@pytest.fixture
def market_url():
    assert all((ASSETS / f).is_file() for f in MODEL_FILES), (
        "Run scripts/setup_market_model.py first"
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", ws="none"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            yield f"http://127.0.0.1:{sock.getsockname()[1]}/api/v1/market"
        finally:
            server.should_exit = True
            thread.join(5)


def test_market_in_browser(market_url):
    url = market_url
    stamp = uuid4().hex[:8]
    with sync_playwright() as pl:
        b = pl.chromium.launch(args=["--no-sandbox"])
        errors = []

        def btn(page, name):
            return page.get_by_role("button", name=name, exact=True)

        def signup(name, width):
            p = b.new_page(viewport={"width": width, "height": 850})
            p.set_default_timeout(45000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto(url)
            btn(p, "注册").click()
            p.fill("[name=name]", name + stamp)
            p.fill("[name=password]", "test-pass-123")
            btn(p, "创建账号，领取 100 积分").click()
            p.get_by_text("100 积分", exact=True).wait_for()
            return p

        a = signup("seller", 1230)
        btn(a, "＋ 制作记忆包").click()
        a.select_option("[name=category]", "校园生活")
        a.fill("[name=title]", "校园失物指南")
        a.fill("[name=description]", "重点笔记")
        a.set_input_files(
            "[type=file]",
            {
                "name": "test.md",
                "mimeType": "text/plain",
                "buffer": "自行车遗失后可前往保卫处登记。".encode(),
            },
        )
        btn(a, "生成草稿").click()
        a.fill("[name=sample]", "自行车遗失")
        btn(a, "确认上架").click()
        btn(a, "下架").first.wait_for()
        c = signup("buyer", 390)
        c.select_option("[aria-label=筛选分类]", "专业课程")
        btn(c, "清除筛选").click()
        c.select_option("[aria-label=筛选分类]", "校园生活")
        c.select_option("[aria-label=排序]", "为我推荐")
        btn(c, "试读").first.click()
        assert c.locator("dialog blockquote").inner_text() == "自行车遗失"
        btn(c, "关闭").click()
        btn(c, "购买").first.click()
        btn(c, "确认支付 10 积分").click()
        btn(c, "停用").wait_for()
        btn(c, "写评价").click()
        c.select_option("[aria-label=评分]", "4")
        c.fill("dialog textarea", "资料有帮助")
        btn(c, "保存评价").click()
        btn(c, "★ 4 (1)").wait_for()
        c.reload()
        btn(c, "记忆问答").click()
        c.check("[name=semantic]")
        requests = []
        c.on(
            "request",
            lambda r: requests.append(r.post_data_json) if r.url.endswith("/ask") else None,
        )
        c.fill("[name=query]", "单车丢了找谁")
        btn(c, "提问").click()
        c.locator("#output").get_by_text("保卫处", exact=False).first.wait_for(state="attached")
        assert "query" not in requests[-1]
        assert "语义与关键词" in c.locator("#output").inner_text()
        assert c.evaluate("async () => (await storage('load'))[0].vectors[0].length") == 512
        c.select_option("[name=mode]", "auto")
        c.fill("[name=query]", "自行车遗失怎么办？北洋园图书馆开放时间？")
        btn(c, "提问").click()
        c.locator("#output").get_by_text("校园公开服务目录", exact=False).first.wait_for()
        assert len(requests[-1]["hits"]) == 1
        assert c.evaluate("document.documentElement.scrollWidth <= innerWidth")
        btn(c, "我的书架").click()
        btn(c, "停用").click()
        btn(c, "启用").wait_for()
        btn(c, "记忆问答").click()
        assert btn(c, "请先下载并启用记忆包").is_disabled()
        c.select_option("[name=mode]", "both")
        c.fill("[name=query]", "自行车遗失怎么办？北洋园图书馆开放时间？")
        btn(c, "提问").click()
        c.locator("#output").get_by_text("校园公开服务目录", exact=False).first.wait_for()
        assert requests[-1]["hits"] == [] and "保卫处" not in c.locator("#output").inner_text()
        btn(c, "我的书架").click()
        btn(c, "移出本机").click()
        btn(c, "下载并启用").wait_for()
        btn(a, "交易记录").click()
        a.get_by_text("110 积分", exact=True).wait_for()
        btn(a, "我的发布").click()
        btn(a, "下架").click()
        btn(a, "编辑商品").click()
        a.fill("dialog [name=price]", "20")
        btn(a, "保存商品信息").click()
        a.get_by_text("20 积分", exact=True).wait_for()
        assert not errors, errors
        b.close()


def test_browser_only_note_and_quiz(market_url):
    with sync_playwright() as pl:
        browser = pl.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 390, "height": 812})
        page.set_default_timeout(10000)
        sent = []
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: sent.append(r.post_data or "") if r.method != "GET" else None)

        def click(label):
            page.get_by_role("button", name=label, exact=True).click()

        def ask(q):
            page.fill("[name=query]", q)
            click("提问")
            page.locator("#output h3").get_by_text(q, exact=True).wait_for()

        def signup():
            click("注册")
            page.fill("[name=name]", "local" + uuid4().hex[:8])
            page.fill("[name=password]", "demo-password")
            click("创建账号，领取 100 积分")
            click("我的书架")

        page.goto(market_url)
        signup()
        click("新建本机笔记")
        page.set_input_files(
            "dialog input[type=file]",
            {
                "name": "星桥.md",
                "mimeType": "text/plain",
                "buffer": "星桥读书会的暗号是“蓝色星环”。".encode(),
            },
        )
        page.locator("dialog textarea").wait_for()
        click("保存到本机")
        click("去提问 →")
        ask("星桥的暗号是什么")
        assert "蓝色星环" in page.locator("#output").inner_text()
        ask("那它呢？")
        assert "接着问" in page.locator("#output").inner_text()
        assert "蓝色星环" in page.locator("#output").inner_text()
        assert len(sent) == 1
        click("清空对话")
        ask("那它呢？")
        assert "未命中" in page.locator("#output").inner_text()
        page.select_option("[name=mode]", "both")
        ask("星桥读书会的暗号和北洋园图书馆开放时间")
        assert "蓝色星环" in page.locator("#output").inner_text()
        assert "校园公开服务目录" in page.locator("#output").inner_text()
        assert not any("蓝色星环" in body or "local-" in body for body in sent)
        page.reload()
        click("书架自测")
        assert "蓝色星环" not in page.locator("#view").inner_text()
        page.fill('input[placeholder="填写原文中缺少的内容"]', "蓝色星环")
        click("核对答案")
        page.get_by_text("回答正确", exact=True).wait_for()
        click("查看结果")
        page.get_by_text("本轮答对 1 / 1 题", exact=True).wait_for()
        click("我的书架")
        click("编辑")
        page.fill("dialog textarea", "星桥读书会的暗号是“新版星环”。")
        click("保存到本机")
        click("去提问 →")
        ask("星桥读书会")
        assert "新版星环" in page.locator("#output").inner_text()
        assert "蓝色星环" not in page.locator("#output").inner_text()
        click("我的书架")
        click("停用")
        click("书架自测")
        assert "核对答案" not in page.locator("#view").inner_text()
        click("退出")
        signup()
        assert "星桥" not in page.locator("#view").inner_text()
        assert not errors, errors
        browser.close()
