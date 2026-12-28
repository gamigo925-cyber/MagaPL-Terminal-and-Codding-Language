"""MagaPL: a human-like programming language with its own terminal.
Run with:  python magapl.py
"""
import ast
import math
import operator
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import webbrowser
import tkinter as tk
from collections import ChainMap
from tkinter import filedialog, messagebox
from xml.sax.saxutils import escape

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
    ("when", 'remember 0 as score\nwhen score is at least 10\n  say "You win"\nend', "React later"),
    ("count", "count from 1 to 10", "Count numbers or a list"),
    ("button", 'button "Hello"\nwhen button "Hello" is clicked\n  say "Hi!"\nend', "Make a button"),
    ("connect", 'connect to wifi "HomeNet" with password "secret123"', "Join a wifi"),
    ("create", 'create wifi network "MagaNet" with password "secret123"', "Start a hotspot"),
    ("open", 'open "https://python.org"', "Open site, file, app"),
    ("note", "note this line is ignored", "Comment"),
    ("try", 'try\n  say 10 divided by 0\notherwise\n  say "That failed: " joined with error\nend', "Handle errors safely"),
    ("match", 'match fruit\n  case "apple"\n    say "crunchy"\n  end\n  case otherwise\n    say "not sure"\n  end\nend', "Choose between many cases"),
    ("stop repeating", "stop repeating", "Break out of a loop"),
    ("skip to next", "skip to next", "Continue a loop"),
    ("read file", 'read file "notes.txt" into content', "Read a text file"),
    ("write file", 'write "hello" into file "notes.txt"', "Write a text file"),
    ("use file", 'use file "helpers.maga"', "Import another MagaPL file"),
    ("math words", "remember square root of 9 as root", "round, square root, power, absolute"),
    ("text words", 'remember uppercase of "hi" as shout', "uppercase, lowercase, split, contains"),
    ("kind of", "say kind of 5", "Find out a value's type"),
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
random number from 1 to 10
round of 4.7, square root of 9, power of 2 and 10, absolute of x
uppercase of name, lowercase of name
split "a,b,c" by ","
fruits contains "apple"
kind of x               tells you: number, text, list, or yes/no"""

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
OPENERS = ("if", "repeat", "while", "for", "define", "when", "try", "match", "case")


class MagaError(Exception):
    pass


class BreakLoop(Exception):
    pass


class ContinueLoop(Exception):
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

    def one(idx):
        """Read one operand starting at idx, allowing a leading minus sign."""
        if t[idx] == "-" and idx + 1 < len(t) and (t[idx + 1][0].isdigit() or t[idx + 1][0].isalpha()):
            return f"(-{atom(t[idx + 1])})", 2
        return atom(t[idx]), 1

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
        elif low[i:i + 3] == ["square", "root", "of"] and i + 3 < len(t):
            arg, w = one(i + 3)
            out.append(f"sqrt_({arg})")
            i += 3 + w
        elif low[i:i + 2] == ["round", "of"] and i + 2 < len(t):
            arg, w = one(i + 2)
            out.append(f"round_({arg})")
            i += 2 + w
        elif low[i:i + 2] == ["absolute", "of"] and i + 2 < len(t):
            arg, w = one(i + 2)
            out.append(f"abs_({arg})")
            i += 2 + w
        elif low[i:i + 2] == ["power", "of"] and i + 4 < len(t) and low[i + 3] == "and":
            a, wa = one(i + 2)
            b, wb = one(i + 2 + wa + 1)
            out.append(f"pow_({a},{b})")
            i += 2 + wa + 1 + wb
        elif low[i:i + 2] == ["uppercase", "of"] and i + 2 < len(t):
            arg, w = one(i + 2)
            out.append(f"upper_({arg})")
            i += 2 + w
        elif low[i:i + 2] == ["lowercase", "of"] and i + 2 < len(t):
            arg, w = one(i + 2)
            out.append(f"lower_({arg})")
            i += 2 + w
        elif low[i:i + 2] == ["kind", "of"] and i + 2 < len(t):
            arg, w = one(i + 2)
            out.append(f"kind_({arg})")
            i += 2 + w
        elif low[i] == "split" and i + 3 < len(t) and low[i + 2] == "by":
            out.append(f"split_({atom(t[i + 1])},{atom(t[i + 3])})")
            i += 4
        elif i + 2 < len(t) and low[i + 1] == "contains":
            out.append(f"contains_({atom(t[i])},{atom(t[i + 2])})")
            i += 3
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
            if n.func.id == "sqrt_":
                if args[0] < 0:
                    raise MagaError("Can't take the square root of a negative number.")
                return math.sqrt(args[0])
            if n.func.id == "round_":
                return round(args[0])
            if n.func.id == "abs_":
                return abs(args[0])
            if n.func.id == "pow_":
                return args[0] ** args[1]
            if n.func.id == "upper_":
                return show(args[0]).upper()
            if n.func.id == "lower_":
                return show(args[0]).lower()
            if n.func.id == "split_":
                return show(args[0]).split(show(args[1]))
            if n.func.id == "contains_":
                return show(args[1]) in args[0] if isinstance(args[0], (list, str)) else False
            if n.func.id == "kind_":
                v = args[0]
                if isinstance(v, bool):
                    return "yes/no"
                if isinstance(v, (int, float)):
                    return "number"
                if isinstance(v, list):
                    return "list"
                return "text"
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
            opener = stack[-1][1][0].lower() if stack else ""
            if not stack or not (opener.startswith("if ") or opener == "try"):
                raise MagaError("'otherwise' needs an 'if' or 'try' before it.")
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


def system(*args):
    try:
        done = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise MagaError(f"Could not run {args[0]}: {error}")
    if done.returncode:
        raise MagaError((done.stderr or done.stdout).strip())


def connect_wifi(name, password):
    if sys.platform == "win32":
        if password:
            xml = f"""<?xml version="1.0"?>
<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">
<name>{escape(name)}</name><SSIDConfig><SSID><name>{escape(name)}</name></SSID></SSIDConfig>
<connectionType>ESS</connectionType><connectionMode>manual</connectionMode><MSM><security>
<authEncryption><authentication>WPA2PSK</authentication><encryption>AES</encryption><useOneX>false</useOneX></authEncryption>
<sharedKey><keyType>passPhrase</keyType><protected>false</protected><keyMaterial>{escape(password)}</keyMaterial></sharedKey>
</security></MSM></WLANProfile>"""
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, "wifi.xml")
                with open(path, "w", encoding="utf-8") as file:
                    file.write(xml)
                system("netsh", "wlan", "add", "profile", f"filename={path}")
        system("netsh", "wlan", "connect", f"name={name}")
    elif sys.platform == "darwin":
        system("networksetup", "-setairportnetwork", "en0", name, *([password] if password else []))
    else:
        system("nmcli", "device", "wifi", "connect", name, *(["password", password] if password else []))


def create_wifi(name, password):
    if len(password) < 8:
        raise MagaError("The wifi password needs at least 8 characters.")
    if sys.platform == "win32":
        system("netsh", "wlan", "set", "hostednetwork", "mode=allow", f"ssid={name}", f"key={password}")
        system("netsh", "wlan", "start", "hostednetwork")
    elif sys.platform == "darwin":
        raise MagaError("On a Mac, use System Settings > General > Sharing > Internet Sharing.")
    else:
        system("nmcli", "device", "wifi", "hotspot", "ssid", name, "password", password)


def open_thing(target):
    if target.startswith(("http://", "https://", "www.")):
        webbrowser.open(target if "://" in target else "https://" + target)
    elif os.path.exists(target):
        if sys.platform == "win32":
            os.startfile(target)
        else:
            system("open" if sys.platform == "darwin" else "xdg-open", target)
    elif shutil.which(target):
        subprocess.Popen([shutil.which(target)])
    else:
        raise MagaError(f"I can't find '{target}'.")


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
                    try:
                        yield from self.run(body, env)
                    except ContinueLoop:
                        pass
                    except BreakLoop:
                        break
            elif m := match(r"while (.+)"):
                while value(m[1]):
                    yield ("tick", None)
                    try:
                        yield from self.run(body, env)
                    except ContinueLoop:
                        pass
                    except BreakLoop:
                        break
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
                    try:
                        yield from self.run(body, env)
                    except ContinueLoop:
                        pass
                    except BreakLoop:
                        break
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
            elif line.lower() == "try":
                try:
                    yield from self.run(body, env)
                except (StopProgram, GiveBack, BreakLoop, ContinueLoop):
                    raise
                except Exception as error:
                    env["error"] = str(error)
                    yield from self.run(other, env)
            elif m := match(r"match (.+)"):
                target = value(m[1])
                for case_line, case_body, _ in body:
                    cm = re.fullmatch(r"case (.+)", case_line, re.IGNORECASE)
                    if not cm:
                        continue
                    label = cm[1].strip()
                    if label.lower() == "otherwise" or evaluate(label, env) == target:
                        yield from self.run(case_body, env)
                        break
            elif line.lower() == "stop repeating":
                raise BreakLoop()
            elif line.lower() == "skip to next":
                raise ContinueLoop()
            elif m := match(r"read file (.+) into (\w+)"):
                path = show(value(m[1]))
                try:
                    with open(path, encoding="utf-8") as rf:
                        env[m[2]] = rf.read()
                except OSError as error:
                    raise MagaError(f"Could not read the file: {error}")
            elif m := match(r"write (.+) into file (.+)"):
                path = show(value(m[2]))
                try:
                    with open(path, "w", encoding="utf-8") as wf:
                        wf.write(show(value(m[1])))
                except OSError as error:
                    raise MagaError(f"Could not write the file: {error}")
            elif m := match(r"use file (.+)"):
                path = show(value(m[1]))
                try:
                    with open(path, encoding="utf-8") as uf:
                        lines = uf.read().splitlines()
                except OSError as error:
                    raise MagaError(f"Could not open the file: {error}")
                yield from self.run(parse(lines), env)
            elif m := match(r"wait (.+?) seconds?"):
                yield ("wait", float(value(m[1])))
            elif m := match(r"when button (.+?) is clicked"):
                yield ("on_click", (show(value(m[1])), body))
            elif m := match(r"when (.+?)( then)?"):
                yield ("when", (m[1], body))
            elif m := match(r"button (.+)"):
                yield ("button", show(value(m[1])))
            elif m := match(r"count from (.+) to (.+)"):
                first, last = int(value(m[1])), int(value(m[2]))
                step = 1 if last >= first else -1
                for number in range(first, last + step, step):
                    yield ("say", str(number))
            elif m := match(r"count (\w+)"):
                yield ("say", str(len(value(m[1]))))
            elif m := match(r"connect to wifi (.+?)(?: with password (.+))?"):
                yield ("wifi", (show(value(m[1])), show(value(m[2])) if m[2] else ""))
            elif m := match(r"create wifi network (.+) with password (.+)"):
                yield ("hotspot", (show(value(m[1])), show(value(m[2]))))
            elif m := match(r"open (.+)"):
                yield ("open", show(value(m[1])))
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

        self.buttons, self.clicks, self.watchers = {}, {}, []
        self.bar = tk.Frame(root, bg=self.BG)
        self.bar.pack(fill="x", padx=8)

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

    def add_button(self, name):
        if name not in self.buttons:
            self.buttons[name] = tk.Button(self.bar, text=name, command=lambda: self.click(name))
            self.buttons[name].pack(side="left", padx=4, pady=4)

    def click(self, name):
        if self.program:
            self.write("Wait, a program is still running.", "info")
        elif name in self.clicks:
            self.program = self.interp.run(self.clicks[name], self.interp.vars)
            self.step(None)
        else:
            self.write(f'Nothing happens yet. Use: when button "{name}" is clicked', "info")

    def check_watchers(self):
        for watcher in list(self.watchers):
            condition, body = watcher
            try:
                ready = evaluate(condition, self.interp.vars)
            except MagaError:
                continue
            if ready:
                self.watchers.remove(watcher)
                self.program = self.interp.run(body, self.interp.vars)
                self.step(None)
                return

    def clear(self):
        for button in self.buttons.values():
            button.destroy()
        self.buttons, self.clicks, self.watchers = {}, {}, []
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
                elif kind == "button":
                    self.add_button(data)
                elif kind == "on_click":
                    self.add_button(data[0])
                    self.clicks[data[0]] = data[1]
                elif kind == "when":
                    self.watchers.append(data)
                elif kind in ("wifi", "hotspot", "open"):
                    label = {"wifi": "Connect to wifi", "hotspot": "Create wifi network", "open": "Open"}[kind]
                    target = data if kind == "open" else data[0]
                    if not messagebox.askyesno("MagaPL", f"{label}: {target}?"):
                        self.write("Cancelled.", "info")
                        continue
                    if kind == "open":
                        open_thing(data)
                    else:
                        (connect_wifi if kind == "wifi" else create_wifi)(*data)
                    self.write(f"Done: {label} {target}", "info")
                elif kind == "ask":
                    self.write(data, "info")
                    self.asking = True
                    self.prompt.config(text="answer>")
                    return
                elif kind == "wait":
                    self.job = self.root.after(int(max(data, 0) * 1000), self.step, None)
                    return
            self.job = self.root.after(1, self.step, None)
        except StopIteration:
            self.program = None
            self.check_watchers()
        except StopProgram:
            self.program = None
        except (BreakLoop, ContinueLoop):
            self.program = None
            self.write("That only works inside a loop (repeat, while, for each).", "error")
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