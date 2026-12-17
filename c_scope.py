import os
import re
import subprocess
import tempfile


# ============================================================
# C-SCOPE V3 — INTELLIGENT C SYNTAX ERROR ANALYZER
# ============================================================

def mask_strings_and_comments(code):
    """Mask strings and comments while preserving line positions."""
    pattern = re.compile(
        r'"(?:\\.|[^"\\])*"|'
        r"'(?:\\.|[^'\\])*'|"
        r'//[^\n]*|'
        r'/\*[\s\S]*?\*/'
    )

    return pattern.sub(
        lambda match: "".join(
            "\n" if char == "\n" else " "
            for char in match.group()
        ),
        code,
    )


def run_clang(code):
    """Collect syntax errors reported by Clang."""
    errors = []
    path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".c",
            encoding="utf-8",
            delete=False,
        ) as source:
            source.write(code)
            path = source.name

        result = subprocess.run(
            [
                "clang",
                "-std=c11",
                "-fsyntax-only",
                "-fno-color-diagnostics",
                "-ferror-limit=0",
                path,
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )

        pattern = re.compile(
            r"^.*?:(\d+):(\d+):\s+"
            r"(?:fatal error|error):\s+(.*)$"
        )

        for message in result.stderr.splitlines():
            match = pattern.match(message)

            if match:
                errors.append({
                    "line": int(match.group(1)),
                    "message": match.group(3),
                })

    except FileNotFoundError:
        print("\nWarning: Clang is not installed or not in PATH.")

    except subprocess.TimeoutExpired:
        print("\nWarning: Clang analysis timed out.")

    finally:
        if path and os.path.exists(path):
            os.remove(path)

    return errors


def get_closing_parenthesis_suggestion(text):
    """
    Place a missing ')' in a likely appropriate position.

    Examples:
        if (sum > 20 {       -> if (sum > 20) {
        printf("Hello World" -> printf("Hello World");
    """
    stripped = text.rstrip()

    # For control statements, put ')' immediately before '{'.
    if re.match(r"^(if|while|switch|for)\s*\(", stripped):
        if stripped.endswith("{"):
            return re.sub(r"\s*\{\s*$", ") {", stripped)

        return stripped + ")"

    # For a likely function call with a missing closing parenthesis,
    # close the call and terminate the statement.
    return stripped + ");"


def analyze_rules(code):
    """Detect common syntax errors using simple rules."""
    original_lines = code.splitlines()
    masked_code = mask_strings_and_comments(code)
    clean_lines = masked_code.splitlines()

    issues = []

    # Locate unmatched parentheses across the entire program.
    stack = []
    unmatched_lines = set()

    for position, char in enumerate(masked_code):
        if char == "(":
            stack.append(position)

        elif char == ")":
            if stack:
                stack.pop()
            else:
                line_number = masked_code.count("\n", 0, position) + 1

                issues.append({
                    "line": line_number,
                    "kind": "Unexpected closing parenthesis",
                    "original": original_lines[line_number - 1].strip(),
                    "suggestion": (
                        "Check whether this ')' is extra or an opening "
                        "'(' is missing."
                    ),
                    "reason": "This closing parenthesis has no matching opening parenthesis.",
                })

    for position in stack:
        line_number = masked_code.count("\n", 0, position) + 1
        unmatched_lines.add(line_number)

    # Detect likely missing semicolons.
    for number, (original, clean) in enumerate(
        zip(original_lines, clean_lines),
        start=1,
    ):
        text = original.strip()
        syntax = clean.strip()

        if not text or not syntax or text.startswith("#"):
            continue

        if syntax in ("{", "}", "else", "do"):
            continue

        # Ignore control-flow headers: they don't end with semicolons.
        if re.match(r"^(if|else|for|while|switch)\b", syntax):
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

        if not looks_like_statement:
            continue

        if syntax.endswith((";", "{", "}", ":", ",", "\\")):
            continue

        # Handle a missing parenthesis and semicolon together.
        if number in unmatched_lines:
            if "(" in syntax:
                suggestion = get_closing_parenthesis_suggestion(text)
            else:
                suggestion = text + ";"
        else:
            suggestion = text + ";"

        issues.append({
            "line": number,
            "kind": "Missing semicolon",
            "original": text,
            "suggestion": suggestion,
            "reason": "This statement may need a terminating semicolon.",
        })

    # Report unmatched opening parentheses.
    for number in sorted(unmatched_lines):
        text = original_lines[number - 1].strip()
        is_control_header = bool(
            re.match(r"^(if|while|switch|for)\s*\(", text)
        )

        if is_control_header and text.endswith("{"):
            suggestion = get_closing_parenthesis_suggestion(text)
        else:
            suggestion = get_closing_parenthesis_suggestion(text)

        issues.append({
            "line": number,
            "kind": "Missing closing parenthesis",
            "original": text,
            "suggestion": suggestion,
            "reason": "An opening parenthesis has no matching ')'.",
        })

    # Remove duplicate rule findings.
    unique = []
    seen = set()

    for issue in issues:
        key = (issue["line"], issue["kind"])

        if key not in seen:
            seen.add(key)
            unique.append(issue)

    return unique


def classify_compiler_error(message):
    """Give common Clang diagnostics a readable classification."""
    text = message.lower()

    if "expected ';'" in text:
        return (
            "Missing semicolon",
            "The compiler expects a semicolon at this point.",
        )

    if "expected ')'" in text:
        return (
            "Missing closing parenthesis",
            "The compiler expects a closing parenthesis.",
        )

    if "expected '}'" in text:
        return (
            "Missing closing brace",
            "The compiler expects a closing brace.",
        )

    if "expected expression" in text:
        return (
            "Missing or invalid expression",
            "Check the expression around this location.",
        )

    return (
        "Syntax error",
        message,
    )


def combine_findings(code, rule_issues, compiler_issues):
    """Merge rule-based and compiler findings without exact duplicates."""
    original_lines = code.splitlines()
    combined = [dict(issue) for issue in rule_issues]

    for compiler_error in compiler_issues:
        line = compiler_error["line"]
        kind, reason = classify_compiler_error(
            compiler_error["message"]
        )

        existing = next(
            (
                issue for issue in combined
                if issue["line"] == line
                and issue["kind"] == kind
            ),
            None,
        )

        if existing:
            existing["detected_by"] = "Rules + Clang"
            continue

        original = (
            original_lines[line - 1].strip()
            if 1 <= line <= len(original_lines)
            else ""
        )

        combined.append({
            "line": line,
            "kind": kind,
            "original": original,
            "suggestion": "Review this line and its surrounding statements.",
            "reason": reason,
            "detected_by": "Clang",
        })

    combined.sort(key=lambda issue: (issue["line"], issue["kind"]))

    return combined


def display_report(findings):
    """Display a clean, concise terminal report."""
    print("\n" + "=" * 60)
    print("                       C-SCOPE V3")
    print("              INTELLIGENT ERROR ANALYSIS")
    print("=" * 60)

    if not findings:
        print("\nNo syntax errors detected by the current checks.")
        print("This does not guarantee that the code is error-free.")

    for index, issue in enumerate(findings, start=1):
        print(f"\n[ERROR {index}] {issue['kind']}")
        print(f"Line:      {issue['line']}")
        print(f"Original:  {issue['original']}")
        print(f"Suggested: {issue['suggestion']}")
        print(f"Reason:    {issue['reason']}")

    print("\n" + "=" * 60)


def analyze(code):
    rule_issues = analyze_rules(code)
    compiler_issues = run_clang(code)

    findings = combine_findings(
        code,
        rule_issues,
        compiler_issues,
    )

    display_report(findings)


def main():
    print("\n" + "=" * 60)
    print("                       C-SCOPE V3")
    print("              INTELLIGENT ERROR ANALYSIS")
    print("=" * 60)
    print("\nPaste your C program.")
    print("Type END on a separate line when finished.\n")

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

    analyze(code)


if __name__ == "__main__":
    main()