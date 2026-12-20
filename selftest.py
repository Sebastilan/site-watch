"""在断网浏览器中用合成页面验证三站读取和停机。"""
from watch import launch, Halt, fresh, scan, sync_playwright


def check():
    examples = {
        "douyin": '<li class="item"><a href="/video/123">示例</a></li>',
        "xiaohongshu": '<section class="note-item"><a href="/explore/' + 'a' * 24
                        + '?extra=omit">示例</a></section>',
        "weibo": '<div id="pl_feedlist_index"><div class="card-wrap" mid="1">'
                 '<a href="https://weibo.com/123/Example01">示例</a></div></div>',
    }
    with sync_playwright() as pw:
        browser = launch(pw, True)
        page = browser.new_page(offline=True, service_workers="block")
        page.route("**/*", lambda r: r.fulfill(content_type="text/html; charset=utf-8", body=html))
        seen = set()
        for site, card in examples.items():
            html = card * 2
            hits = scan(page, site, "示例 / &")
            items = list(fresh(seen, site, hits))
            assert len(items) == 1 and items[0]["title"] == "示例" and "omit" not in str(items)
            assert not list(fresh(seen, site, hits))
            html = "搜索结果为空"
            assert scan(page, site, "示例") == {}
            for warning in ("操作频繁", "请完成安全验证", "登录后查看更多"):
                html = warning + card
                try:
                    scan(page, site, "示例")
                except Halt:
                    continue
                raise AssertionError((site, warning))
        browser.close()
    print("PASS: three sites, deduplication, empty results, stop conditions")


if __name__ == "__main__":
    check()
