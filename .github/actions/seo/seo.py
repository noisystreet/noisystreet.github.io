#!/usr/bin/env python3
"""为 Sphinx 构建产物补充页面级 SEO 元数据、sitemap 与结构化数据。"""

import html
import json
import os
import re
from pathlib import Path

import argparse

TAG_RE = re.compile(r"<[^>]+>")
BLOCK_RE = re.compile(r"\n?<!-- seo:start -->.*?<!-- seo:end -->", re.S)
MAIN_RE = re.compile(
    r'<(?:div|main)[^>]*\brole="main"[^>]*>(.*?)</(?:div|main)>', re.S
)
H1_RE = re.compile(r"<h1[^>]*>(.*?)</h1>", re.S)
P_RE = re.compile(r"<p[^>]*>(.*?)</p>", re.S)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S)
EXISTING_RE = (
    re.compile(r'<meta[^>]+name="(?:description|robots)"[^>]*>', re.I),
    re.compile(r'<link[^>]+rel="canonical"[^>]*>', re.I),
    re.compile(r'<meta[^>]+property="og:[^"]+"[^>]*>', re.I),
    re.compile(r'<meta[^>]+name="twitter:[^"]+"[^>]*>', re.I),
)

NOINDEX_PAGES = {"genindex.html", "search.html", "404.html", "py-modindex.html"}


def clean(fragment):
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", fragment, flags=re.S | re.I)
    text = TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = text.replace("¶", " ").replace("\uf0c1", " ")
    return re.sub(r"\s+", " ", text).strip()


def clip(text, limit=150):
    if len(text) <= limit:
        return text
    cut = text[:limit]
    for mark in "。！？；，.!?;,":
        pos = cut.rfind(mark)
        if pos >= limit * 0.6:
            return cut[: pos + 1]
    return cut.rstrip() + "…"


def page_parts(source):
    main = MAIN_RE.search(source)
    body = main.group(1) if main else source
    h1 = H1_RE.search(body)
    heading = clean(h1.group(1)) if h1 else ""
    paragraph = ""
    if h1:
        match = P_RE.search(body, h1.end())
        if match:
            paragraph = clean(match.group(1))
    return heading, paragraph


def canonical_url(base_url, rel_path):
    if rel_path == "index.html":
        return base_url
    return base_url + rel_path


def build_block(title, description, canonical, noindex, site_name, base_url):
    robots = "noindex,follow" if noindex else "index,follow"
    structured = {
        "@context": "https://schema.org",
        "@type": "TechArticle",
        "headline": title,
        "description": description,
        "url": canonical,
        "inLanguage": "zh-CN",
        "isPartOf": {
            "@type": "WebSite",
            "name": site_name,
            "url": base_url,
        },
    }
    structured_json = json.dumps(structured, ensure_ascii=False).replace("</", "<\\/")
    return "\n".join(
        [
            "<!-- seo:start -->",
            f'  <meta name="description" content="{html.escape(description, quote=True)}">',
            f'  <meta name="robots" content="{robots}">',
            f'  <link rel="canonical" href="{html.escape(canonical, quote=True)}">',
            '  <meta property="og:type" content="article">',
            f'  <meta property="og:site_name" content="{html.escape(site_name, quote=True)}">',
            f'  <meta property="og:title" content="{html.escape(title, quote=True)}">',
            f'  <meta property="og:description" content="{html.escape(description, quote=True)}">',
            f'  <meta property="og:url" content="{html.escape(canonical, quote=True)}">',
            '  <meta property="og:locale" content="zh_CN">',
            '  <meta name="twitter:card" content="summary">',
            f'  <meta name="twitter:title" content="{html.escape(title, quote=True)}">',
            f'  <meta name="twitter:description" content="{html.escape(description, quote=True)}">',
            '  <script type="application/ld+json">',
            f"  {structured_json}",
            "  </script>",
            "  <!-- seo:end -->",
        ]
    )


def enhance(root, base_url, site_name, site_description):
    base_url = base_url.rstrip("/") + "/"
    pages = []
    for path in sorted(root.rglob("*.html")):
        rel = path.relative_to(root).as_posix()
        source = path.read_text(encoding="utf-8", errors="ignore")
        heading, paragraph = page_parts(source)
        fallback_title = clean(TITLE_RE.search(source).group(1)) if TITLE_RE.search(source) else site_name
        is_index = rel == "index.html"
        if is_index:
            title = heading or site_name
            description = site_description
        else:
            title = f"{heading or fallback_title} — {site_name}"
            if len(paragraph) >= 40:
                description = clip(paragraph)
            elif paragraph:
                description = clip(f"{heading}：{paragraph}")
            else:
                description = clip(f"{heading}：{site_description}")
        canonical = canonical_url(base_url, rel)
        noindex = rel in NOINDEX_PAGES
        block = build_block(title, description, canonical, noindex, site_name, base_url)

        source = BLOCK_RE.sub("", source)
        for pattern in EXISTING_RE:
            source = pattern.sub("", source)
        if "</head>" not in source:
            continue
        if TITLE_RE.search(source):
            source = TITLE_RE.sub(
                f"<title>{html.escape(title)}</title>", source, count=1
            )
        source = source.replace("</head>", block + "\n</head>", 1)
        path.write_text(source, encoding="utf-8")
        if not noindex:
            pages.append(canonical)

    sitemap = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        *[f"  <url><loc>{html.escape(url)}</loc></url>" for url in pages],
        "</urlset>",
        "",
    ]
    (root / "sitemap.xml").write_text("\n".join(sitemap), encoding="utf-8")
    print(f"SEO: {len(pages)} pages, sitemap -> {base_url}sitemap.xml")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=os.environ.get("SEO_ROOT", "_build/html"))
    parser.add_argument(
        "--base-url",
        default=os.environ.get("SEO_BASE_URL", "https://noisystreet.github.io/"),
    )
    parser.add_argument("--site-name", default=os.environ.get("SEO_SITE_NAME", "文档"))
    parser.add_argument(
        "--description", default=os.environ.get("SEO_DESCRIPTION", "")
    )
    args = parser.parse_args()
    root = Path(args.root)
    if not root.is_dir():
        raise SystemExit(f"HTML 目录不存在: {root}")
    enhance(root, args.base_url, args.site_name, args.description)


if __name__ == "__main__":
    main()
