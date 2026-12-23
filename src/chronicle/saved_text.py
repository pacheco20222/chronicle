"""Marks saved text so it can't pose as part of the message around it."""

BEGIN = "<<<CHRONICLE-SAVED-DATA"
END = "CHRONICLE-SAVED-DATA>>>"


def quote(content: str) -> str:
    safe = content.replace(BEGIN, "<<<escaped").replace(END, "escaped>>>")
    return f"{BEGIN}\n{safe}\n{END}"
