"""Local workflow. Proof assistance needs separate confirmation before sharing source."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from .check_cli import bounded, explain
from .intent import propose
from .wizard import MENU, draft, preview


def prepare(fields, online):
    problem, source, manual, example = fields
    if not source.strip():
        raise ValueError("请先选一个 Python 文件，或把函数粘贴到解答框")
    goal, examples = propose(problem) if online else (manual, [])
    if example.strip():
        examples.append(example.strip())
    name, desc, spec, samples, oracle = draft(source, goal)
    return spec, preview(name, desc, samples, oracle, examples)


def verify(source, spec, assist=False):
    cached = assist == "cached"
    candidate = None
    if cached:
        path = Path(__file__).resolve().parents[1] / "examples/discrete_sum_ai.json"
        candidate = path.read_text(encoding="utf8")
    return bounded(dict(source=source, spec=spec, bound=None, budget_ms=45000 if assist else 15000,
                        deepseek=assist is True, candidates=candidate))


def summary(result):
    status = result["status"]
    if status == "PROVED":
        return "已证明符合要求", "对所有符合已确认条件的输入，解答都会结束并给出正确结果。"
    if status == "DISPROVED":
        ev = result["evidence"]
        if ev.get("status") == "INDEX_ERROR":
            return "已重放下标越界", explain(result)
        text = f"输入   {', '.join(map(str, ev['inputs']))}\n实际答案   {ev['actual']}"
        if ev.get("expected") is not None:
            text += f"\n正确答案   {ev['expected']}"
        return "找到错误，已实际运行确认", text + "\n\n请先核对题意，再检查这组输入下每轮的变量变化。"
    if status == "UNKNOWN":
        reason = "时间用完了。" if result.get("timeout") else "暂时没有找到完整证明或可重放的错误。"
        return "暂时无法判断", reason + "这不代表解答有错。请查看详情。"
    return "无法完成检查", result.get("reason", "请检查输入格式和题目要求。")


class Window:
    def __init__(self, root):
        self.root = root
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.ready = None
        root.title("Proof Forge  ·  证明工坊")
        root.geometry("1040x700")
        root.minsize(850, 620)
        root.configure(bg="#f0f4f8")
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", font=("Microsoft YaHei UI", 10), background="#f0f4f8",
                        foreground="#18344a")
        style.configure("TButton", padding=7)
        style.configure("Go.TButton", background="#136958", foreground="white")
        style.map("Go.TButton", background=[("disabled", "#8598a3"), ("active", "#115044")])
        head = ttk.Frame(root, padding=(20, 14))
        head.pack(fill="x")
        ttk.Label(head, text="Proof Forge   /   证明工坊", font=("Microsoft YaHei UI", 16, "bold")).pack(side="left")
        self.demo_button = ttk.Button(head, text="载入示例", command=self.demo)
        self.demo_choice = ttk.Combobox(head, state="readonly", width=22,
                                       values=("打家劫舍", "股票 · 查出错误", "打家劫舍 · 变换存储", "求和 · 离线 AI 复核"))
        self.demo_choice.current(0)
        self.demo_button.pack(side="right")
        self.demo_choice.pack(side="right", padx=8)
        body = ttk.Frame(root, padding=(20, 0, 20, 14))
        body.pack(fill="both", expand=True)
        left, right = ttk.Frame(body), ttk.Frame(body)
        for i, pane in enumerate((left, right)):
            body.columnconfigure(i, weight=1, uniform="panes")
            pane.grid(row=0, column=i, sticky="nsew", padx=(0, 12) if not i else (12, 0))
        body.rowconfigure(0, weight=1)

        def label(parent, text):
            ttk.Label(parent, text=text).pack(anchor="w", pady=(6, 4))

        def editor(parent, lines, code=False):
            widget = ScrolledText(parent, width=30, height=lines, relief="flat", padx=10, pady=8,
                                  wrap="word", undo=True, foreground="#17344b",
                                  font=("Consolas", 11) if code else ("Microsoft YaHei UI", 10))
            widget.pack(fill="both", expand=True)
            return widget

        label(left, "1   粘贴题面")
        self.problem = editor(left, 4)
        bar = ttk.Frame(left)
        bar.pack(fill="x", pady=5)
        ttk.Label(bar, text="2   粘贴一个 Python 函数").pack(side="left")
        self.open_button = ttk.Button(bar, text="选择 .py 文件", command=self.open_file)
        self.open_button.pack(side="right")
        self.source = editor(left, 9, True)
        label(left, "补充一组正确答案（可选）   例如 [2,7,9,3,1]=12")
        self.example = ttk.Entry(left)
        self.example.pack(fill="x")
        label(left, "AI 仅发送题面给 DeepSeek，可能计费。请勿在题面粘贴隐私。")
        self.ai = ttk.Button(left, text="用 AI 理解题面", style="Go.TButton",
                             command=lambda: self.start(True))
        self.ai.pack(fill="x")
        label(right, "也可离线选目标，K 和 V 请换成数字")
        row = ttk.Frame(right)
        row.pack(fill="x")
        self.goal = ttk.Combobox(row, values=MENU, width=20)
        self.goal.pack(side="left", expand=True, fill="x")
        self.offline = ttk.Button(row, text="离线预览", command=lambda: self.start(False))
        self.offline.pack(side="right")
        label(right, "3   核对规则和例子，再确认验证")
        self.status = tk.Label(right, text="等待预览", font=("Microsoft YaHei UI", 12, "bold"),
                               bg="#dce9f5", fg="#204b73", anchor="w", padx=12, pady=8)
        self.status.pack(fill="x")
        self.progress = ttk.Progressbar(right, mode="indeterminate", length=120)
        self.progress.pack(fill="x")
        self.report = editor(right, 8)
        tools = ttk.Frame(right)
        tools.pack(fill="x", pady=(6, 0))
        self.detail = ttk.Button(tools, text="证明详情", command=self.toggle, state="disabled")
        self.detail.pack(side="left")
        self.copy = ttk.Button(tools, text="复制内容", command=self.copy_text)
        self.copy.pack(side="right")
        self.assist = ttk.Button(tools, text="尝试 AI 线索", state="disabled", command=self.ask_ai)
        self.assist.pack(side="right", padx=6)
        self.show("首次使用可以点击右上角的示例。\n\n请核对输入范围和边界答案。AI 可能误读或漏掉条件，若理解有误，请补充题面重新生成，或离线选择规则。")
        self.confirm = ttk.Button(right, text="题意正确，开始验证", state="disabled",
                                  style="Go.TButton", command=self.check)
        self.confirm.pack(fill="x", pady=(12, 0))
        self.controls = [self.ai, self.offline, self.demo_button, self.open_button]
        self.cached_demo = None
        self.last = None
        root.after(180, self.watch)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def badge(self, title, tone="info"):
        colors = {"ok": ("#dbf3e7", "#135e46"), "error": ("#ffe3dc", "#952e21"),
                  "info": ("#dce9f5", "#204b73"), "wait": ("#fff1d5", "#805409")}
        bg, fg = colors[tone]
        self.status.configure(text=title, bg=bg, fg=fg)

    def watch(self):
        if self.ready and self.ai.instate(["!disabled"]) and self.fields() != self.ready[0]:
            self.ready = None
            for button in (self.confirm, self.assist, self.detail):
                button.configure(state="disabled")
            self.badge("输入已修改，请重新预览", "wait")
            self.show("修改后的内容还未确认。请点击离线预览或用 AI 理解题面。")
        self.root.after(180, self.watch)

    def copy_text(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.report.get("1.0", "end-1c"))

    def toggle(self):
        self.expanded = not self.expanded
        self.show(explain(self.last) if self.expanded else self.brief)
        self.detail.configure(text="返回摘要" if self.expanded else "证明详情")

    def ask_ai(self):
        if self.fields() == self.cached_demo:
            self.check("cached")
            return
        if messagebox.askyesno("发送解答给 DeepSeek？",
                               "本次会发送解答和确认的目标，可能计费。请先移除隐私内容。继续吗？"):
            self.check(True)

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

    def fields(self):
        return (self.problem.get("1.0", "end-1c"), self.source.get("1.0", "end-1c"),
                self.goal.get(), self.example.get())

    def show(self, text):
        self.report.configure(state="normal")
        self.report.delete("1.0", "end")
        self.report.insert("1.0", text)
        self.report.configure(state="disabled")

    def open_file(self):
        path = filedialog.askopenfilename(filetypes=[("Python", "*.py")])
        if path:
            try:
                text = Path(path).read_text(encoding="utf-8-sig")
            except (OSError, ValueError) as exc:
                self.confirm.configure(state="disabled")
                self.show(str(exc))
                return
            self.source.delete("1.0", "end")
            self.source.insert("1.0", text)

    def demo(self):
        self.problem.delete("1.0", "end")
        self.problem.insert("1.0", "一排房屋，不能拿相邻两家的钱，也可以不拿，最多能拿多少？")
        self.source.delete("1.0", "end")
        self.source.insert("1.0", (Path(__file__).resolve().parents[1] / "examples/rob.py").read_text())
        self.example.delete(0, "end")
        self.example.insert(0, "[2,7,9,3,1]=12")
        self.goal.set("至少跳过1项的最大总和")
        if self.demo_choice.current() == 1:
            self.problem.delete("1.0", "end")
            self.problem.insert("1.0", "先买后卖，最多交易一次，可以不交易，求最大收益。")
            self.source.delete("1.0", "end")
            self.source.insert("1.0", (Path(__file__).resolve().parents[1] / "examples/profit_bug.py").read_text())
            self.example.delete(0, "end")
            self.goal.set("一次买卖股票的最大利润")
        elif self.demo_choice.current() == 2:
            self.source.delete("1.0", "end")
            self.source.insert("1.0", "def earn(xs):\n    a,b = 5,5\n    for x in xs:\n"
                               "        a,b = b,max(b,a+2*x)\n    return (b-5)//2")
        elif self.demo_choice.current() == 3:
            self.problem.delete("1.0", "end")
            self.problem.insert("1.0", "求列表总和，空列表返回 0。先验证，再复核已保存的 AI 线索。")
            self.source.delete("1.0", "end")
            path = Path(__file__).resolve().parents[1] / "examples/discrete_sum.py"
            self.source.insert("1.0", path.read_text())
            self.example.delete(0, "end")
            self.goal.set("求和")
            self.cached_demo = self.fields()
        self.start(False)

    def start(self, online):
        fields = self.fields()
        self.run(fields, prepare, fields, online)

    def check(self, assist=False):
        fields, spec, text = self.ready
        if fields != self.fields():
            self.confirm.configure(state="disabled")
            self.show("内容已修改，请重新生成预览后确认。")
            return
        self.run(fields, verify, fields[1], spec, assist)

    def run(self, fields, action, *args):
        self.badge("正在检查…" if action is verify else "正在生成预览…")
        self.progress.start(12)
        if action is prepare:
            self.ready = None
        for button in [*self.controls, self.confirm, self.assist, self.detail]:
            button.configure(state="disabled")
        self.show("正在尝试 AI 线索…" if action is verify and args[-1] else
                  "正在本机验证…" if action is verify else "正在整理题意和样例…")
        future = self.pool.submit(action, *args)

        def finish():
            if not future.done():
                self.root.after(80, finish)
                return
            self.progress.stop()
            for button in self.controls:
                button.configure(state="normal")
            if self.fields() != fields:
                self.badge("请重新预览", "wait")
                self.show("输入已变化，已丢弃旧结果。请重新预览。")
                return
            try:
                result = future.result()
                if action is verify:
                    self.last, self.expanded = result, False
                    title, text = summary(result)
                    tone = {"PROVED": "ok", "UNKNOWN": "wait"}.get(result["status"], "error")
                    self.badge(title, tone)
                    self.brief = text + "\n\n" + self.ready[2].splitlines()[0] + f"\n用时 {result['elapsed_ms']} 毫秒"
                    if args[-1] == "cached":
                        self.brief += "\n已用本机保存的模型建议重新检查，没有联网。"
                    self.show(self.brief)
                    self.detail.configure(text="证明详情", state="normal")
                    if result["status"] == "UNKNOWN" and not args[-1] and not self.ready[1].startswith("[frequency]"):
                        label = "离线复核 AI 线索" if fields == self.cached_demo else "尝试 AI 线索"
                        self.assist.configure(text=label, state="normal")
                else:
                    spec, text = result
                    self.badge("请核对下面的条件与答案", "wait")
                    self.ready = fields, spec, text
                    self.show(text + "\n\n请确认所有条件，特别是题面中未展示的限制。")
                    self.confirm.configure(state="normal")
            except (ValueError, SyntaxError, OSError, RecursionError) as exc:
                self.badge("请检查输入", "error")
                self.show("未完成，请核对输入\n\n" + str(exc))
        finish()


def main():
    root = tk.Tk()
    Window(root)
    root.mainloop()
    return 0
