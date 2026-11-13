"""Strict text KeyValues subset. No eval, #include, conditions or filesystem IO."""
import re

TOKEN = re.compile(r'\s+|//[^\n]*|"(?:\\.|[^"\\])*"|[{}]|[^\s{}"]+')


def parse(text: str, *, allow_identical_duplicates=False) -> dict:
    tokens = []
    pos = 0
    for match in TOKEN.finditer(text):
        if match.start() != pos:
            raise ValueError(f"Invalid KeyValues at {pos}")
        pos = match.end()
        token = match.group()
        if token.isspace() or token.startswith('//'):
            continue
        if token.startswith('"'):
            token = re.sub(r'\\(["\\])', r'\1', token[1:-1])
        tokens.append(token)
    if pos != len(text):
        raise ValueError("Unterminated KeyValues string")
    index = 0

    def block(nested=False):
        nonlocal index
        result = {}
        while index < len(tokens):
            key = tokens[index]
            index += 1
            if key == '}':
                if not nested:
                    raise ValueError("Unexpected closing brace")
                return result
            if key == '{' or key.startswith(('#', '[')):
                raise ValueError("Unsupported KeyValues directive or key")
            if index >= len(tokens) or tokens[index] == '}':
                raise ValueError("Missing KeyValues value")
            value = tokens[index]
            index += 1
            if key in result and not (allow_identical_duplicates and result[key] == value and value != '{'):
                raise ValueError(f"Duplicate key: {key}")
            result[key] = block(True) if value == '{' else value
        if nested:
            raise ValueError("Unclosed KeyValues block")
        return result

    return block()


def dumps(root: dict) -> str:
    def quote(value):
        value = str(value)
        if any(c in value for c in '\r\n\x00'):
            raise ValueError("Control characters in KeyValues")
        return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'

    def write(data, indent=0):
        lines = []
        for key, value in data.items():
            prefix = '\t' * indent
            if isinstance(value, dict):
                lines += [prefix + quote(key), prefix + '{', write(value, indent + 1), prefix + '}']
            else:
                lines.append(prefix + quote(key) + '\t' + quote(value))
        return '\n'.join(lines)
    return write(root) + '\n'
