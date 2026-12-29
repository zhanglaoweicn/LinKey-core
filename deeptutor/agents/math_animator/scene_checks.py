"""Static Manim scene checks before a render is attempted.

LinkTutor renders generated Manim code in a local process.  A syntax error,
missing Scene class, disallowed import, or malformed LaTeX currently only
surfaces after Manim has started (and then costs a repair round).  This module
performs the cheap deterministic checks first: Python AST shape, allowlisted
imports, prohibited calls/attributes, camera-animation misuse, and a small
LaTeX tokenizer for literal ``MathTex``/``Tex`` strings.

Pure standard library, no Manim import; used by ``ManimRenderService`` and by
the deterministic scene template to fall back to plain Text on invalid TeX.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any

_SCENE_SUFFIX = "Scene"
_TEX_CTORS = frozenset({"MathTex", "Tex"})
_ALLOWED_IMPORTS = frozenset(
    {
        "math",
        "numpy",
        "random",
        "itertools",
        "functools",
        "fractions",
        "decimal",
        "collections",
        "re",
        "typing",
        "manim",
    }
)
_FORBIDDEN_CALLS = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "open",
        "__import__",
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
        "input",
        "breakpoint",
        "exit",
        "quit",
        "load",
        "save",
        "loadtxt",
        "savetxt",
        "fromfile",
        "tofile",
        "memmap",
    }
)
_FORBIDDEN_METHODS = frozenset({"save_state", "load_state"})
_COMMAND_ARITY = {
    "frac": 2,
    "dfrac": 2,
    "tfrac": 2,
    "binom": 2,
    "dbinom": 2,
    "tbinom": 2,
    "overset": 2,
    "underset": 2,
    "sqrt": 1,
    "overline": 1,
    "underline": 1,
    "widehat": 1,
    "widetilde": 1,
    "hat": 1,
    "tilde": 1,
    "bar": 1,
    "vec": 1,
    "dot": 1,
    "ddot": 1,
    "mathbf": 1,
    "mathrm": 1,
    "mathit": 1,
    "mathsf": 1,
    "mathtt": 1,
    "mathbb": 1,
    "mathcal": 1,
    "mathscr": 1,
    "mathfrak": 1,
    "text": 1,
    "textrm": 1,
    "textbf": 1,
    "textit": 1,
    "emph": 1,
    "operatorname": 1,
    "mbox": 1,
    "boxed": 1,
    "cancel": 1,
}
_YON_IMAGE_PATTERN = re.compile(
    r"###\s*YON_IMAGE_(\d+)_START\s*###\s*(.*?)\s*###\s*YON_IMAGE_\1_END\s*###",
    re.DOTALL | re.IGNORECASE,
)


@dataclass
class SceneCheckReport:
    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    scene_names: list[str] = field(default_factory=list)
    complexity: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "suggestions": list(self.suggestions),
            "scene_names": list(self.scene_names),
            "complexity": dict(self.complexity),
        }

    def error_message(self) -> str:
        if not self.errors:
            return ""
        return "Static scene check failed:\n- " + "\n- ".join(self.errors[:12])


def _call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def discover_scene_classes(tree: ast.AST) -> list[str]:
    """Return class names whose bases look like a Manim Scene subclass."""
    names: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for base in node.bases:
            name = _call_name(base)
            if name and name.endswith(_SCENE_SUFFIX):
                names.append(node.name)
                break
    return names


def find_scene_class(code: str, *, expected: str | None = None) -> str:
    """Return the scene class to render (first one, or the expected one)."""
    tree = ast.parse(code)
    names = discover_scene_classes(tree)
    if expected and expected in names:
        return expected
    if not names:
        raise ValueError("Generated code defines no renderable Scene subclass.")
    return names[0]


def _is_raw_string_literal(source: str, node: ast.Constant) -> bool:
    segment = ast.get_source_segment(source, node)
    if segment is None:
        return False
    return segment.lstrip().startswith(("r", "R"))


def _tokenize_latex(text: str) -> list[tuple[str, str, int]]:
    tokens: list[tuple[str, str, int]] = []
    index = 0
    line = 1
    length = len(text)
    while index < length:
        ch = text[index]
        if ch == "\n":
            line += 1
            index += 1
            continue
        if ch.isspace():
            index += 1
            continue
        if ch == "%":
            newline = text.find("\n", index)
            index = length if newline == -1 else newline
            continue
        if ch == "\\":
            start_line = line
            index += 1
            if index >= length:
                tokens.append(("COMMAND", "", start_line))
                break
            if text[index].isalpha():
                j = index
                while j < length and text[j].isalpha():
                    j += 1
                tokens.append(("COMMAND", text[index:j], start_line))
                index = j
            else:
                tokens.append(("COMMAND", text[index], start_line))
                index += 1
            continue
        if ch in "{}[]$":
            kind = {
                "{": "LBRACE",
                "}": "RBRACE",
                "[": "LBRACK",
                "]": "RBRACK",
                "$": "DOLLAR",
            }[ch]
            tokens.append((kind, ch, line))
            index += 1
            continue
        tokens.append(("TEXT", ch, line))
        index += 1
    return tokens


def _read_group(tokens: list[tuple[str, str, int]], index: int) -> tuple[str | None, int]:
    """Read a ``{env}`` group after ``\\begin``/``\\end``."""
    while index < len(tokens) and tokens[index][0] == "TEXT" and tokens[index][1].isspace():
        index += 1
    if index >= len(tokens) or tokens[index][0] != "LBRACE":
        return None, index
    depth = 0
    parts: list[str] = []
    start = index
    while index < len(tokens):
        kind, value, _ = tokens[index]
        if kind == "LBRACE":
            depth += 1
            if depth > 1:
                parts.append(value)
        elif kind == "RBRACE":
            depth -= 1
            if depth == 0:
                return "".join(parts), index + 1
            parts.append(value)
        else:
            parts.append(value)
        index += 1
    return None, start


def _consume_argument(tokens: list[tuple[str, str, int]], index: int) -> tuple[bool, int]:
    """Consume one TeX argument: a braced group, a command, or one character."""
    while index < len(tokens) and tokens[index][0] == "TEXT" and tokens[index][1].isspace():
        index += 1
    if index >= len(tokens):
        return False, index
    kind, _value, _line = tokens[index]
    if kind == "LBRACE":
        depth = 0
        while index < len(tokens):
            if tokens[index][0] == "LBRACE":
                depth += 1
            elif tokens[index][0] == "RBRACE":
                depth -= 1
                if depth == 0:
                    return True, index + 1
            index += 1
        return False, index
    if kind in {"RBRACE", "RBRACK"}:
        return False, index
    return True, index + 1


def _validate_latex_tokens(text: str) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    tokens = _tokenize_latex(text)

    # Structural pass over every token (independent of command-argument
    # consumption, so an unclosed group inside \frac is still reported).
    braces: list[int] = []
    brackets: list[int] = []
    dollars = 0
    for kind, _value, line in tokens:
        if kind == "LBRACE":
            braces.append(line)
        elif kind == "RBRACE":
            if braces:
                braces.pop()
            else:
                errors.append(f"unmatched closing brace at char {line}")
        elif kind == "LBRACK":
            brackets.append(line)
        elif kind == "RBRACK":
            if brackets:
                brackets.pop()
            else:
                warnings.append("unmatched closing bracket")
        elif kind == "DOLLAR":
            dollars += 1
    if braces:
        errors.append("unclosed brace")
    if brackets:
        warnings.append("unclosed bracket")
    if dollars % 2:
        warnings.append("unmatched $ inside a MathTex/Tex fragment")

    # Environment pairing (separate pass; skips the {env} group it reads).
    environments: list[tuple[str, int]] = []
    env_index = 0
    while env_index < len(tokens):
        kind, value, line = tokens[env_index]
        if kind == "COMMAND" and value in {"begin", "end"}:
            env, next_index = _read_group(tokens, env_index + 1)
            if env is None:
                errors.append(f"\\{value} is missing an environment name")
                env_index += 1
                continue
            if value == "begin":
                environments.append((env, line))
            elif not environments:
                errors.append(f"orphan \\end{{{env}}}")
            else:
                opened, _open_line = environments.pop()
                if opened != env:
                    errors.append(f"\\end{{{env}}} does not match \\begin{{{opened}}}")
            env_index = next_index
            continue
        env_index += 1
    if environments:
        env, _ = environments[-1]
        errors.append(f"unclosed \\begin{{{env}}}")

    # Command arity pass. Optional arguments (e.g. \sqrt[3]{x}) are allowed.
    index = 0
    while index < len(tokens):
        kind, value, _line = tokens[index]
        if kind != "COMMAND":
            index += 1
            continue
        if value in {"begin", "end"}:
            _env, index = _read_group(tokens, index + 1)
            continue
        arity = _COMMAND_ARITY.get(value)
        if not arity:
            index += 1
            continue
        cursor = index + 1
        if cursor < len(tokens) and tokens[cursor][0] == "LBRACK":
            depth = 0
            while cursor < len(tokens):
                if tokens[cursor][0] == "LBRACK":
                    depth += 1
                elif tokens[cursor][0] == "RBRACK":
                    depth -= 1
                    if depth == 0:
                        cursor += 1
                        break
                cursor += 1
        ok = True
        for _ in range(arity):
            ok, cursor = _consume_argument(tokens, cursor)
            if not ok:
                break
        if not ok:
            errors.append(f"\\{value} is missing a required argument")
        index = max(cursor, index + 1)
    return errors, warnings


def validate_latex_fragment(text: str) -> tuple[list[str], list[str]]:
    """Validate one LaTeX fragment; returns ``(errors, warnings)``."""
    if not str(text or "").strip():
        return [], []
    return _validate_latex_tokens(str(text))


def _check_tex_calls(
    source: str, tree: ast.AST
) -> tuple[list[str], list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    suggestions: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _call_name(node.func)
        if name not in _TEX_CTORS:
            continue
        for arg in node.args:
            if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
                continue
            fragment = arg.value
            if fragment and not _is_raw_string_literal(source, arg):
                suggestions.append(
                    f"L{getattr(arg, 'lineno', '?')}: prefer raw strings for {name} content."
                )
            frag_errors, frag_warnings = validate_latex_fragment(fragment)
            line = getattr(arg, "lineno", 0)
            for item in frag_errors:
                errors.append(f"LaTeX on L{line}: {item}")
            for item in frag_warnings:
                warnings.append(f"LaTeX on L{line}: {item}")
    return errors, warnings, suggestions


def _validate_tree(
    source: str, tree: ast.AST, *, expected_scene: str | None = None
) -> SceneCheckReport:
    errors: list[str] = []
    warnings: list[str] = []
    suggestions: list[str] = []
    scene_names = discover_scene_classes(tree)
    if not scene_names:
        errors.append(
            "No Scene subclass found (class must inherit from Scene, ThreeDScene, "
            "MovingCameraScene, or another Manim Scene type)."
        )
    elif expected_scene and expected_scene not in scene_names:
        errors.append(
            f"Expected Scene subclass {expected_scene!r}, found {scene_names!r}."
        )
    elif len(scene_names) > 1:
        warnings.append(
            f"Multiple Scene subclasses found ({', '.join(scene_names)}); "
            "the first one will be rendered."
        )

    tex_calls = 0
    wait_calls = 0
    play_calls = 0
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.ImportFrom) and node.level:
                errors.append("Relative imports are not allowed in generated scenes.")
                continue
            names = (
                [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
            )
            for name in names:
                root = str(name).split(".")[0]
                if root not in _ALLOWED_IMPORTS:
                    errors.append(f"Import not allowed in generated scenes: {name}")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                errors.append(f"Scene cannot access dunder attribute {node.attr!r}.")
            if node.attr in _FORBIDDEN_METHODS:
                errors.append(f"Scene cannot call {node.attr}() (unsupported in this Manim setup).")
        elif isinstance(node, ast.Call):
            name = _call_name(node.func)
            if name in _FORBIDDEN_CALLS:
                errors.append(f"Prohibited call in generated scene: {name}()")
            if name in _TEX_CTORS:
                tex_calls += 1
            elif name == "wait":
                wait_calls += 1
            elif name == "play":
                play_calls += 1
    if re.search(r"self\.camera\.animate", source):
        errors.append(
            "Do not animate self.camera; use self.move_camera(...) or "
            "self.set_camera_orientation(...)."
        )
    tex_errors, tex_warnings, tex_suggestions = _check_tex_calls(source, tree)
    errors.extend(tex_errors)
    warnings.extend(tex_warnings)
    suggestions.extend(tex_suggestions)
    return SceneCheckReport(
        valid=not errors,
        errors=errors,
        warnings=warnings,
        suggestions=suggestions,
        scene_names=scene_names,
        complexity={
            "scene_classes": len(scene_names),
            "tex_calls": tex_calls,
            "wait_calls": wait_calls,
            "play_calls": play_calls,
        },
    )


def validate_scene_source(
    source: str, *, expected_scene: str | None = None
) -> SceneCheckReport:
    """Validate one Manim scene file before rendering."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return SceneCheckReport(
            valid=False,
            errors=[f"Python syntax error: {exc.msg} (line {exc.lineno})"],
        )
    return _validate_tree(source, tree, expected_scene=expected_scene)


def validate_output_code(
    code: str, *, output_mode: str = "video", expected_scene: str | None = None
) -> SceneCheckReport:
    """Validate video source or image-mode ``YON_IMAGE`` anchor blocks."""
    source = str(code or "")
    if output_mode != "image":
        return validate_scene_source(source, expected_scene=expected_scene)
    matches = list(_YON_IMAGE_PATTERN.finditer(source))
    if not matches:
        return SceneCheckReport(
            valid=False,
            errors=[
                "Image mode requires code wrapped in "
                "### YON_IMAGE_n_START ### / ### YON_IMAGE_n_END ### blocks."
            ],
        )
    residual = _YON_IMAGE_PATTERN.sub("", source).strip()
    if residual:
        return SceneCheckReport(
            valid=False,
            errors=["Image mode code must contain only YON_IMAGE anchor blocks."],
        )
    combined_errors: list[str] = []
    combined_warnings: list[str] = []
    combined_suggestions: list[str] = []
    scene_names: list[str] = []
    complexity = {"scene_classes": 0, "tex_calls": 0, "wait_calls": 0, "play_calls": 0}
    for match in matches:
        index = match.group(1)
        block = match.group(2).strip()
        report = validate_scene_source(block)
        combined_errors.extend(f"image block {index}: {item}" for item in report.errors)
        combined_warnings.extend(f"image block {index}: {item}" for item in report.warnings)
        combined_suggestions.extend(
            f"image block {index}: {item}" for item in report.suggestions
        )
        scene_names.extend(report.scene_names)
        for key, value in report.complexity.items():
            complexity[key] = complexity.get(key, 0) + value
    return SceneCheckReport(
        valid=not combined_errors,
        errors=combined_errors,
        warnings=combined_warnings,
        suggestions=combined_suggestions,
        scene_names=scene_names,
        complexity=complexity,
    )


__all__ = [
    "SceneCheckReport",
    "discover_scene_classes",
    "find_scene_class",
    "validate_latex_fragment",
    "validate_scene_source",
    "validate_output_code",
]
