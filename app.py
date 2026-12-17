import re
import subprocess
import tempfile
from pathlib import Path

import streamlit as st


st.set_page_config(
    page_title="C-Scope",
    page_icon="🔍",
    layout="wide"
)


def get_suggestion(message):
    """Generate beginner-friendly correction suggestions."""

    message = message.lower()

    if "expected ';'" in message:
        return (
            "A semicolon may be missing. "
            "Check the preceding statement or declaration."
        )

    if "expected ')'" in message:
        return (
            "Check whether every opening parenthesis "
            "has a matching closing parenthesis."
        )

    if "expected '}'" in message:
        return (
            "Check whether every opening brace "
            "has a matching closing brace."
        )

    if "expected '{'" in message:
        return (
            "Check whether this function or control statement "
            "needs an opening brace."
        )

    if "expected expression" in message:
        return (
            "Check for a missing value, identifier, "
            "or expression near the reported location."
        )

    if "unterminated" in message:
        return (
            "Check whether a string, character literal, "
            "or comment has been left unfinished."
        )

    return (
        "Review the reported location and the surrounding lines. "
        "The actual mistake may occur before the reported location."
    )


def analyze_code(code):
    """Check C syntax using the available Clang compiler."""

    with tempfile.TemporaryDirectory() as temp_dir:

        source_path = Path(temp_dir) / "program.c"
        source_path.write_text(code, encoding="utf-8")

        command = [
            "clang",
            "-std=c11",
            "-fsyntax-only",
            "-fno-color-diagnostics",
            "-ferror-limit=10",
            str(source_path)
        ]

        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=10,
                check=False
            )

        except FileNotFoundError:
            return [{
                "line": "-",
                "message": "Clang was not found on your system.",
                "suggestion": (
                    "Check your Xcode Command Line Tools installation."
                )
            }]

        except subprocess.TimeoutExpired:
            return [{
                "line": "-",
                "message": "Syntax checking timed out.",
                "suggestion": "Try a smaller C program."
            }]

        diagnostics = []

        pattern = re.compile(
            r"program\.c:(\d+):(\d+):\s*"
            r"error:\s*(.*)"
        )

        for match in pattern.finditer(result.stderr):

            line_number = int(match.group(1))
            column_number = int(match.group(2))
            message = match.group(3).strip()

            diagnostics.append({
                "line": line_number,
                "column": column_number,
                "message": message,
                "suggestion": get_suggestion(message)
            })

        if result.returncode != 0 and not diagnostics:
            diagnostics.append({
                "line": "-",
                "message": result.stderr.strip()
                or "The compiler could not process the code.",
                "suggestion": (
                    "Review the compiler output and source code."
                )
            })

        return diagnostics


st.title("🔍 C-Scope")
st.subheader("C Syntax Error Detection & Correction Suggestions")

st.write(
    "Identify syntax errors in C programs and understand "
    "how you might correct them."
)

default_code = '''#include <stdio.h>

int main() {
    int a = 10
    printf("%d", a);
    return 0;
}
'''

code = st.text_area(
    "Enter your C program",
    value=default_code,
    height=350
)

if st.button("Analyze Code", type="primary"):

    if not code.strip():
        st.warning("Please enter some C code.")

    else:
        with st.spinner("Analyzing your program..."):

            errors = analyze_code(code)

        if not errors:
            st.success(
                "No syntax errors were reported by Clang."
            )

        else:
            st.error(
                f"Found {len(errors)} error diagnostic(s)."
            )

            for number, error in enumerate(errors, start=1):

                with st.expander(
                    f"Error {number} — Line {error['line']}",
                    expanded=True
                ):
                    st.write("**Compiler Message:**")
                    st.code(error["message"])

                    st.write("**Suggested Correction:**")
                    st.info(error["suggestion"])

                    if isinstance(error["line"], int):
                        lines = code.splitlines()
                        line_number = error["line"]

                        if 1 <= line_number <= len(lines):
                            st.write("**Relevant Source Code:**")
                            st.code(
                                f"{line_number}: "
                                f"{lines[line_number - 1]}",
                                language="c"
                            )