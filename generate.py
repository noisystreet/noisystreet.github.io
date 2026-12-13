#!/usr/bin/env python3
"""生成 noisystreet.github.io 的首页与站点元数据。

数据源：projects.json
视图：template.html
产物：index.html、robots.txt、sitemap.xml

用法：
    python3 generate.py                   # 重新生成产物
    python3 generate.py --check           # 只校验：数据完整、产物与模板一致
    python3 generate.py --check --links   # 额外探测各文档站是否可访问
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / "projects.json"
TEMPLATE = ROOT / "template.html"
OG_IMAGE = "/og.png"

CARD = (
    '      <a class="card" href="{url}">\n'
    "        <h3>{title}</h3>\n"
    "        <p>{desc}</p>\n"
    "      </a>"
)

SECTION = (
    '  <section class="cat" id="cat-{cat_id}">\n'
    "    <h2>{name} <span>· {count} 篇</span></h2>\n"
    '    <div class="grid">\n'
    "{cards}\n"
    "    </div>\n"
    "  </section>"
)

NAV_ITEM = '    <a href="#cat-{cat_id}">{name}<span class="n">{count}</span></a>'

SLUG_RE = re.compile(r"[a-z0-9][a-z0-9_-]*")


def fail(message: str) -> None:
    print(f"错误：{message}", file=sys.stderr)
    sys.exit(1)


def load_data() -> dict:
    data = json.loads(PROJECTS.read_text(encoding="utf-8"))
    for key in ("site", "title", "description", "categories", "projects"):
        if not data.get(key):
            fail(f"projects.json 缺少字段：{key}")

    category_ids: list[str] = []
    for category in data["categories"]:
        for key in ("id", "name"):
            if not category.get(key):
                fail(f"分类缺少字段 {key}：{category}")
        if not SLUG_RE.fullmatch(category["id"]):
            fail(f"分类 id 只能是 ASCII 小写字母、数字、- 或 _：{category['id']}")
        if category["id"] in category_ids:
            fail(f"分类 id 重复：{category['id']}")
        category_ids.append(category["id"])

    seen: set[str] = set()
    for project in data["projects"]:
        for key in ("slug", "title", "desc", "category"):
            if not project.get(key):
                fail(f"项目缺少字段 {key}：{project}")
        slug = project["slug"]
        if not SLUG_RE.fullmatch(slug):
            fail(f"slug 只能是 ASCII 小写字母、数字、- 或 _：{slug}")
        if slug in seen:
            fail(f"slug 重复：{slug}")
        if project["category"] not in category_ids:
            fail(f"项目 {slug} 的分类不存在：{project['category']}")
        seen.add(slug)
    return data


def render(data: dict) -> dict[str, str]:
    site = data["site"].rstrip("/") + "/"
    title = data["title"]
    description = data["description"]

    grouped: dict[str, list[dict]] = {category["id"]: [] for category in data["categories"]}
    for project in data["projects"]:
        grouped[project["category"]].append(project)
    ordered = [project for projects in grouped.values() for project in projects]

    nav: list[str] = []
    sections: list[str] = []
    for category in data["categories"]:
        members = grouped[category["id"]]
        if not members:
            print(f"提示：分类 {category['name']} 暂无项目，已跳过")
            continue
        name = html.escape(category["name"])
        nav.append(NAV_ITEM.format(cat_id=category["id"], name=name, count=len(members)))
        cards = "\n".join(
            CARD.format(
                url=site + project["slug"] + "/",
                title=html.escape(project["title"]),
                desc=html.escape(project["desc"]),
            )
            for project in members
        )
        sections.append(
            SECTION.format(
                cat_id=category["id"], name=name, count=len(members), cards=cards
            )
        )

    json_ld = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": title,
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": index,
                "name": project["title"],
                "url": site + project["slug"] + "/",
            }
            for index, project in enumerate(ordered, start=1)
        ],
    }

    values = {
        "TITLE": html.escape(title),
        "DESCRIPTION": html.escape(description),
        "CANONICAL": site,
        "OG_IMAGE": site.rstrip("/") + OG_IMAGE,
        "COUNT": str(len(ordered)),
        "NAV": "\n".join(nav),
        "SECTIONS": "\n\n".join(sections),
        "YEAR": str(date.today().year),
        "JSON_LD": json.dumps(json_ld, ensure_ascii=False, indent=2),
    }

    page = TEMPLATE.read_text(encoding="utf-8")
    for key, value in values.items():
        page = page.replace("{{" + key + "}}", value)
    leftover = re.findall(r"\{\{[A-Z_]+\}\}", page)
    if leftover:
        fail(f"模板中存在未替换的占位符：{', '.join(sorted(set(leftover)))}")

    sitemap_urls = [site] + [site + project["slug"] + "/" for project in ordered]
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(f"  <url><loc>{url}</loc></url>" for url in sitemap_urls)
        + "\n</urlset>\n"
    )
    robots = f"User-agent: *\nAllow: /\n\nSitemap: {site}sitemap.xml\n"

    return {"index.html": page, "sitemap.xml": sitemap, "robots.txt": robots}


def write_outputs(outputs: dict[str, str]) -> None:
    for name, content in outputs.items():
        path = ROOT / name
        if path.exists() and path.read_text(encoding="utf-8") == content:
            print(f"未变化  {name}")
            continue
        path.write_text(content, encoding="utf-8")
        print(f"已生成  {name}")


def check_outputs(outputs: dict[str, str]) -> bool:
    stale = []
    for name, content in outputs.items():
        path = ROOT / name
        if not path.exists():
            stale.append(f"{name}（缺失）")
        elif path.read_text(encoding="utf-8") != content:
            stale.append(f"{name}（过期）")
    if stale:
        print("产物需要重新生成：" + "、".join(stale), file=sys.stderr)
        return False
    print(f"产物已是最新：{', '.join(outputs)}")
    return True


def probe(url: str, timeout: int = 15) -> str:
    request = urllib.request.Request(
        url, method="HEAD", headers={"User-Agent": "noisystreet-site-check"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return "ok" if response.status < 400 else str(response.status)
    except urllib.error.HTTPError as error:
        return "ok" if error.code < 400 else str(error.code)
    except Exception as error:  # noqa: BLE001 - 网络异常统一降级为失败原因
        return str(error)


def check_links(data: dict) -> bool:
    site = data["site"].rstrip("/") + "/"
    urls = [site] + [site + project["slug"] + "/" for project in data["projects"]]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(probe, urls))

    failures = [(url, result) for url, result in zip(urls, results) if result != "ok"]
    for url, result in zip(urls, results):
        print(f"  {'OK  ' if result == 'ok' else 'FAIL'}  {url}  {'' if result == 'ok' else result}")
    if failures:
        print(f"链接检查失败：{len(failures)} 个地址不可用", file=sys.stderr)
        return False
    print(f"链接检查通过：{len(urls)} 个地址均可访问")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 noisystreet.github.io 首页")
    parser.add_argument("--check", action="store_true", help="只校验，不写文件")
    parser.add_argument("--links", action="store_true", help="探测收录站点是否可访问")
    args = parser.parse_args()

    data = load_data()
    outputs = render(data)

    ok = True
    if args.check or args.links:
        ok = check_outputs(outputs) and ok
    else:
        write_outputs(outputs)
    if args.links:
        ok = check_links(data) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
