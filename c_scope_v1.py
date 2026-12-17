import os
import re
import subprocess
import tempfile


def remove_comments_and_strings(line):
    """Mask strings and comments to reduce false delimiter detections."""
    result = []
    i = 0
    in_string = False
    in_char = False
    escaped = False

    while i < len(line):
        ch = line[i]
        nxt = line[i + 1] if i + 1 < len(line) else ""

        if not in_string and not in_char and ch == "/" and nxt == "/":
            break

        if not in_string and not in_char and ch == "/" and nxt == "*":
            result.extend("  ")
            i += 2
            while i < len(line):
                if line[i] == "*" and i + 1 < len(line) and line[i + 1] == "/":
                    result.extend("  ")
                    i += 2
                    break
                result.append(" " if line[i] != "\n" else "\n")
                i += 1
            continue

        if ch == '"' and not in_char and not escaped:
            in_string = not in_string
            result.append(" ")
        elif ch == "'" and not in_string and not escaped:
            in_char = not in_char
            result.append(" ")
        elif in_string or in_char:
            result.append(" ")
        else:
            result.append(ch)

        if ch == "\\" and not escaped:
            escaped = True
        else:
            escaped = False

        i += 1

    return "".join(result)


def run_clang(code):
    """Return compiler diagnostics for the supplied C program."""
    diagnostics = []
    source_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".c",
            encoding="utf-8",
            delete=False,
        ) as source:
            source.write(code)
            source_path = source.name

        result = subprocess.run(
            [
                "clang",
                "-std=c11",
                "-fsyntax-only",
                "-fno-color-diagnostics",
                "-ferror-limit=0",
                source_path,
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )

        pattern = re.compile(
            r".*?:(\d+):(\d+):\s+(fatal error|error|warning|note):\s+(.*)"
        )

        for message in result.stderr.splitlines():
            match = pattern.match(message)

            if match and match.group(3) in ("fatal error", "error"):
                diagnostics.append({
                    "line": int(match.group(1)),
                    "column": int(match.group(2)),
                    "message": match.group(4),
                    "source": "Clang",
                })

    except FileNotFoundError:
        print("\nWARNING: Clang is not installed or is not available in PATH.")
    except subprocess.TimeoutExpired:
        print("\nWARNING: Compiler analysis timed out.")
    finally:
        if source_path and os.path.exists(source_path):
            os.remove(source_path)

    return diagnostics


def analyze_rules(code):
    """Find common likely syntax problems using simple heuristics."""
    issues = []
    lines = code.splitlines()

    for number, original in enumerate(lines, start=1):
        stripped = original.strip()

        if not stripped or stripped.startswith("#"):
            continue

        clean = remove_comments_and_strings(stripped).strip()

        if not clean or clean in ("{", "}", "};", "else", "do"):
            continue

        # Likely statement/declaration missing its final semicolon.
        statement_start = re.match(
            r"^(?:"
            r"int|char|float|double|long|short|void|unsigned|signed|"
            r"size_t|return|printf|scanf|puts|putchar|"
            r"[A-Za-z_]\w*\s*="
            r")\b?",
            clean,
        )

        # Use a simpler prefix check to avoid relying on compiler messages.
        looks_like_statement = bool(
            re.match(
                r"^(int|char|float|double|long|short|void|unsigned|signed|"
                r"size_t|return|printf|scanf|puts|putchar)\b",
                clean,
            )
            or re.match(r"^[A-Za-z_]\w*\s*=", clean)
        )

        control_statement = bool(
            re.match(r"^(if|else|for|while|switch|do)\b", clean)
        )

        if (
            looks_like_statement
            and not control_statement
            and not clean.endswith((";", "{", "}", ":", ",", "\\"))
        ):
            issues.append({
                "line": number,
                "kind": "Missing or misplaced semicolon",
                "code": stripped,
                "suggestion": (
                    "Check the end of this statement. If the statement is "
                    "complete, add ';'. If an expression is incomplete, "
                    "complete it first."
                ),
                "source": "Rule-based",
            })

        # Check unmatched parentheses on this line.
        # Multiline expressions are handled more cautiously in a later version.
        opening = clean.count("(")
        closing = clean.count(")")

        if opening > closing:
            issues.append({
                "line": number,
                "kind": "Possible missing closing parenthesis",
                "code": stripped,
                "suggestion": (
                    "Add the matching ')' after completing the expression "
                    "inside the opening parenthesis."
                ),
                "source": "Rule-based",
            })

    return issues


def merge_findings(rule_issues, compiler_issues):
    """Avoid displaying the same likely issue twice."""
    merged = list(rule_issues)

    for diagnostic in compiler_issues:
        message = diagnostic["message"].lower()
        line = diagnostic["line"]

        if "expected ';'" in message or "expected ';' after" in message:
            kind = "Missing or misplaced semicolon"
        elif "expected ')'" in message:
            kind = "Possible missing closing parenthesis"
        elif "expected '}'" in message:
            kind = "Possible missing closing brace"
        else:
            kind = "Compiler syntax error"

        duplicate = any(
            item["line"] == line and item["kind"] == kind
            for item in merged
        )

        if not duplicate:
            merged.append({
                "line": line,
                "kind": kind,
                "code": "",
                "suggestion": (
                    "Review the compiler diagnostic and nearby code. "
                    "The correct fix depends on the surrounding syntax."
                ),
                "source": "Clang",
                "compiler_message": diagnostic["message"],
            })
        else:
            for item in merged:
                if item["line"] == line and item["kind"] == kind:
                    item["source"] = "Rule-based + Clang"
                    item["compiler_message"] = diagnostic["message"]
                    break

    return sorted(merged, key=lambda item: (item["line"], item["kind"]))


def analyze_c_code(code):
    rule_issues = analyze_rules(code)
    compiler_issues = run_clang(code)
    findings = merge_findings(rule_issues, compiler_issues)
    lines = code.splitlines()

    print("\n" + "=" * 62)
    print("                         C-SCOPE")
    print("               C SYNTAX ERROR ANALYZER V2")
    print("=" * 62)

    if not findings:
        print("\nNo issues detected by the current checks.")
        print("This does not guarantee that the program is error-free.")

    for index, item in enumerate(findings, start=1):
        print(f"\n[ISSUE {index}] {item['kind']}")
        print(f"Line       : {item['line']}")
        print(f"Detected by: {item['source']}")

        code_text = item["code"]
        if not code_text and 1 <= item["line"] <= len(lines):
            code_text = lines[item["line"] - 1].strip()

        if code_text:
            print(f"Code       : {code_text}")

        if item.get("compiler_message"):
            print(f"Compiler   : {item['compiler_message']}")

        print(f"Suggestion : {item['suggestion']}")

    print("\n" + "-" * 62)
    print(f"Rule-based findings : {len(rule_issues)}")
    print(f"Clang diagnostics   : {len(compiler_issues)}")
    print(f"Combined findings   : {len(findings)}")
    print("=" * 62)


def main():
    print("\nC-SCOPE V2: C Syntax Error Detection")
    print("Paste your C program below.")
    print("Type END on a separate line when finished.\n")

    code_lines = []

    while True:
        try:
            line = input()
        except EOFError:
            break

        if line.strip() == "END":
            break

        code_lines.append(line)

    code = "\n".join(code_lines)

    if not code.strip():
        print("No C code was entered.")
        return

    analyze_c_code(code)


if __name__ == "__main__":
    main()