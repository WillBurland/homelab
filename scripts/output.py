"""Shared terminal formatting, so every check looks the same."""

import os
import sys

USE_COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ

RED, GREEN, YELLOW, CYAN, BOLD, DIM = "31", "32", "33", "36", "1", "2"


def color(text, code):
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else text


def title(text):
    """Top-level heading for one tool."""
    print(color(f"\n### {text}", BOLD), flush=True)


def header(text):
    """Heading for one stack or group of results."""
    print(color(f"\n== {text} ==", BOLD))


def line(text, code=None):
    print(color(f"  {text}", code) if code else f"  {text}")


def item(text):
    """A detail row under a line()."""
    print(f"    {text}")


def ok(text="ok"):
    line(text, GREEN)


def error(text):
    line(text, RED)


def warn(text):
    line(text, YELLOW)


def info(text):
    line(text, CYAN)


def summary(count, noun="problem"):
    print(color(f"\n{count} {noun}(s) found", RED if count else GREEN))
