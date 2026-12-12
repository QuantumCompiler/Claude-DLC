"""Reference port (hidden from the agents): used only to prove accept_test.py is right."""
import re
from enum import Enum


class MatchType(Enum):
    NONE = 0
    PARTIAL = 1
    FULL = 2


class RegexMatch:
    def __init__(self, type=MatchType.NONE, groups=None):
        self.type, self.groups = type, list(groups or [])

    def __eq__(self, o):
        return self.type == o.type and self.groups == o.groups

    def __repr__(self):
        return f"RegexMatch({self.type.name}, {self.groups})"


def regex_to_reversed_partial_regex(pattern: str) -> str:
    i = 0
    n = len(pattern)

    def process():
        nonlocal i
        alternatives = [[]]
        seq = alternatives[-1]
        while i < n:
            c = pattern[i]
            if c == "[":
                start = i
                i += 1
                while i < n:
                    if pattern[i] == "\\" and i + 1 < n:
                        i += 2
                    elif pattern[i] == "]":
                        break
                    else:
                        i += 1
                if i >= n:
                    raise ValueError("Unmatched '[' in pattern")
                i += 1
                seq.append(pattern[start:i])
            elif c in "*?+":
                if not seq:
                    raise ValueError("Quantifier without preceding element")
                seq[-1] += c
                i += 1
                if c == "*" and i < n and pattern[i] == "?":
                    i += 1
            elif c == "{":
                if not seq:
                    raise ValueError("Repetition without preceding element")
                i += 1
                start = i
                while i < n and pattern[i] != "}":
                    i += 1
                if i >= n:
                    raise ValueError("Unmatched '{' in pattern")
                parts = pattern[start:i].split(",")
                i += 1
                if len(parts) > 2:
                    raise ValueError("Invalid repetition range in pattern")
                lo = int(parts[0]) if parts[0] else 0
                hi = lo if len(parts) == 1 else (int(parts[1]) if parts[1] else None)
                if hi is not None and hi < lo:
                    raise ValueError("Invalid repetition range in pattern")
                part = seq.pop()
                seq.extend([part] * lo)
                if hi is not None:
                    seq.extend([part + "?"] * (hi - lo))
                else:
                    seq.append(part + "*")
            elif c == "(":
                i += 1
                if pattern[i:i + 2] == "?:":
                    i += 2
                sub = process()
                if i >= n or pattern[i] != ")":
                    raise ValueError("Unmatched '(' in pattern")
                i += 1
                seq.append("(?:" + sub + ")")
            elif c == ")":
                break
            elif c == "|":
                i += 1
                alternatives.append([])
                seq = alternatives[-1]
            elif c == "\\" and i + 1 < n:
                seq.append("\\" + pattern[i + 1])
                i += 2
            else:
                seq.append(c)
                i += 1
        res = []
        for parts in alternatives:
            s = "(?:" * (len(parts) - 1)
            rev = parts[::-1]
            s += ")?".join(rev)
            res.append(s)
        return "|".join(res)

    res = process()
    if i != n:
        raise ValueError("Unmatched '(' in pattern")
    return "^(" + res + ")"


class CommonRegex:
    def __init__(self, pattern: str):
        self.pattern = pattern
        self.rx = re.compile(pattern)
        self.rx_reversed_partial = re.compile(regex_to_reversed_partial_regex(pattern))

    def search(self, input: str, pos: int = 0, as_match: bool = False) -> RegexMatch:
        if pos > len(input):
            raise ValueError("Position out of bounds")
        m = (self.rx.fullmatch if as_match else self.rx.search)(input, pos)
        if m:
            groups = []
            for g in range(len(m.groups()) + 1):
                b, e = m.span(g)
                if b == -1:  # unmatched group: std::regex reports position = input end, length 0
                    b = e = len(input)
                groups.append((b, e))
            return RegexMatch(MatchType.FULL, groups)
        rev = input[pos:][::-1]
        rm = self.rx_reversed_partial.match(rev)
        if rm and rm.group(1):
            begin = len(input) - rm.end(1)
            if not as_match or begin == 0:
                return RegexMatch(MatchType.PARTIAL, [(begin, len(input))])
        return RegexMatch()
