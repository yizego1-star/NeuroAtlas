"""Portable, script-free report with the recorded counts and methods."""

import json
from html import escape


def text(value):
    return escape(str(value))


def table(columns, rows):
    head = "".join(f"<th>{text(c)}</th>" for c in columns)
    body = "".join("<tr>" + "".join(f"<td>{text(v)}</td>" for v in row) + "</tr>" for row in rows)
    return f"<div><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def render(record):
    result = record.get("result")
    if record.get("status") != "complete" or not result:
        raise ValueError("研究尚未完成。")
    data = record["plan"].get("dataset", {})
    parts = ['''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>NeuroAtlas · 研究报告</title>
<style>
body{max-width:860px;margin:3em auto;padding:0 5%;font:16px/1.7 system-ui;color:#143536;overflow-wrap:anywhere}
h2,a{color:#006e63}p,pre{white-space:pre-wrap}div{overflow:auto}table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:6px 10px;border-bottom:1px solid #cdd}th{background:#edf6f3}
small{color:#526684}article{break-inside:avoid;border-top:2px solid #cee;margin-top:2em}
</style><body><b>NeuroAtlas　/　研究报告</b>''',
        f'<h1>{text(record["question"])}</h1>',
        f'<p>{text(record["model"])} · {text(record["created"])} · {text(record["id"])}</p>',
        f'<p>{text(data.get("name", "未选择实验矩阵"))}</p>']
    if data:
        parts.append(f'<small>矩阵与注释版本　{text(data["fingerprint"])}</small>')
    if data.get("source") == "synthetic":
        parts.append("<p><strong>模拟计数仅演示软件功能，不代表生物学测量。</strong></p>")
    parts.append(f'<h2>结论</h2><p>{text(result["conclusion"])}</p><h2>主要发现</h2>')
    for finding in result["findings"]:
        links = " ".join(f'<a href="#{text(e)}">[{text(e)}]</a>' for e in finding["evidence"])
        parts.append(f'<p>{text(finding["text"])} {links}</p>')
    for key, title in (("limitations", "局限"), ("next_steps", "下一步")):
        parts.append(f"<h2>{title}</h2><ul>" + "".join(f"<li>{text(s)}</li>" for s in result[key]) + "</ul>")
    parts.append("<h2>证据与计算参数</h2>")
    for step in record["steps"]:
        eid, d = text(step["id"]), step["details"]
        args = text(json.dumps(step["arguments"], ensure_ascii=False))
        parts.append(f'<article id="{eid}"><h3>{eid} · {text(step["title"])}</h3>'
                     f'<p>{text(step["summary"])}</p><p>{text(d.get("method", ""))}</p>'
                     f'<pre>{text(step["tool"])} {args}</pre>')
        if d.get("columns"):
            parts.append(table(d["columns"], d["rows"]))
        else:
            parts.append(f'<pre>{text(json.dumps(d, ensure_ascii=False, indent=2))}</pre>')
        for link in step["links"]:
            if link["url"].startswith("https://"):
                parts.append(f'<p><a rel="noreferrer" href="{text(link["url"])}">{text(link["label"])}</a></p>')
        parts.append(f'<small>SHA-256　{text(step["sha256"])}</small></article>')
    return "\n".join(parts + ["</body></html>"])
