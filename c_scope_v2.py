import os
import re
import subprocess
import tempfile


# ============================================================
# C-SCOPE V2
# C Programming Syntax Error Detection System
# ============================================================


def remove_comments_and_strings(text):
    """Mask comments and quoted strings while preserving line positions."""
    pattern = re.compile(
        r'"(?:\\.|[^"\\])*"|'
        r"'(?:\\.|[^'\\])*'|"
        r'//[^\n]*|'
        r'/\*[\s\S]*?\*/',
        re.MULTILINE,
    )

    def mask(match):
        return "".join(
            "\n" if char == "\n" else " "
            for char in match.group(0)
        )

    return pattern.sub(mask, text)


def run_clang(code):
    """Run Clang and collect compiler-reported errors."""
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
            r"^.*?:(\d+):(\d+):\s+"
            r"(fatal error|error|warning|note):\s+(.*)$"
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
        print("\nWARNING: Clang was not found in PATH.")

    except subprocess.TimeoutExpired:
        print("\nWARNING: Clang analysis timed out.")

    finally:
        if source_path and os.path.exists(source_path):
            os.remove(source_path)

    return diagnostics


def analyze_rules(code):
    """Detect common likely syntax issues using simple rules."""
    issues = []
    lines = code.splitlines()
    clean_lines = remove_comments_and_strings(code).splitlines()

    for number, original in enumerate(lines, start=1):
        stripped = original.strip()
        clean = clean_lines[number - 1].strip()

        if not stripped or not clean or stripped.startswith("#"):
            continue

        if clean in ("{", "}", "};", "else", "do"):
            continue

        # ----------------------------------------------------
        # Rule 1: Likely missing semicolon
        # ----------------------------------------------------

        looks_like_statement = bool(
            re.match(
                r"^(int|char|float|double|long|short|void|"
                r"unsigned|signed|size_t|return|printf|scanf|"
                r"puts|putchar)\b",
                clean,
            )
            or re.match(r"^[A-Za-z_]\w*\s*=", clean)
        )

        control_statement = bool(
            re.match(
                r"^(if|else|for|while|switch|do)\b",
                clean,
            )
        )

        if (
            looks_like_statement
            and not control_statement
            and not clean.endswith(
                (";", "{", "}", ":", ",", "\\")
            )
        ):
            issues.append({
                "line": number,
                "kind": "Possible missing semicolon",
                "code": stripped,
                "suggestion": (
                    "If this statement is complete, add ';' at the end. "
                    "If an expression or function call is incomplete, "
                    "complete it before adding the semicolon."
                ),
                "source": "Rule-based",
            })

        # ----------------------------------------------------
        # Rule 2: Unmatched parentheses across the whole file
        # ----------------------------------------------------
        # Count delimiters outside strings and comments.
        # A later version will associate unmatched delimiters
        # with more precise source locations.

    masked_code = remove_comments_and_strings(code)
    stack = []

    for index, char in enumerate(masked_code):
        if char == "(":
            stack.append(index)

        elif char == ")" and stack:
            stack.pop()

    for opening_index in stack:
        line_number = masked_code.count("\n", 0, opening_index) + 1
        source_line = lines[line_number - 1].strip()

        issues.append({
            "line": line_number,
            "kind": "Possible missing closing parenthesis",
            "code": source_line,
            "suggestion": (
                "Check this opening '(' and add its matching ')' "
                "at the correct position in the expression."
            ),
            "source": "Rule-based",
        })

    # --------------------------------------------------------
    # Rule 3: Unmatched closing parentheses
    # --------------------------------------------------------

    depth = 0

    for index, char in enumerate(masked_code):
        if char == "(":
            depth += 1

        elif char == ")":
            if depth == 0:
                line_number = masked_code.count("\n", 0, index) + 1
                source_line = lines[line_number - 1].strip()

                issues.append({
                    "line": line_number,
                    "kind": "Unexpected closing parenthesis",
                    "code": source_line,
                    "suggestion": (
                        "Check whether this ')' is extra or whether "
                        "an opening '(' is missing."
                    ),
                    "source": "Rule-based",
                })
            else:
                depth -= 1

    return issues


def classify_compiler_error(message):
    """Convert common compiler diagnostics into readable categories."""
    lower = message.lower()

    if "expected ';'" in lower or "expected ';' after" in lower:
        return "Possible missing semicolon"

    if "expected ')'" in lower:
        return "Possible missing closing parenthesis"

    if "expected '}'" in lower:
        return "Possible missing closing brace"

    if "expected '{'" in lower:
        return "Possible missing opening brace"

    if "unterminated string" in lower:
        return "Unterminated string literal"

    if "expected expression" in lower:
        return "Missing or invalid expression"

    if "expected identifier" in lower:
        return "Missing or invalid identifier"

    return "Compiler syntax error"


def merge_findings(rule_issues, compiler_issues):
    """Merge matching rule-based and compiler findings."""
    merged = [dict(issue) for issue in rule_issues]

    for diagnostic in compiler_issues:
        kind = classify_compiler_error(diagnostic["message"])
        line = diagnostic["line"]

        duplicate = next(
            (
                item for item in merged
                if item["line"] == line and item["kind"] == kind
            ),
            None,
        )

        if duplicate:
            duplicate["source"] = "Rule-based + Clang"
            duplicate["compiler_message"] = diagnostic["message"]

        else:
            merged.append({
                "line": line,
                "kind": kind,
                "code": "",
                "suggestion": (
                    "Review the compiler message and the surrounding "
                    "code. The appropriate correction depends on context."
                ),
                "source": "Clang",
                "compiler_message": diagnostic["message"],
            })

    merged.sort(key=lambda item: (item["line"], item["kind"]))

    return merged


def analyze_c_code(code):
    """Run all available checks and display the report."""
    rule_issues = analyze_rules(code)
    compiler_issues = run_clang(code)

    findings = merge_findings(rule_issues, compiler_issues)
    lines = code.splitlines()

    print("\n" + "=" * 64)
    print("                         C-SCOPE")
    print("              C SYNTAX ERROR ANALYZER V2")
    print("=" * 64)

    if not findings:
        print("\nNo issues detected by the current checks.")
        print("This does not guarantee that the program is error-free.")

    for number, item in enumerate(findings, start=1):
        print(f"\n[ISSUE {number}] {item['kind']}")
        print(f"Line       : {item['line']}")
        print(f"Detected by: {item['source']}")

        code_text = item.get("code", "")

        if not code_text and 1 <= item["line"] <= len(lines):
            code_text = lines[item["line"] - 1].strip()

        if code_text:
            print(f"Code       : {code_text}")

        if item.get("compiler_message"):
            print(f"Compiler   : {item['compiler_message']}")

        print(f"Suggestion : {item['suggestion']}")

    print("\n" + "-" * 64)
    print(f"Rule-based findings : {len(rule_issues)}")
    print(f"Clang diagnostics   : {len(compiler_issues)}")
    print(f"Combined findings   : {len(findings)}")
    print("=" * 64)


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