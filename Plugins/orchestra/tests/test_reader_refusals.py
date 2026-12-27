import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from orchestra_core import harmless, proven  # noqa: E402


class Refusals(unittest.TestCase):
    """Forms neither reader claims to understand."""

    def setUp(self):
        self.work = tempfile.mkdtemp()

    def refused(self, *commands):
        for command in commands:
            self.assertFalse(harmless.only_reads_or_writes_documents(command, self.work), repr(command))
            self.assertIsNone(proven.written(command, self.work), repr(command))

    def refused_by_the_older_reader(self, *commands):
        """The newer reader keeps each word's quoting, so it reads these."""
        for command in commands:
            self.assertFalse(harmless.only_reads_or_writes_documents(command, self.work), repr(command))

    def test_a_here_document_start_that_is_not_plainly_ended(self):
        self.refused("cat <<'E'x\ny\nE\n", "python3 <<'E'-\n'''\nE-\nx\n'''\nE\n", "cat <<'E'\"\"\ny\nE\n",
                     "cat <<'E'\r\ny\nE\n")

    def test_a_here_string(self):
        self.refused("cat <<<'E'\nx\nE\n")

    def test_a_here_document_start_inside_quotes(self):
        self.refused("echo \"<<'E'\"\nx\nE\n", "echo 'a\n<<\"E\"'\nx\nE\n")

    def test_a_here_document_line_that_leaves_a_quote_open(self):
        self.refused("cat <<'E' 'a\nb'\nx\nE\n", "cat <<'E' \"a\nb\"\nx\nE\n")

    def test_a_quoted_or_escaped_operator(self):
        self.refused_by_the_older_reader("git log ';' cat x", "git log \";\" cat x", "git log \\; cat x", "echo '&&' cat x",
                     "echo '|' cat x", "echo \\> x", "echo '>' /dev/null")

    def test_a_placeholder_made_by_quoting(self):
        self.refused_by_the_older_reader("cat > n.md __HERE''DOC0__", "cat > n.md __HERE\\DOC0__")

    def test_a_carriage_return(self):
        self.refused("cat x\r\nls", "ls;\rcat x")


if __name__ == "__main__":
    unittest.main()
