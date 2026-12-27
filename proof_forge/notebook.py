"""Self-contained, read-only proof notes. All report strings are escaped."""
from html import escape
import json

from . import __version__


LABELS = dict(init="初始化", preserve="归纳保持", exit="退出结果",
              lower_bound="度量下界", decrease="严格下降")
SOURCES = {"guard": "守卫与步长", "entry-or-bound": "初值或步长边界",
           "stride": "步长整除", "residue": "余数", "balance": "变化量守恒",
           "quotient": "商与累计次数"}
STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f4f5f1;color:#192d37;font:16px/1.72 system-ui,sans-serif}
main{max-width:890px;margin:auto;padding:36px 5%}header{background:#142f3a;color:#fff;padding:30px;border-radius:16px}
h1{font-size:30px;margin:12px 0 4px;overflow-wrap:anywhere}h2{font-size:19px;margin:28px 0 10px}
section,details{border:1px solid #d3deda;border-radius:12px;padding:16px 20px;margin:10px 0;background:white}
summary{cursor:pointer;font-weight:600}small,.tag{letter-spacing:.08em;font-size:13px;font-weight:600}
.tag{color:#9ee6d7}pre,code{font:14px/1.7 Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere}
pre{margin:8px 0}b{color:#126453}aside{display:flex;gap:8px;flex-wrap:wrap}
aside span{background:#e3ebe9;border-radius:6px;padding:5px 10px;font-size:14px}
footer{color:#536b74;font-size:13px;margin-top:28px}p{margin:6px 0}
@media print{body{background:white}section{break-inside:avoid}details{break-inside:avoid}}
"""


def render(data, description):
    def safe(value):
        return escape(str(value))

    def block(value):
        return "<pre>" + safe(value) + "</pre>"

    def values(mapping):
        return block(json.dumps(mapping, ensure_ascii=False, indent=2))

    status = data["status"]
    title = {"PROVED": "已证明符合规约", "DISPROVED": "已重放错误",
             "UNKNOWN": "暂时无法判断", "INVALID_SPEC": "输入域为空",
             "CHECK_ERROR": "检查异常", "INPUT_ERROR": "输入不受支持"}.get(status, status)
    name = safe(data.get("function", "Proof Forge"))
    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">""",
             f"<title>{name} · Proof Forge</title><style>{STYLE}</style><main><header>",
             f'<small class="tag">PROOF FORGE　/　{__version__}　 ·　{safe(status)}</small>',
             f"<h1>{name}　{safe(title)}</h1>",
             f'<p>用时 {safe(data.get("elapsed_ms", 0))} ms　·　模型请求 {safe(data.get("api_calls", 0))} 次</p></header>']
    contract = data.get("contract", {})
    if contract:
        parts.append("<h2>验证目标</h2><section>")
        for field, label in [("requires", "合法输入"), ("ensures", "返回要求")]:
            if field in contract:
                parts.append(f"<b>{label}</b>" + block(contract[field]))
        parts.append("</section>")
    chosen = data.get("selected") or {}
    checks = chosen.get("checks") or data.get("checks")
    if isinstance(checks, dict) and checks:
        parts.append("<h2>验证条件</h2><aside>")
        for k, v in checks.items():
            label = {"sat": "存在局部反模型", "unsat": "通过"}.get(str(v), v)
            parts.append(f"<span>{safe(LABELS.get(k,k))} · {safe(label)}</span>")
        parts.append("</aside>")
    trace = data.get("composition")
    if trace and trace["outcome"] == "minimum":
        ids = trace["chosen"]
        parts.append(f"<h2>最少补充 {len(ids)} 条关系</h2><section>"
                     f"固定以下基础不变量和度量，在报告中的 {len(trace['pool'])} 条候选内比较。"
                     "每个顶层合取项按一条计算。其他候选集合可能有更短的证明。"
                     "<details><summary>基础不变量和度量</summary>" + block(trace["base"]) +
                     block(trace["rank"]) + "</details>")
        for i, item in enumerate(trace["pool"]):
            origin = SOURCES.get(item["origin"], item["origin"])
            label = "选用" if i in ids else "未选"
            parts.append(f"<b>#{i+1}　{label} · {safe(origin)}</b>" + block(item["text"]))
        parts.append("</section>")
    if trace and trace["samples"]:
        parts.append("<h2>反模型怎样排除候选组合</h2>"
                     "<p>这些是验证条件允许的局部状态，未确认程序能够到达。展开查看排除依据。</p>")
        for n, sample in enumerate(trace["samples"], 1):
            choice = " + ".join(f"#{i+1}" for i in sample["choice"]) or "仅基础关系"
            kind = LABELS[sample["obligation"]]
            parts.append(f"<details><summary>{n:02}　{choice}　·　{kind}失败</summary>" +
                         values(sample["values"]) + "</details>")
    evidence = data.get("evidence") or {}
    if status == "DISPROVED":
        parts.append("<h2>在原程序中重放</h2><section>" + values(evidence) + "</section>")
    parts.append("<h2>检查记录</h2><section>" + block(description) + "</section>")
    parts.append("<footer>本页用于阅读。复查需要原程序、原规约和获证 JSON。"
                 "结论依赖前端语义、规约与求解器。<br>" + safe(data.get("identity", "")) +
                 "</footer></main></html>")
    return "".join(parts)
