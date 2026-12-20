"""只读搜索三站，向本地终端报告新条目。"""
import argparse
import json
import re
import time
import shutil
from pathlib import Path
from urllib.parse import quote, urlsplit

from playwright.sync_api import Error, sync_playwright

# 首页、搜索地址、卡片、标题、允许的详情路径
SITES = {
    "douyin": (
        "www.douyin.com", "https://www.douyin.com/search/{}?type=video&sort_type=2",
        "li[class], div[data-e2e='search-common-video'], div[id^='waterfall_item']",
        "[class*='title'], div[class*='desc']", r"/(?:video|note)/(\d+)",
    ),
    "xiaohongshu": (
        "www.xiaohongshu.com", "https://www.xiaohongshu.com/search_result?keyword={}",
        "section.note-item, div.note-item", ".title, [class*='title']",
        r"/(?:explore|search_result|discovery/item)/([0-9a-f]{24})",
    ),
    "weibo": (
        "weibo.com", "https://s.weibo.com/weibo?q={}&xsort=time",
        "#pl_feedlist_index div.card-wrap[mid]", "p.txt, .content p",
        r"/(\d+/[0-9A-Za-z]{9,})",
    ),
}
STOP = re.compile(
    "验证码中间页|请完成.{0,6}验证|请通过验证|拖动.{0,6}滑块|向右滑动完成|"
    "操作频繁|访问频繁|请求频繁|账号异常|帐号异常|访问异常|登录后|请先登录|扫码登录"
)
EMPTY = re.compile("没有找到相关内容|搜索结果为空|暂无相关|找到0条结果|抱歉，未找到")
BLOCK = "#login-panel-new, #captcha, #red-captcha, [class*='captcha'], " \
        "[class*='geetest'], iframe[src*='verify']"


class Halt(Exception):
    pass


def extract(page, site):
    host, template, cards, title, path = SITES[site]
    current = urlsplit(page.url)
    if (current.hostname != urlsplit(template).hostname or current.scheme != "https"
            or re.search(r"/(login|verify|captcha|signin)", current.path)):
        raise Halt("跳转到非搜索页")
    body = page.locator("body").inner_text(timeout=3000)
    if STOP.search(page.title() + "\n" + body) or page.locator(BLOCK).evaluate_all(
        "els => els.some(e => e.offsetWidth && e.offsetHeight)"
    ):
        raise Halt("出现验证、登录或异常提示")
    if EMPTY.search(body):
        return {}
    rows = page.locator(cards).evaluate_all("""(cards, selector) => cards.map(c => [
        (c.querySelector(selector)?.innerText || c.innerText).slice(0, 160),
        [...c.querySelectorAll('a[href]')].map(a => [a.origin, a.pathname])
    ])""", title)
    hits = {}
    for label, links in rows:
        for origin, pathname in links:
            match = re.fullmatch(path, pathname.rstrip("/"))
            if match and origin in {"https://" + host, "https://www." + host.removeprefix("www.")}:
                hits[match[1]] = " ".join(label.split())
                break
        if len(hits) == 20:
            break
    return hits or None


def scan(page, site, word):
    response = page.goto(SITES[site][1].format(quote(word, safe="")),
                         wait_until="domcontentloaded", timeout=30000)
    if not response or not response.ok:
        raise Halt("搜索页响应异常")
    for _ in range(40):
        hits = extract(page, site)
        if hits is not None:
            return hits
        page.wait_for_timeout(500)
    raise Halt("未识别搜索结果")


def fresh(seen, site, hits):
    for key, label in hits.items():
        if (site, key) not in seen:
            seen.add((site, key))
            yield {"site": site, "id": key, "title": label}


def launch(pw, headless):
    path = pw.chromium.executable_path
    if not Path(path).is_file():
        path = shutil.which("chromium")
    return pw.chromium.launch(executable_path=path, headless=headless, args=["--mute-audio"])


def run(args):
    with sync_playwright() as pw:
        browser = launch(pw, False)
        context = browser.new_context(accept_downloads=False)
        pages = {}
        for site in dict.fromkeys(args.sites):
            page = pages[site] = context.new_page()
            page.goto("https://" + SITES[site][0], wait_until="domcontentloaded")
            input(site + "：请在浏览器自行登录，完成后回车；异常请按 Ctrl+C 退出。")
        seen = set()
        while True:
            for site, page in pages.items():
                print("扫描：" + site, flush=True)
                hits = scan(page, site, args.word)
                for item in fresh(seen, site, hits):
                    print(json.dumps(item, ensure_ascii=False), flush=True)
            if args.once:
                return
            time.sleep(1800)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("word", help="一个搜索词")
    parser.add_argument("--sites", nargs="+", choices=list(SITES), default=list(SITES))
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if not args.word.strip():
        parser.error("搜索词不能为空")
    try:
        run(args)
    except Halt as exc:
        raise SystemExit("已停止全部扫描：" + str(exc))
    except (Error, EOFError):
        raise SystemExit("已停止全部扫描：浏览器或交互终端不可用，或页面超时。")
    except KeyboardInterrupt:
        raise SystemExit(130)
