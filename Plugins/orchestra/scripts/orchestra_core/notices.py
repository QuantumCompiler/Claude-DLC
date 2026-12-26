"""What failed and was carried past in this process. The hook tells the user each one once a session."""

found: dict[str, str] = {}


def add(key: str, text: str) -> None:
    found[key] = text
