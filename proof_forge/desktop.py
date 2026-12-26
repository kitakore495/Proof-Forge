"""Local workflow. Only the problem field is sent when the AI button is used."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk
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


def verify(source, spec):
    result = bounded(dict(source=source, spec=spec, bound=None, budget_ms=15000,
                          deepseek=False, candidates=None))
    title = {"PROVED": "已证明所有符合上述条件的输入都能得到正确答案。",
             "DISPROVED": "找到了能让解答出错的输入，已实际运行确认。",
             "UNKNOWN": "暂时无法下结论，不能据此判断解答有错。"}
    return title.get(result["status"], "未能完成检查，请核对输入。") + "\n\n" + explain(result)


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
        self.demo_button = ttk.Button(head, text="试一试打家劫舍", command=self.demo)
        self.demo_button.pack(side="right")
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
        self.report = editor(right, 12)
        self.show("首次使用可以点击右上角的示例。\n\n请核对输入范围和边界答案。AI 可能误读或漏掉条件，若理解有误，请补充题面重新生成，或离线选择规则。")
        self.confirm = ttk.Button(right, text="题意正确，开始验证", state="disabled",
                                  style="Go.TButton", command=self.check)
        self.confirm.pack(fill="x", pady=(12, 0))
        self.controls = [self.ai, self.offline, self.demo_button, self.open_button]
        root.protocol("WM_DELETE_WINDOW", self.close)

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
        self.start(False)

    def start(self, online):
        fields = self.fields()
        self.run(fields, prepare, fields, online)

    def check(self):
        fields, spec, text = self.ready
        if fields != self.fields():
            self.confirm.configure(state="disabled")
            self.show("内容已修改，请重新生成预览后确认。")
            return
        self.run(fields, verify, fields[1], spec)

    def run(self, fields, action, *args):
        for button in [*self.controls, self.confirm]:
            button.configure(state="disabled")
        self.show("正在本机验证…" if action is verify else "正在整理题意和样例…")
        future = self.pool.submit(action, *args)

        def finish():
            if not future.done():
                self.root.after(80, finish)
                return
            for button in self.controls:
                button.configure(state="normal")
            if self.fields() != fields:
                self.show("输入已变化，已丢弃旧结果。请重新预览。")
                return
            try:
                result = future.result()
                if action is verify:
                    self.show(result + "\n\n已确认的要求\n" + self.ready[2])
                else:
                    spec, text = result
                    self.ready = fields, spec, text
                    self.show(text + "\n\n请确认所有条件，特别是题面中未展示的限制。")
                    self.confirm.configure(state="normal")
            except (ValueError, SyntaxError, OSError, RecursionError) as exc:
                self.show("未完成，请核对输入\n\n" + str(exc))
        finish()


def main():
    root = tk.Tk()
    Window(root)
    root.mainloop()
    return 0
