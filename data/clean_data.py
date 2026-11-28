"""统计 CSV 中的 SQL 报错，并输出用于匹配原始报错文本的候选正则。"""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re


DATA_DIR = Path(__file__).resolve().parent
ERROR_COLUMNS = ("error_msg", "error_message", "error", "报错信息", "错误信息", "报错")
REGEX_FLAGS = re.IGNORECASE | re.DOTALL
# 兼容 MySQL 命令行的 ERROR 1054 (42S22): 和常见驱动的 1054 (42S22): 前缀。
MYSQL_PREFIX = r"(?:(?:ERROR\s+)?[0-9]{4}(?:\s+\([A-Z0-9]{5}\))?\s*:\s*)?"
# 把引号中的标识符或值、独立数字及空白替换为有限的通用模式。
VALUE_PATTERNS = {
    "'": r"'(?:''|[^'])*'",
    '"': r'"(?:""|[^"])*"',
    "`": r"`(?:``|[^`])*`",
}
VARIABLE_PART = re.compile(
    "|".join(VALUE_PATTERNS.values()) + r"|(?<!\w)[0-9]+(?:\.[0-9]+)?(?!\w)|\s+"
)
ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")

# 消息的稳定措辞标识错误类型，位置、字段名等随具体查询变化。
MYSQL_MESSAGES = (
    ("SQL 语法错误", r"You have an error in your SQL syntax\b.*"),
    ("未知字段", r"Unknown\s+column\s+.+?\s+in\s+.+"),
    ("表不存在", r"Table\s+.+?\s+doesn['’]t\s+exist\.?"),
    ("未选择数据库", r"No\s+database\s+selected\.?"),
    ("字段名有歧义", r"Column\s+.+?\s+in\s+.+?\s+is\s+ambiguous\.?"),
    ("唯一键值重复", r"Duplicate\s+entry\s+.+?\s+for\s+key\s+.+"),
    ("列数与值数不一致", r"Column\s+count\s+doesn['’]t\s+match\s+value\s+count\s+at\s+row\s+[0-9]+"),
    ("外键约束失败", r"Cannot\s+(?:add\s+or\s+update\s+a\s+child|delete\s+or\s+update\s+a\s+parent)\s+row:\s+a\s+foreign\s+key\s+constraint\s+fails\b.*"),
)
KNOWN_TEMPLATES = [
    (label, re.compile(r"\A\s*" + MYSQL_PREFIX + message + r"\s*\Z", REGEX_FLAGS))
    for label, message in MYSQL_MESSAGES
]


def classify(message: str) -> tuple[str, str]:
    """优先识别常见 MySQL 报错，其余报错按归一化后的消息模板分组。"""
    for label, pattern in KNOWN_TEMPLATES:
        if pattern.fullmatch(message):
            return label, pattern.pattern

    parts = [r"\A\s*"]
    start = 0
    for match in VARIABLE_PART.finditer(message):
        parts.append(re.escape(message[start:match.start()].translate(ASCII_LOWER)))
        token = match.group()
        if token.isspace():
            parts.append(r"\s+")
        else:
            parts.append(VALUE_PATTERNS.get(token[0], r"[0-9]+(?:\.[0-9]+)?"))
        start = match.end()
    parts.extend((re.escape(message[start:].translate(ASCII_LOWER)), r"\s*\Z"))
    return "未归类错误", "".join(parts)


def analyze(input_path: Path, error_column: str | None, min_count: int, top: int) -> dict:
    counts: Counter[tuple[str, str]] = Counter()
    total_rows = blank_rows = 0
    # utf-8-sig 同时支持带 BOM 和不带 BOM 的 UTF-8 CSV，newline="" 保留引号中的换行。
    with input_path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, strict=True)
        headers = reader.fieldnames or []
        columns = [header.strip() for header in headers]
        if len(columns) != len(set(columns)):
            raise ValueError("CSV 存在重复列名。")
        candidates = (error_column,) if error_column is not None else ERROR_COLUMNS
        column = next((name for name in candidates if name in columns), None)
        if column is None:
            raise ValueError(f"找不到报错列。当前列名为 {columns!r}，请用 --error-column 指定。")
        header = headers[columns.index(column)]

        for row in reader:
            total_rows += 1
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"CSV 第 {reader.line_num} 行附近的列数与表头不一致。")
            message = row[header].strip()
            if message:
                counts[classify(message)] += 1
            else:
                blank_rows += 1

    analyzed_rows = total_rows - blank_rows
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    patterns = [
        {
            "error_type": label,
            "count": count,
            "percentage": round(count * 100 / analyzed_rows, 2),
            "regex": regex,
            "flags": ["IGNORECASE", "DOTALL"],
        }
        for (label, regex), count in ranked
        if count >= min_count
    ]
    return {
        "error_column": column,
        "total_rows": total_rows,
        "analyzed_rows": analyzed_rows,
        "blank_error_rows": blank_rows,
        "distinct_templates": len(counts),
        "min_count": min_count,
        "top": top,
        "patterns": patterns[:top],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DATA_DIR / "raw_errors.csv")
    parser.add_argument("--output", type=Path, default=DATA_DIR / "error_patterns.json")
    parser.add_argument("--error-column", help="显式指定 CSV 报错列名")
    parser.add_argument("--min-count", type=int, default=2, help="最少出现次数（默认 2）")
    parser.add_argument("--top", type=int, default=20, help="最多输出的模板数（默认 20）")
    args = parser.parse_args()

    if args.min_count < 1 or args.top < 1:
        parser.error("--min-count 和 --top 必须为正整数")
    try:
        if args.input.resolve() == args.output.resolve() or (
            args.output.exists() and args.input.samefile(args.output)
        ):
            parser.error("输入和输出必须是不同文件")
        report = analyze(args.input, args.error_column, args.min_count, args.top)
        with args.output.open("w", encoding="utf-8") as file:
            json.dump(report, file, ensure_ascii=False, indent=2)
            file.write("\n")
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"处理失败：{error}\n")

    print(f"已分析 {report['analyzed_rows']} 条报错，写出 {len(report['patterns'])} 个模板到 {args.output}")


if __name__ == "__main__":
    main()
