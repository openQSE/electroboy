"""Spell-check LaTeX prose without treating markup as natural language."""

from __future__ import annotations

import re
import shutil
import subprocess

_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*", re.UNICODE)
_COMMAND = re.compile(r"\\([A-Za-z@]+\*?|.)", re.DOTALL)
_NO_PROSE_ARGUMENTS = {
    "begin", "end", "cite", "citep", "citet", "autocite", "parencite", "textcite",
    "ref", "eqref", "pageref", "label", "url", "path", "href", "input", "include",
    "includegraphics", "bibliography", "bibliographystyle", "documentclass", "usepackage",
    "addbibresource", "vref", "cref", "Cref", "autoref", "nameref", "gls", "acrshort",
}
_VERBATIM = {"verbatim", "verbatim*", "lstlisting", "minted", "comment"}
_MATH = {"equation", "equation*", "align", "align*", "gather", "gather*", "multline", "multline*", "displaymath", "math"}


def _group_end(text: str, start: int, opening: str, closing: str) -> int:
    depth = 0
    index = start
    while index < len(text):
        if text[index] == "\\":
            index += 2
            continue
        if text[index] == opening:
            depth += 1
        elif text[index] == closing:
            depth -= 1
            if not depth:
                return index + 1
        index += 1
    return len(text)


def prose_words(text: str) -> list[tuple[str, int, int]]:
    """Return prose words and their original Python string offsets."""
    mask = bytearray(b"\x01") * len(text)

    def hide(start: int, end: int) -> None:
        mask[start:end] = b"\x00" * (end - start)

    index = 0
    while index < len(text):
        start = index
        char = text[index]
        if char == "%":
            end = text.find("\n", index)
            index = len(text) if end < 0 else end
            hide(start, index)
        elif char == "$":
            delimiter = "$$" if text.startswith("$$", index) else "$"
            index += len(delimiter)
            while index < len(text):
                if text[index] == "\\":
                    index += 2
                elif text.startswith(delimiter, index):
                    index += len(delimiter)
                    break
                else:
                    index += 1
            index = min(index, len(text))
            hide(start, index)
        elif char == "\\":
            match = _COMMAND.match(text, index)
            if not match:
                index += 1
                continue
            command = match.group(1)
            index = match.end()
            if command in ("(", "["):
                closing = "\\)" if command == "(" else "\\]"
                end = text.find(closing, index)
                index = len(text) if end < 0 else end + len(closing)
            elif command.rstrip("*") == "verb" and index < len(text):
                delimiter = text[index]
                end = text.find(delimiter, index + 1)
                index = len(text) if end < 0 else end + 1
            elif command == "begin":
                env = re.match(r"\s*\{([^{}]+)\}", text[index:])
                if env and env.group(1) in _VERBATIM | _MATH:
                    end = text.find("\\end{" + env.group(1) + "}", index + env.end())
                    index = len(text) if end < 0 else end + len(env.group(1)) + 6
                elif env:
                    index += env.end()
            else:
                # Options contain package settings rather than prose. Commands
                # such as \textbf retain their braced natural-language content.
                probe = index
                while probe < len(text) and text[probe].isspace() and text[probe] != "\n":
                    probe += 1
                while probe < len(text) and text[probe] == "[":
                    probe = _group_end(text, probe, "[", "]")
                    while probe < len(text) and text[probe] in " \t":
                        probe += 1
                if command.rstrip("*") in _NO_PROSE_ARGUMENTS and probe < len(text) and text[probe] == "{":
                    probe = _group_end(text, probe, "{", "}")
                index = max(index, probe)
            hide(start, index)
        else:
            index += 1
    return [(match.group(), match.start(), match.end()) for match in _WORD.finditer(text)
            if all(mask[match.start():match.end()])]


def check_prose(text: str) -> list[dict[str, object]]:
    if len(text) > 1_000_000:
        raise ValueError("File is too large for spell checking")
    executable = shutil.which("aspell")
    if not executable:
        raise RuntimeError("Spell checking requires Aspell and an English dictionary on the service machine")
    words = prose_words(text)
    if not words:
        return []
    unique = list(dict.fromkeys(word for word, _, _ in words))
    try:
        result = subprocess.run([executable, "-a", "--lang=en", "--encoding=utf-8"],
                                input="".join("^" + word + "\n" for word in unique), text=True,
                                encoding="utf-8", errors="replace", capture_output=True,
                                timeout=15, check=False)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("Spell checking timed out") from error
    if result.returncode:
        raise RuntimeError("Aspell could not check the file: " + result.stderr.strip()[:1000])
    lines = result.stdout.splitlines()
    if not lines or not lines[0].startswith("@(#)"):
        raise RuntimeError("Aspell returned an invalid response")
    groups = "\n".join(lines[1:]).split("\n\n")
    if len(groups) < len(unique):
        raise RuntimeError("Aspell returned an incomplete response")
    missing: dict[str, list[str]] = {}
    for word, group in zip(unique, groups):
        entries = group.splitlines()
        if len(entries) != 1:
            continue  # Do not guess offsets when Aspell splits a token.
        match = re.match(r"^[&#] (\S+) \d+(?: \d+)?(?:: (.*))?$", entries[0])
        if not match or match.group(1).casefold() != word.casefold():
            continue
        missing[word] = [suggestion.strip() for suggestion in (match.group(2) or "").split(",")
                         if suggestion.strip()][:8]
    # Browser textarea offsets use UTF-16 code units, not Python code points.
    offsets = [0]
    for char in text:
        offsets.append(offsets[-1] + (2 if ord(char) > 0xFFFF else 1))
    return [{"word": word, "start": offsets[start], "end": offsets[end], "suggestions": missing[word]}
            for word, start, end in words if word in missing]
