"""MagaPL: a human-like programming language with its own terminal.
Run with:  python magapl.py
"""
import ast
import operator
import random
import re
import tkinter as tk
from collections import ChainMap
from tkinter import filedialog

# (name in menu, example, meaning)
COMMANDS = [
    ("say", 'say "Hello world"', "Show something"),
    ("remember", "remember 10 as age", "Save a value"),
    ("set", "set age to age plus 1", "Change a value"),
    ("ask", 'ask "Your name?" and remember name', "Get input"),
    ("add", "add 5 to age", "Increase a number"),
    ("subtract", "subtract 2 from age", "Decrease a number"),
    ("multiply", "multiply age by 2", "Multiply a number"),
    ("divide", "divide age by 2", "Divide a number"),
    ("if", 'if 5 is greater than 3 then\n  say "yes"\notherwise\n  say "no"\nend', "Make a decision"),
    ("repeat", 'repeat 3 times\n  say "hi"\nend', "Repeat"),
    ("while", "remember 1 as n\nwhile n is at most 5\n  say n\n  add 1 to n\nend", "Loop while true"),
    ("make list", "make list fruits", "Create an empty list"),
    ("put", 'put "apple" into fruits', "Add to a list"),
    ("for each", "for each fruit in fruits\n  say fruit\nend", "Go through a list"),
    ("define", 'define greet with person\n  say "Hi " joined with person\nend', "Create an action"),
    ("do", 'do greet with "Sam"', "Run an action"),
    ("give back", "define double with x\n  give back x times 2\nend\ndo double with 4 and remember result", "Return a value"),
    ("wait", "wait 2 seconds", "Pause"),
    ("note", "note this line is ignored", "Comment"),
    ("clear", "clear", "Clear the screen"),
    ("stop", "stop", "Stop the program"),
]

WORDS = """EXPRESSION WORDS
plus, minus, times, divided by, mod
is, is not, is greater than, is less than, is at least, is at most
and, or, not, true, false
joined with            "Age: " joined with age
length of fruits
item 1 of fruits
random number from 1 to 10"""

PHRASES = sorted({
    "is greater than": ">", "is less than": "<", "is at least": ">=",
    "is at most": "<=", "is not": "!=", "is equal to": "==", "is": "==",
    "divided by": "/", "joined with": "|", "plus": "+", "minus": "-",
    "times": "*", "mod": "%", "and": "and", "or": "or", "not": "not",
    "true": "True", "yes": "True", "false": "False", "no": "False",
}.items(), key=lambda p: -len(p[0].split()))

MATH = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Mod: operator.mod}
COMPARE = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
           ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge}
OPENERS = ("if", "repeat", "while", "for", "define")


class MagaError(Exception):
    pass


class GiveBack(Exception):
    def __init__(self, value):
        self.value = value


class StopProgram(Exception):
    pass


def show(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, list):
        return ", ".join(show(v) for v in value)
    return str(value)


def translate(text):
    """Turn a human expression into a safe internal expression."""
    t = re.findall(r'"[^"]*"|\d+\.\d+|\d+|\w+|<=|>=|==|!=|\S', text)
    low = [x.lower() for x in t]

    def atom(x):
        if x[0] == '"':
            return repr(x[1:-1])
        return x if x[0].isdigit() else "v_" + x

    out, i = [], 0
    while i < len(t):
        if low[i:i + 2] == ["length", "of"] and i + 2 < len(t):
            out.append(f"len_({atom(t[i + 2])})")
            i += 3
        elif low[i:i + 3] == ["random", "number", "from"] and i + 5 < len(t):
            out.append(f"rnd_({atom(t[i + 3])},{atom(t[i + 5])})")
            i += 6
        elif low[i] == "item" and i + 3 < len(t) and low[i + 2] == "of":
            out.append(f"item_({atom(t[i + 1])},{atom(t[i + 3])})")
            i += 4
        else:
            for phrase, symbol in PHRASES:
                words = phrase.split()
                if low[i:i + len(words)] == words:
                    out.append(symbol)
                    i += len(words)
                    break
            else:
                x = t[i]
                out.append(atom(x) if x[0] == '"' or x[0].isalnum() or x[0] == "_" else x)
                i += 1
    return " ".join(out)


def evaluate(text, env):
    def walk(n):
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.Name):
            name = n.id[2:]
            if name not in env:
                raise MagaError(f"I don't know what '{name}' is yet.")
            return env[name]
        if isinstance(n, ast.Tuple):
            return [walk(e) for e in n.elts]
        if isinstance(n, ast.UnaryOp):
            v = walk(n.operand)
            return (not v) if isinstance(n.op, ast.Not) else -v
        if isinstance(n, ast.BoolOp):
            values = [walk(v) for v in n.values]
            return all(values) if isinstance(n.op, ast.And) else any(values)
        if isinstance(n, ast.BinOp):
            a, b = walk(n.left), walk(n.right)
            if isinstance(n.op, ast.BitOr):
                return show(a) + show(b)
            if not all(isinstance(v, (int, float)) for v in (a, b)):
                raise MagaError("Math needs numbers. Use 'joined with' for text.")
            return MATH[type(n.op)](a, b)
        if isinstance(n, ast.Compare) and len(n.ops) == 1:
            return COMPARE[type(n.ops[0])](walk(n.left), walk(n.comparators[0]))
        if isinstance(n, ast.Call):
            args = [walk(a) for a in n.args]
            if n.func.id == "len_":
                return len(args[0])
            if n.func.id == "rnd_":
                return random.randint(int(args[0]), int(args[1]))
            if n.func.id == "item_":
                index = int(args[0])
                if not 1 <= index <= len(args[1]):
                    raise MagaError("That item number is not in the list.")
                return args[1][index - 1]
        raise MagaError(f"I don't understand: {text}")

    try:
        tree = ast.parse(translate(text), mode="eval")
    except SyntaxError:
        raise MagaError(f"I don't understand: {text}")
    return walk(tree.body)


def parse(lines):
    """Turn lines into a tree of (line, body, otherwise_body)."""
    root, stack = [], []
    current = root
    for raw in lines:
        line = raw.strip()
        if not line or line.lower().startswith("note "):
            continue
        low = line.lower()
        if low == "end":
            if not stack:
                raise MagaError("There is an extra 'end'.")
            current = stack.pop()[0]
        elif low == "otherwise":
            if not stack or not stack[-1][1][0].lower().startswith("if "):
                raise MagaError("'otherwise' needs an 'if' before it.")
            current = stack[-1][1][2]
        else:
            node = (line, [], [])
            current.append(node)
            if low.split()[0] in OPENERS:
                stack.append((current, node))
                current = node[1]
    if stack:
        raise MagaError("A block is missing its 'end'.")
    return root


class Interpreter:
    def __init__(self):
        self.vars, self.actions, self.depth = {}, {}, 0

    def run(self, nodes, env):
        """A generator, so the window never freezes."""
        for line, body, other in nodes:
            yield ("tick", None)

            def match(pattern):
                return re.fullmatch(pattern, line, re.IGNORECASE)

            def value(text):
                return evaluate(text, env)

            def lookup(name):
                return value(name)

            if m := match(r"say (.+)"):
                yield ("say", show(value(m[1])))
            elif m := match(r"remember (.+) as (\w+)"):
                env[m[2]] = value(m[1])
            elif m := match(r"set (\w+) to (.+)"):
                env[m[1]] = value(m[2])
            elif m := match(r"ask (.+) and remember (\w+)"):
                answer = yield ("ask", show(value(m[1])))
                if re.fullmatch(r"-?\d+(\.\d+)?", answer):
                    answer = float(answer) if "." in answer else int(answer)
                env[m[2]] = answer
            elif m := (match(r"(add) (.+) to (\w+)") or match(r"(subtract) (.+) from (\w+)")):
                sign = "+" if m[1].lower() == "add" else "-"
                env[m[3]] = evaluate(f"{m[3]} {sign} ({m[2]})", env)
            elif m := match(r"(multiply|divide) (\w+) by (.+)"):
                sign = "*" if m[1].lower() == "multiply" else "/"
                env[m[2]] = evaluate(f"{m[2]} {sign} ({m[3]})", env)
            elif m := match(r"if (.+?)( then)?"):
                yield from self.run(body if value(m[1]) else other, env)
            elif m := match(r"repeat (.+) times"):
                for _ in range(int(value(m[1]))):
                    yield ("tick", None)
                    yield from self.run(body, env)
            elif m := match(r"while (.+)"):
                while value(m[1]):
                    yield ("tick", None)
                    yield from self.run(body, env)
            elif m := match(r"make list (\w+)"):
                env[m[1]] = []
            elif m := match(r"put (.+) into (\w+)"):
                target = lookup(m[2])
                if not isinstance(target, list):
                    raise MagaError(f"'{m[2]}' is not a list.")
                target.append(value(m[1]))
            elif m := match(r"for each (\w+) in (\w+)"):
                for thing in list(lookup(m[2])):
                    env[m[1]] = thing
                    yield from self.run(body, env)
            elif m := match(r"define (\w+)(?: with (.+))?"):
                params = [p.strip() for p in m[2].split(",")] if m[2] else []
                self.actions[m[1]] = (params, body)
            elif m := match(r"do (\w+)(?: with (.+?))?(?: and remember (\w+))?"):
                if m[1] not in self.actions:
                    raise MagaError(f"I don't know the action '{m[1]}'.")
                params, action = self.actions[m[1]]
                args = value(f"({m[2]},)") if m[2] else []
                if len(args) != len(params):
                    raise MagaError(f"'{m[1]}' needs {len(params)} value(s).")
                if self.depth >= 50:
                    raise MagaError("Too many actions inside each other.")
                self.depth += 1
                result = ""
                try:
                    local = ChainMap(dict(zip(params, args)), self.vars)
                    yield from self.run(action, local)
                except GiveBack as back:
                    result = back.value
                finally:
                    self.depth -= 1
                if m[3]:
                    env[m[3]] = result
            elif m := match(r"give back (.+)"):
                raise GiveBack(value(m[1]))
            elif m := match(r"wait (.+?) seconds?"):
                yield ("wait", float(value(m[1])))
            elif line.lower() == "clear":
                yield ("clear", None)
            elif line.lower() == "stop":
                raise StopProgram()
            else:
                raise MagaError(f"I don't know this command: {line}")


class Terminal:
    BG, FG = "#101418", "#d7e0ea"

    def __init__(self, root):
        self.root = root
        root.title("MagaPL Terminal")
        root.geometry("800x520")
        root.configure(bg=self.BG)
        self.interp = Interpreter()
        self.program, self.job, self.asking, self.buffer = None, None, False, []
        self.history, self.position = [], 0

        top = tk.Frame(root, bg="#1c232b")
        top.pack(fill="x")
        tk.Label(top, text="MagaPL", bg="#1c232b", fg="#6ee7b7",
                 font=("Consolas", 14, "bold")).pack(side="left", padx=10, pady=6)
        dots = tk.Menubutton(top, text="⋮", bg="#1c232b", fg="white",
                             font=("Arial", 18, "bold"), relief="flat")
        dots.pack(side="right", padx=8)
        menu = tk.Menu(dots, tearoff=0)
        dots["menu"] = menu
        menu.add_command(label="Show all commands", command=self.help)
        commands = tk.Menu(menu, tearoff=0)
        for name, example, meaning in COMMANDS:
            commands.add_command(label=f"{name}  -  {meaning}",
                                 command=lambda e=example: self.write(f"\nExample:\n{e}\n", "info"))
        menu.add_cascade(label="Command examples", menu=commands)
        menu.add_separator()
        menu.add_command(label="Run a .maga file...", command=self.open_file)
        menu.add_command(label="Stop program", command=self.stop)
        menu.add_command(label="Clear screen", command=self.clear)

        bottom = tk.Frame(root, bg=self.BG)
        bottom.pack(side="bottom", fill="x", padx=8, pady=8)
        self.prompt = tk.Label(bottom, text="maga>", bg=self.BG, fg="#6ee7b7", font=("Consolas", 12))
        self.prompt.pack(side="left")
        self.entry = tk.Entry(bottom, bg=self.BG, fg=self.FG, insertbackground="white",
                              relief="flat", font=("Consolas", 12))
        self.entry.pack(side="left", fill="x", expand=True, padx=6)

        self.screen = tk.Text(root, bg=self.BG, fg=self.FG, relief="flat",
                              font=("Consolas", 12), wrap="word", state="disabled")
        self.screen.pack(fill="both", expand=True, padx=8)
        self.screen.tag_config("error", foreground="#ff7b7b")
        self.screen.tag_config("info", foreground="#7cc4ff")

        self.entry.bind("<Return>", self.enter)
        self.entry.bind("<Up>", lambda e: self.browse(-1))
        self.entry.bind("<Down>", lambda e: self.browse(1))
        root.bind("<Control-c>", lambda e: self.stop())
        self.entry.focus()
        self.write('Welcome to MagaPL. Try: say "Hello"   (click ⋮ for commands)\n', "info")

    def write(self, text, tag=None):
        self.screen.config(state="normal")
        self.screen.insert("end", text + "\n", tag)
        self.screen.config(state="disabled")
        self.screen.see("end")

    def clear(self):
        self.screen.config(state="normal")
        self.screen.delete("1.0", "end")
        self.screen.config(state="disabled")

    def help(self):
        self.write("\nALL MAGAPL COMMANDS", "info")
        for name, example, meaning in COMMANDS:
            first = example.split("\n")[0]
            self.write(f"{name:<11}{meaning:<22}{first}", "info")
        self.write("Blocks (if, repeat, while, for each, define) finish with: end\n\n" + WORDS, "info")

    def browse(self, step):
        if self.history:
            self.position = max(0, min(len(self.history), self.position + step))
            self.entry.delete(0, "end")
            if self.position < len(self.history):
                self.entry.insert(0, self.history[self.position])
        return "break"

    def enter(self, event=None):
        line = self.entry.get().strip()
        self.entry.delete(0, "end")
        if self.asking:
            self.write("> " + line)
            self.asking = False
            self.prompt.config(text="maga>")
            self.step(line)
            return
        if self.program:
            if line.lower() == "stop":
                self.stop()
            return
        if not line:
            return
        self.history.append(line)
        self.position = len(self.history)
        self.write(("...   " if self.buffer else "maga> ") + line)
        if not self.buffer and line.lower() == "help":
            self.help()
            return
        self.buffer.append(line)
        words = [l.lower().split()[0] for l in self.buffer if l.strip()]
        if sum(w in OPENERS for w in words) > sum(w == "end" for w in words):
            self.prompt.config(text="...")
            return
        lines, self.buffer = self.buffer, []
        self.prompt.config(text="maga>")
        self.start(lines)

    def start(self, lines):
        try:
            tree = parse(lines)
        except MagaError as error:
            self.write(str(error), "error")
            return
        self.program = self.interp.run(tree, self.interp.vars)
        self.step(None)

    def step(self, answer):
        self.job = None
        try:
            for _ in range(200):
                kind, data = self.program.send(answer)
                answer = None
                if kind == "say":
                    self.write(data)
                elif kind == "clear":
                    self.clear()
                elif kind == "ask":
                    self.write(data, "info")
                    self.asking = True
                    self.prompt.config(text="answer>")
                    return
                elif kind == "wait":
                    self.job = self.root.after(int(max(data, 0) * 1000), self.step, None)
                    return
            self.job = self.root.after(1, self.step, None)
        except (StopIteration, StopProgram):
            self.program = None
        except GiveBack:
            self.program = None
            self.write("'give back' only works inside an action.", "error")
        except Exception as error:
            self.program = None
            self.write(f"Oops: {error}", "error")

    def stop(self):
        if self.job:
            self.root.after_cancel(self.job)
        if self.program or self.buffer:
            self.write("Stopped.", "info")
        self.program, self.job, self.asking, self.buffer = None, None, False, []
        self.interp.depth = 0
        self.prompt.config(text="maga>")

    def open_file(self):
        path = filedialog.askopenfilename(filetypes=[("MagaPL", "*.maga"), ("All files", "*.*")])
        if not path:
            return
        self.stop()
        try:
            with open(path, encoding="utf-8") as file:
                self.start(file.read().splitlines())
        except (OSError, UnicodeError) as error:
            self.write(f"Could not open the file: {error}", "error")


if __name__ == "__main__":
    window = tk.Tk()
    Terminal(window)
    window.mainloop()
