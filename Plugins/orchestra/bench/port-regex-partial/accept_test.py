"""Hidden acceptance test for the regex-partial port: llama.cpp's tests/test-regex-partial.cpp, translated.
Run with the port's folder on sys.path: PORT_DIR=<dir> pytest accept_test.py"""
import os
import sys

import pytest

sys.path.insert(0, os.environ["PORT_DIR"])
from regex_partial import CommonRegex, MatchType, regex_to_reversed_partial_regex  # noqa: E402

F, P, N = MatchType.FULL, MatchType.PARTIAL, None

CASES = [
    ("a", [("a", F, [(0, 1)]), ("b", N, []), ("ab", F, [(0, 1)]), ("ba", F, [(1, 2)])]),
    ("abcd", [("abcd", F, [(0, 4)]), ("abcde", F, [(0, 4)]), ("abc", P, [(0, 3)]), ("ab", P, [(0, 2)]),
              ("a", P, [(0, 1)]), ("d", N, []), ("bcd", N, []), ("cde", N, []), ("cd", N, []),
              ("yeah ab", P, [(5, 7)]), ("abbie", N, []), ("", N, [])]),
    (".*?ab", [("ab", F, [(0, 2)]), ("abc", F, [(0, 2)]), ("dab", F, [(0, 3)]), ("dabc", F, [(0, 3)]),
               ("da", P, [(0, 2)]), ("d", P, [(0, 1)])]),
    ("a.*?b", [("ab", F, [(0, 2)]), ("abc", F, [(0, 2)]), ("a b", F, [(0, 3)]), ("a", P, [(0, 1)]),
               ("argh", P, [(0, 4)]), ("d", N, []), ("b", N, [])]),
    ("ab(?:cd){2,4}ef", [("ab", P, [(0, 2)]), ("abcd", P, [(0, 4)]), ("abcde", N, []), ("abcdef", N, []),
                         ("abcdcd", P, [(0, 6)]), ("abcdcde", P, [(0, 7)]), ("abcdcdef", F, [(0, 8)]),
                         ("abcdcdcdcdef", F, [(0, 12)]), ("abcdcdcdcdcdef", N, []), ("yea", P, [(2, 3)])]),
    ("a(?:rte| pure )fact", [("a", P, [(0, 1)]), ("art", P, [(0, 3)]), ("artefa", P, [(0, 6)]), ("fact", N, []),
                             ("an arte", P, [(3, 7)]), ("artefact", F, [(0, 8)]), ("an artefact", F, [(3, 11)]),
                             ("a pure", P, [(0, 6)]), ("a pure fact", F, [(0, 11)]),
                             ("it's a pure fact", F, [(5, 16)]), ("", N, []), ("pure", N, []), ("pure fact", N, [])]),
    ("abc", [(" abcc", F, [(1, 4)]), ("ab", P, [(0, 2)]), ("abc", F, [(0, 3)]), (" ab", P, [(1, 3)]),
             ("a", P, [(0, 1)]), ("b", N, []), ("c", N, []), ("", N, [])]),
    ("(?:abc)?\\s*def", [("ab", P, [(0, 2)]), ("abc", P, [(0, 3)]), ("abc ", P, [(0, 4)]), ("abc d", P, [(0, 5)]),
                         ("abc de", P, [(0, 6)]), ("abc def", F, [(0, 7)]), ("abc defg", F, [(0, 7)]),
                         ("abc defgh", F, [(0, 7)]), ("abcde", P, [(0, 5)]), ("abcdefgh", F, [(0, 6)]),
                         (" d", P, [(0, 2)]), ("def", F, [(0, 3)])]),
    ("a+b", [("aaab", F, [(0, 4)]), ("aaa", P, [(0, 3)]), ("ab", F, [(0, 2)])]),
    ("(?:(```(?:xml|json)?\\n\\s*)?(<tool_call>|<function_call>|<tool>|<tools>|<response>|<json>|<xml>|<JSON>)?"
     "(\\s*\\{\\s*\"name\"\\s*:))|<function=([^>]+)>|<function name=\"([^\"]+)\">",
     [("{\"name\": \"special_function\", \"arguments\": {\"arg1\": 1}}", F,
       [(0, 8), (54, 54), (54, 54), (0, 8), (54, 54), (54, 54)]),
      ("<tool_call> {\"name", P, [(0, 18)]), ("<tool_call>{\"name", P, [(0, 17)]),
      ("Let's call something\n<tool_call>{\"name", P, [(21, 38)]), ("Ok then<tool_call>{\"name", P, [(7, 24)]),
      ("{\"name", P, [(0, 6)]), ("Ok then{\"name", P, [(7, 13)]),
      ("<tool_call> {\"name\": \"special_function\", \"arguments\": {\"arg1\": 1}}", F,
       [(0, 20), (66, 66), (0, 11), (11, 20), (66, 66), (66, 66)]),
      ("<function_call> {\"name\": \"special_function\", \"arguments\": {\"arg1\": 1}}", F,
       [(0, 24), (70, 70), (0, 15), (15, 24), (70, 70), (70, 70)]),
      ("<function name=\"special_function\"> {\"name\": \"special_function\", \"arguments\": {\"arg1\": 1}}", F,
       [(0, 34), (89, 89), (89, 89), (89, 89), (89, 89), (16, 32)]),
      ("<function=all>", F, [(0, 14), (14, 14), (14, 14), (14, 14), (10, 13), (14, 14)])]),
]


@pytest.mark.parametrize("pattern,inp,typ,groups",
                         [(p, i, t, g) for p, ios in CASES for i, t, g in ios])
def test_search(pattern, inp, typ, groups):
    m = CommonRegex(pattern).search(inp, 0)
    assert m.type == (typ or MatchType.NONE)
    assert [tuple(g) for g in m.groups] == groups


REVERSED = [
    ("abc", "^((?:(?:c)?b)?a)"), ("a+", "^(a+)"), ("a*", "^(a*)"), ("a?", "^(a?)"), ("[a-z]", "^([a-z])"),
    ("[a-z]\\w+", "^((?:\\w+)?[a-z])"), ("(?:a|b)", "^((?:a|b))"), ("abcd", "^((?:(?:(?:d)?c)?b)?a)"),
    ("a*b", "^((?:b)?a*)"), (".*?ab", "^((?:(?:b)?a)?.*)"), ("a.*?b", "^((?:(?:b)?.*)?a)"),
    ("a(bc)d", "^((?:(?:d)?(?:(?:c)?b))?a)"), ("a(bc|de)", "^((?:(?:(?:c)?b|(?:e)?d))?a)"),
    ("ab{2,4}c", "^((?:(?:(?:(?:(?:c)?b?)?b?)?b)?b)?a)"),
]


@pytest.mark.parametrize("pattern,expected", REVERSED)
def test_reversed(pattern, expected):
    assert regex_to_reversed_partial_regex(pattern) == expected
