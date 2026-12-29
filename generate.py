#!/usr/bin/env python3
"""生成 noisystreet.github.io 的页面与站点元数据。

数据源：projects.json
视图：template.html + style.css
产物：index.html、projects.html、robots.txt、sitemap.xml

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
STYLE = ROOT / "style.css"
OG_IMAGE = "/og.png"

NAV_LINKS = (
    ("docs", "文档笔记", "./"),
    ("projects", "开源项目", "projects.html"),
)

CARD = (
    '      <a class="card" href="{url}">\n'
    "        <h3>{title}</h3>\n"
    "        <p>{desc}</p>\n"
    "      </a>"
)

REPO_ITEM = (
    '      <li>\n'
    '        <a href="{url}">\n'
    '          <span class="repo-main">\n'
    '            <span class="repo-name">{name}</span>\n'
    '            <span class="repo-desc">{desc}</span>\n'
    '          </span>\n'
    '          <span class="meta">{meta}</span>\n'
    '        </a>\n'
    '      </li>'
)

REPO_SECTION = (
    '  <section class="cat" id="cat-{cat_id}">\n'
    "    <h2>{name} <span>· {count} 个</span></h2>\n"
    '    <ul class="repo-list">\n'
    "{items}\n"
    "    </ul>\n"
    "  </section>"
)

SECTION = (
    '  <section class="cat" id="cat-{cat_id}">\n'
    "    <h2>{name} <span>· {count} {unit}</span></h2>\n"
    '    <div class="grid">\n'
    "{cards}\n"
    "    </div>\n"
    "  </section>"
)

CAT_NAV_ITEM = '    <a href="#cat-{cat_id}">{name}<span class="n">{count}</span></a>'

SLUG_RE = re.compile(r"[a-z0-9][a-z0-9_-]*")
REPO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def fail(message: str) -> None:
    print(f"错误：{message}", file=sys.stderr)
    sys.exit(1)


def load_data() -> dict:
    data = json.loads(PROJECTS.read_text(encoding="utf-8"))
    for key in (
        "site",
        "brand",
        "github",
        "pages",
        "categories",
        "opensource_categories",
        "projects",
        "opensource",
    ):
        if not data.get(key):
            fail(f"projects.json 缺少字段：{key}")

    for page in ("docs", "projects"):
        meta = data["pages"].get(page)
        if not meta:
            fail(f"pages 缺少页面：{page}")
        for key in ("title", "subtitle", "description"):
            if not meta.get(key):
                fail(f"pages.{page} 缺少字段：{key}")

    def collect_category_ids(key: str) -> list[str]:
        ids: list[str] = []
        for category in data[key]:
            for field in ("id", "name"):
                if not category.get(field):
                    fail(f"分类缺少字段 {field}：{category}")
            if not SLUG_RE.fullmatch(category["id"]):
                fail(f"分类 id 只能是 ASCII 小写字母、数字、- 或 _：{category['id']}")
            if category["id"] in ids:
                fail(f"分类 id 重复：{category['id']}")
            ids.append(category["id"])
        return ids

    category_ids = collect_category_ids("categories")
    repo_category_ids = collect_category_ids("opensource_categories")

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

    repos: set[str] = set()
    for repo in data["opensource"]:
        for key in ("name", "desc", "category"):
            if not repo.get(key):
                fail(f"开源项目缺少字段 {key}：{repo}")
        if not REPO_RE.fullmatch(repo["name"]):
            fail(f"仓库名只能包含字母、数字、. _ -：{repo['name']}")
        if repo["name"] in repos:
            fail(f"仓库名重复：{repo['name']}")
        if repo["category"] not in repo_category_ids:
            fail(f"仓库 {repo['name']} 的分类不存在：{repo['category']}")
        if not isinstance(repo.get("stars", 0), int) or repo.get("stars", 0) < 0:
            fail(f"仓库 {repo['name']} 的 stars 需为非负整数")
        repos.add(repo["name"])
    return data


def build_docs(data: dict, site: str) -> tuple[str, list[dict]]:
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
        nav.append(CAT_NAV_ITEM.format(cat_id=category["id"], name=name, count=len(members)))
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
                cat_id=category["id"],
                name=name,
                count=len(members),
                unit="篇",
                cards=cards,
            )
        )

    main = (
        '  <nav class="cat-nav" aria-label="文档分类">\n'
        f'    <span class="total">共 {len(ordered)} 篇</span>\n'
        + "\n".join(nav)
        + "\n  </nav>\n\n"
        + "\n\n".join(sections)
    )
    return main, ordered


def build_opensource(data: dict, site: str) -> tuple[str, list[dict]]:
    github = data["github"].rstrip("/") + "/"
    grouped: dict[str, list[dict]] = {
        category["id"]: [] for category in data["opensource_categories"]
    }
    for repo in data["opensource"]:
        grouped[repo["category"]].append(repo)
    ordered = [repo for repos in grouped.values() for repo in repos]

    nav: list[str] = []
    sections: list[str] = []
    for category in data["opensource_categories"]:
        members = grouped[category["id"]]
        if not members:
            print(f"提示：开源分类 {category['name']} 暂无项目，已跳过")
            continue
        name = html.escape(category["name"])
        nav.append(
            CAT_NAV_ITEM.format(
                cat_id=category["id"], name=name, count=len(members)
            )
        )
        items: list[str] = []
        for repo in members:
            meta: list[str] = []
            if repo.get("language"):
                meta.append(f'<span class="tag">{html.escape(repo["language"])}</span>')
            if repo.get("stars"):
                meta.append(f'<span class="star">★ {repo["stars"]}</span>')
            items.append(
                REPO_ITEM.format(
                    url=github + repo["name"],
                    name=html.escape(repo["name"]),
                    desc=html.escape(repo["desc"]),
                    meta="".join(meta),
                )
            )
        sections.append(
            REPO_SECTION.format(
                cat_id=category["id"],
                name=name,
                count=len(members),
                items="\n".join(items),
            )
        )

    main = (
        '  <nav class="cat-nav" aria-label="开源项目分类">\n'
        f'    <span class="total">共 {len(ordered)} 个</span>\n'
        + "\n".join(nav)
        + "\n  </nav>\n\n"
        + "\n\n".join(sections)
    )
    return main, ordered


def nav_html(data: dict, active: str) -> str:
    rows: list[str] = []
    for key, name, href in NAV_LINKS:
        current = ' aria-current="page"' if key == active else ""
        rows.append(f'      <a href="{href}"{current}>{name}</a>')
    rows.append(f'      <a href="{data["github"]}" rel="noopener">GitHub</a>')
    return "\n".join(rows)


def render_page(
    data: dict,
    template: str,
    page_key: str,
    filename: str,
    main: str,
    items: list[dict],
) -> str:
    site = data["site"].rstrip("/") + "/"
    meta = data["pages"][page_key]
    canonical = site if filename == "index.html" else site + filename
    title = f'{data["brand"]} · {meta["title"]}'

    if page_key == "projects":
        list_items = [
            {
                "@type": "ListItem",
                "position": index,
                "item": {
                    "@type": "SoftwareSourceCode",
                    "name": item["name"],
                    "description": item.get("description", ""),
                    "url": item["url"],
                    "codeRepository": item["url"],
                    **(
                        {"programmingLanguage": item["language"]}
                        if item.get("language")
                        else {}
                    ),
                },
            }
            for index, item in enumerate(items, start=1)
        ]
    else:
        list_items = [
            {
                "@type": "ListItem",
                "position": index,
                "name": item["name"],
                "url": item["url"],
            }
            for index, item in enumerate(items, start=1)
        ]

    json_ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "name": data["brand"],
                "url": site,
                "inLanguage": "zh-CN",
            },
            {
                "@type": "Person",
                "name": data["brand"],
                "url": site,
                "sameAs": [data["github"]],
            },
            {
                "@type": "ItemList",
                "name": title,
                "itemListElement": list_items,
            },
        ],
    }

    values = {
        "TITLE": html.escape(title),
        "DESCRIPTION": html.escape(meta["description"]),
        "BRAND": html.escape(data["brand"]),
        "SUBTITLE": html.escape(meta["subtitle"]),
        "CANONICAL": canonical,
        "OG_IMAGE": site.rstrip("/") + OG_IMAGE,
        "NAV": nav_html(data, page_key),
        "MAIN": main,
        "YEAR": str(date.today().year),
        "JSON_LD": json.dumps(json_ld, ensure_ascii=False, indent=2),
    }

    page = template
    for key, value in values.items():
        page = page.replace("{{" + key + "}}", value)
    leftover = re.findall(r"\{\{[A-Z_]+\}\}", page)
    if leftover:
        fail(f"模板中存在未替换的占位符：{', '.join(sorted(set(leftover)))}")
    return page


def render(data: dict) -> dict[str, str]:
    if not STYLE.exists():
        fail("缺少 style.css")
    site = data["site"].rstrip("/") + "/"
    template = TEMPLATE.read_text(encoding="utf-8")

    docs_main, doc_projects = build_docs(data, site)
    oss_main, repos = build_opensource(data, site)

    doc_items = [
        {"name": project["title"], "url": site + project["slug"] + "/"}
        for project in doc_projects
    ]
    repo_items = [
        {
            "name": repo["name"],
            "url": data["github"].rstrip("/") + "/" + repo["name"],
            "description": repo["desc"],
            "language": repo.get("language", ""),
        }
        for repo in repos
    ]

    pages = {
        "index.html": render_page(data, template, "docs", "index.html", docs_main, doc_items),
        "projects.html": render_page(
            data, template, "projects", "projects.html", oss_main, repo_items
        ),
    }

    sources = (PROJECTS, TEMPLATE, STYLE, Path(__file__).resolve())
    lastmod = date.fromtimestamp(max(path.stat().st_mtime for path in sources)).isoformat()
    sitemap_urls = [
        (site, lastmod),
        (site + "projects.html", lastmod),
    ] + [(item["url"], None) for item in doc_items]
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(
            f"  <url><loc>{url}</loc>"
            + (f"<lastmod>{modified}</lastmod>" if modified else "")
            + "</url>"
            for url, modified in sitemap_urls
        )
        + "\n</urlset>\n"
    )
    robots = f"User-agent: *\nAllow: /\n\nSitemap: {site}sitemap.xml\n"

    pages["sitemap.xml"] = sitemap
    pages["robots.txt"] = robots
    return pages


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
    parser = argparse.ArgumentParser(description="生成 noisystreet.github.io 站点页面")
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
