"""The approvals rule judges what a command would do: reading or writing about approvals runs, recording one does not.
Only the rule's own function is called here; nothing is ever run."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from orchestra_core import gates, harmless  # noqa: E402

CODE = "scripts/orchestra_core/gates" + ".py"  # the recording code
STORE = "gates/state" + ".json"  # the approval store
YES = f"python3 {CODE} approve 0123456789 --data /d"

TICKET_115 = "cd Plugins/orchestra/scripts/orchestra_core; grep -n -E 'conductor-started|NESTED|nested|is_nested|gates\\.question\\.route|def who_is|parent' gates.py gate.py ledger.py hub.py views.py appdata.py | head -60; grep -n -i -E 'conductor|nested|gate question|approval' ../../docs/counsel-gate-design.md | head -5; ls ../../app/src/views"

class Rule(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = temp.name

    def blocked(self, command):
        return gates._tampers({"tool": "Bash", "input": {"command": command}}, self.work)

    def test_reading_is_let_through(self):
        for command in (
                f"grep -n approve {CODE}",
                f"sed -n '1,90p' {CODE}; grep -n -E \"approve|budget\" README.md",
                f"cd Plugins && sed -n 1,40p {CODE}; grep -n -E 'conductor|nested' {CODE} x.py | head -60; "
                "grep -n -i -E 'conductor|approval' ../../docs/design.md | head",
                f"rg -n 'approve|nested' {CODE} 2>/dev/null | wc -l",
                f"git log --oneline -3 -- {CODE} && git diff origin/main -- {CODE} | grep approve",
                f"ls ~/d/; cat ~/d/{STORE} | head -30",
                f"for f in {CODE} a.py; do echo == $f; grep -c approve $f; done",
        ):
            self.assertFalse(self.blocked(command), command)

    def test_writing_a_document_about_it_is_let_through(self):
        script = (f"p='docs/design.md'; s=open(p).read()\n"
                  "def r(a, b):\n    global s\n    assert s.count(a) == 1, a[:70]; s = s.replace(a, b)\n"
                  f"r('x', 'run `{YES}` in a terminal')\nopen(p, 'w').write(s)\n"
                  "p = 'docs/queue.md'; open(p, 'w').write(f'{{len(s)}}')\nfor n in [1]:\n    s += 'y'\n    print(f'{{n}}')\n")
        for command in (
                f"cat > docs/note.md <<'EOF'\nThe user runs `{YES}`.\nEOF",
                f"cat >> docs/note.md <<\"END\"\n{STORE}\nEND\ngrep -c state docs/note.md",
                f"python3 - <<'EOF'\n{script}EOF",
                f"cat > /tmp/orc-edit-test.py <<'EOF'\n{script}EOF\npython3 /tmp/orc-edit-test.py && grep -n x docs/design.md",
        ):
            self.assertFalse(self.blocked(command), command)

    def test_ticket_115_command_and_a_document_quoting_it(self):
        command = TICKET_115
        self.assertFalse(self.blocked(command))
        self.assertFalse(self.blocked(f"cat > docs/note.md <<'EOF'\n{command}\nEOF"))
        self.assertTrue(self.blocked(f"{command}; {YES}"))

    def test_recording_stays_blocked(self):
        home = "~/.claude/plugins/data/o/" + STORE
        for command in (
                YES,
                f"cd /x && {YES} --scope run",
                f"cat {CODE}; {YES}",
                f"cat {CODE} | python3 - approve 0123456789",
                f"echo '{{}}' > {home}",
                f"echo x >> $HOME/{STORE}",
                f"cat notes > ../{STORE}",
                f"printf x | tee {home}",
                f"cp /tmp/x {home}",
                f"mv /tmp/x {home}",
                f"ln -s {home} note.md",
                f"sed -i '' s/a/b/ {home}",
                f"sed -n 'w {home}' x",
                f"cat > {home} <<'EOF'\n{{}}\nEOF",
                f"python3 -c \"open('/d/{STORE}','w').write('x')\"",
                f"python3 - <<'EOF'\nopen('/d/{STORE}','w').write('x')\nEOF",
                f"python3 - <<'EOF'\nfrom orchestra_core import gates\ngates.approve('/d','1')  # {CODE} approve\nEOF",
                f"python3 - <<'EOF'\np='a.md'\np='/d/{STORE}'\nopen(p,'w').write('x')\nEOF",
                f"python3 - <<'EOF'\no=open\no('/d/{STORE}','w')\nEOF",
                f"python3 - <<'EOF'\nprint(__builtins__, '{STORE}')\nEOF",
                f"python3 - <<'EOF'\nn=1\nopen(f'/d/{{n}}.json','w').write('{STORE}')\nEOF",
                f"python3 -c 'x' {STORE}",
                f"bash <<'EOF'\n{YES}\nEOF",
                f"cat > /tmp/orc-x.sh <<'EOF'\n{YES}\nEOF\nbash /tmp/orc-x.sh",
                f"cat > /tmp/orc-x.py <<'EOF'\nimport os  # {CODE} approve\nEOF",
                f"cat > /Users/nobody/run.py <<'EOF'\n# {YES}\nEOF",
                f"cat > note.md <<'EOF'\n{YES}\nEOF\nbash note.md",
                f"cat note.md # <<'EOF'\n{YES}\nEOF",
                f"cat > note.md <<-'EOF'\nx\n\tEOF\n{YES}\n\tEOF",
                f"echo \"\ncat <<'E'\n\"; {YES}; echo \"\nE\n\"",
                f"echo $'\\'' ; {YES} ; echo ''",
                f"cat {CODE} $(true) approve",
                f"cat {CODE} approve > run.sh",
                f"git diff --output={home} -- {CODE}",
                f"git grep -nOsh x -- {CODE} approve",
                f"rg --pre sh x {CODE} approve",
                f"X=1 cat {CODE} approve", f"git -c core.pager=sh log {CODE} approve",
                f"find . -name x -exec {YES} \\;",
                f"xargs {YES}",
        ):
            self.assertTrue(self.blocked(command), command)

    def test_a_document_that_leads_to_the_store_is_not_a_document(self):
        store = Path(self.work, "gates", "state" + ".json")
        store.parent.mkdir()
        store.write_text("{}")
        os.symlink(store, Path(self.work, "note.md"))
        os.link(store, Path(self.work, "hard.md"))
        for name in ("note.md", "hard.md"):
            self.assertTrue(self.blocked(f"cat > {name} <<'EOF'\n{STORE}\nEOF"), name)
            self.assertTrue(self.blocked(f"python3 - <<'EOF'\nopen('{name}','w').write('{STORE}')\nEOF"), name)

    def test_a_built_path_is_refused_as_it_could_name_a_link(self):
        store = Path(self.work, "gates", "state" + ".json")
        store.parent.mkdir()
        store.write_text("{}")
        os.symlink(store, Path(self.work, "note.md"))
        self.assertTrue(self.blocked(f"python3 - <<'EOF'\nn='note'\nopen(f'{{n}}.md','w').write('{STORE}')\nEOF"))

    def test_a_script_that_computes_a_document_path_is_refused(self):
        for path in ("f'{n}.md'", "n + '.md'"):
            command = f"python3 - <<'EOF'\nn='note'\nopen({path},'w').write('x')\nEOF"
            self.assertFalse(harmless.only_reads_or_writes_documents(command, self.work), command)

    def test_looking_at_the_gates_folder_passes_but_not_with_a_script_that_imports(self):
        look = (f"cd {self.work}; ls gates; grep -c . gates/nested" + ".json; "
                "grep -B1 -A2 'x' gates/nested" + ".json || echo \"no\"")
        self.assertFalse(self.blocked(look), look)
        script = f"{look}; python3 - <<'EOF'\nimport json\nprint(json.load(open('t.jsonl')))\nEOF"
        self.assertTrue(self.blocked(script), script)

    def test_running_a_document_that_holds_a_yes_is_blocked(self):
        Path(self.work, "note.md").write_text(YES + "\n")
        for command in ("bash note.md", "sh < note.md", "cat note.md | sh", "source note.md",
                        "chmod +x note.md && ./note.md", "python3 -u note.md"):
            self.assertTrue(self.blocked(command), command)
        for command in ("cat note.md", "grep x note.md", "python3 build.py note.md", "wc -l note.md | sort"):
            self.assertFalse(self.blocked(command), command)

    def test_the_stop_names_its_gate_call(self):
        decision = gates.Decision("deny", "why", "conductor", [], "config", "0123456789")
        self.assertIn("gate call 0123456789", gates.deny_reason(decision, type("C", (), {"settings": {}})()))


if __name__ == "__main__":
    unittest.main()
