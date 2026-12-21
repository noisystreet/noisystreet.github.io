# noisystreet.github.io

noisystreet 的个人技术站索引：文档与笔记、开源项目入口。

- 在线访问：<https://noisystreet.github.io/>
- 开源项目页：<https://noisystreet.github.io/projects.html>

## 目录结构

```
projects.json   # 站点数据源：分类、文档项目、开源项目
template.html   # 页面模板
style.css       # 页面样式
generate.py     # 生成脚本
index.html      # 生成产物：文档与笔记
projects.html   # 生成产物：开源项目
sitemap.xml     # 生成产物：站点地图
robots.txt      # 生成产物：爬虫规则
reader/         # 文档阅读增强资源（阅读进度、目录、Mermaid）
```

`index.html`、`projects.html`、`sitemap.xml`、`robots.txt` 均由 `generate.py` 生成，请勿手工编辑。

## 新增或更新收录

1. 编辑 `projects.json`，在 `projects`（文档）或 `opensource`（开源项目）中增改条目。
2. 重新生成产物并校验：

```bash
python3 generate.py                  # 重新生成产物
python3 generate.py --check          # 校验数据完整、产物与模板一致
python3 generate.py --check --links  # 额外探测各文档站是否可访问
```

## 本地预览

```bash
python3 -m http.server 8000
# 打开 http://127.0.0.1:8000/
```
