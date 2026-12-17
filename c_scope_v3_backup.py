import re
import os
import subprocess
import tempfile


def mask_strings_and_comments(code):
    pattern = re.compile(
        r'"(?:\\.|[^"\\])*"|'
        r"'(?:\\.|[^'\\])*'|"
        r'//[^\n]*|'
        r'/\*[\s\S]*?\*/'
    )

    return pattern.sub(
        lambda m: "".join(
            "\n" if c == "\n" else " " for c in m.group()
        ),
        code,
    )


def check_with_clang(code):
    errors = []
    path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".c", encoding="utf-8", delete=False
        ) as file:
            file.write(code)
            path = file.name

        result = subprocess.run(
            [
                "clang", "-std=c11", "-fsyntax-only",
                "-fno-color-diagnostics", "-ferror-limit=0", path
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )

        pattern = re.compile(
            r"^.*?:(\d+):(\d+):\s+(?:fatal error|error):\s+(.*)$"
        )

        for message in result.stderr.splitlines():
            match = pattern.match(message)
            if match:
                errors.append({
                    "line": int(match.group(1)),
                    "message": match.group(3),
                })

    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    finally:
        if path and os.path.exists(path):
            os.remove(path)

    return errors


def analyze(code):
    original_lines = code.splitlines()
    clean_lines = mask_strings_and_comments(code).splitlines()
    errors = []

    # Detect unmatched parentheses across the program.
    masked = mask_strings_and_comments(code)
    stack = []

    for position, char in enumerate(masked):
        if char == "(":
            stack.append(position)
        elif char == ")" and stack:
            stack.pop()

    unmatched_lines = {
        masked.count("\n", 0, position) + 1
        for position in stack
    }

    # Detect likely missing semicolons.
    for number, (original, clean) in enumerate(
        zip(original_lines, clean_lines), start=1
    ):
        text = original.strip()
        syntax = clean.strip()

        if not text or not syntax or text.startswith("#"):
            continue

        if syntax in ("{", "}", "else", "do"):
            continue

        looks_like_statement = bool(
            re.match(
                r"^(int|char|float|double|long|short|void|"
                r"unsigned|signed|size_t|return|printf|scanf|"
                r"puts|putchar|fprintf|fopen|fclose)\b",
                syntax,
            )
            or re.match(r"^[A-Za-z_]\w*\s*=", syntax)
        )

        if (
            looks_like_statement
            and not syntax.endswith((";", "{", "}", ":", ",", "\\"))
        ):
            # For a function call with an unmatched '(',
            # the proposed line closes the call and adds ';'.
            if number in unmatched_lines and "(" in syntax:
                suggestion = text + ");"
            else:
                suggestion = text + ";"

            errors.append({
                "line": number,
                "kind": "Missing semicolon",
                "original": text,
                "suggestion": suggestion,
                "reason": "This statement needs a terminating semicolon.",
            })

    # Detect unmatched opening parentheses.
    for number in sorted(unmatched_lines):
        text = original_lines[number - 1].strip()

        errors.append({
            "line": number,
            "kind": "Missing closing parenthesis",
            "original": text,
            "suggestion": text + ");",
            "reason": "An opening parenthesis has no matching ')'.",
        })

    # Use Clang to help identify other errors.
    compiler_errors = check_with_clang(code)

    for item in compiler_errors:
        message = item["message"].lower()
        line = item["line"]

        if "expected ';'" in message:
            kind = "Missing semicolon"
            reason = "The compiler expects a semicolon."
        elif "expected ')'" in message:
            kind = "Missing closing parenthesis"
            reason = "The compiler expects a closing parenthesis."
        elif "expected '}'" in message:
            kind = "Missing closing brace"
            reason = "The compiler expects a closing brace."
        else:
            kind = "Syntax error"
            reason = item["message"]

        # Avoid duplicating an issue already found by our rules.
        if not any(
            error["line"] == line and error["kind"] == kind
            for error in errors
        ):
            text = (
                original_lines[line - 1].strip()
                if 1 <= line <= len(original_lines)
                else ""
            )

            errors.append({
                "line": line,
                "kind": kind,
                "original": text,
                "suggestion": "Review the statement and correct its syntax.",
                "reason": reason,
            })

    # Keep each unique issue once.
    unique = []
    seen = set()

    for error in sorted(errors, key=lambda item: item["line"]):
        key = (error["line"], error["kind"])
        if key not in seen:
            seen.add(key)
            unique.append(error)

    return unique


def main():
    print("\n" + "=" * 60)
    print("                       C-SCOPE V3")
    print("              INTELLIGENT ERROR ANALYSIS")
    print("=" * 60)

    print("\nPaste your C program. Enter END on a separate line:\n")

    lines = []

    while True:
        try:
            line = input()
        except EOFError:
            break

        if line.strip() == "END":
            break

        lines.append(line)

    code = "\n".join(lines)

    if not code.strip():
        print("\nNo code entered.")
        return

    errors = analyze(code)

    if not errors:
        print("\nNo syntax errors detected by the current checks.")
    else:
        for index, error in enumerate(errors, start=1):
            print(f"\n[ERROR {index}] {error['kind']}")
            print(f"Line:      {error['line']}")
            print(f"Original:  {error['original']}")
            print(f"Suggested: {error['suggestion']}")
            print(f"Reason:    {error['reason']}")

    print("\n" + "=" * 60)


if __name__ == "__main__":
    main()