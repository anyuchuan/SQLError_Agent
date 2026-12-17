"""按数据库错误码汇总课堂报错，仅导出固定标签及聚合数据。"""
import argparse
import csv
import re
from collections import Counter
from pathlib import Path

OUTPUT = Path(__file__).resolve().parents[1] / "data/processed/error_frequency.csv"
HEADER = ("rank", "error_code", "error_keyword", "error_meaning_zh",
          "count", "percentage", "cumulative_percentage")
PREFIX = re.compile(
    r"^(?:Error(?:\s+Code)?\s*:?\s*)?([1-9]\d{3,4})\b"
    r"(?:\s*\([A-Z0-9]{5}\))?\s*[:\-]\s*", re.I
)
# 只使用通用报错短语，不复制含动态标识符或 SQL 片段的原文。
LABELS = {
    1007: ("Can't create database; database exists", "无法创建数据库，数据库已存在"),
    1046: ("No database selected", "未选择数据库"),
    1049: ("Unknown database", "无法识别指定数据库"),
    1050: ("Table already exists", "表已存在"),
    1052: ("Column is ambiguous", "列引用有歧义"),
    1054: ("Unknown column", "无法识别指定列"),
    1055: ("Not in GROUP BY clause", "表达式不满足分组要求"),
    1056: ("Can't group on", "无法按指定项分组"),
    1064: ("Error in your SQL syntax", "SQL 语法错误"),
    1066: ("Not unique table/alias", "表名或别名不唯一"),
    1103: ("Incorrect table name", "表名不合法"),
    1109: ("Unknown table", "当前上下文无法识别指定表"),
    1111: ("Invalid use of group function", "聚合函数使用不当"),
    1136: ("Column count doesn't match value count", "列数与值的数量不一致"),
    1140: ("Aggregated query without GROUP BY", "无分组的聚合查询包含非聚合列"),
    1146: ("Table doesn't exist", "指定的表不存在"),
    1241: ("Operand should contain 1 column(s)", "操作数应仅含一列"),
    1242: ("Subquery returns more than 1 row", "子查询返回多行"),
    1305: ("FUNCTION does not exist", "指定函数不存在"),
    1327: ("Undeclared variable", "变量未声明"),
    1525: ("Incorrect DATE value", "日期值不合法"),
    1630: ("FUNCTION does not exist; function name parsing", "未找到函数，需核对函数名解析规则"),
    1824: ("Failed to open the referenced table", "无法打开被引用的表"),
    3730: ("Cannot drop table referenced by a foreign key", "表被外键引用，无法删除"),
}


def analyze(source):
    reader = csv.reader(source, strict=True)
    header = next(reader, [])
    if header.count("error_message") != 1:
        raise ValueError("需要唯一的 error_message 列")
    index = header.index("error_message")
    counts, issues = Counter(), Counter()
    total = 0
    for total, row in enumerate(reader, 1):
        if len(row) != len(header):
            issues["列数异常"] += 1
            continue
        message = row[index].strip()
        match = PREFIX.match(message)
        if not message:
            issues["缺少报错信息"] += 1
        elif not match:
            issues["无法提取错误码"] += 1
        elif not message[match.end():].strip():
            issues["缺少报错正文"] += 1
        else:
            counts[int(match[1])] += 1
    assert sum(counts.values()) + sum(issues.values()) == total
    return total, counts, issues


def export(counts, path):
    total = sum(counts.values())
    cumulative = 0
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.writer(target, lineterminator="\n")
        writer.writerow(HEADER)
        for rank, (code, count) in enumerate(ordered, 1):
            cumulative += count
            labels = LABELS.get(code, ("", "待核对"))
            writer.writerow([rank, code, *labels, count, f"{100*count/total:.2f}",
                             f"{100*cumulative/total:.2f}"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--encoding", default="utf-8-sig")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    if args.output.exists() and args.source.samefile(args.output):
        parser.error("输出不能覆盖原始文件")
    try:
        with args.source.open(encoding=args.encoding, newline="") as source:
            total, counts, issues = analyze(source)
    except (OSError, UnicodeError, ValueError, csv.Error) as exc:
        parser.error(f"读取失败，停止导出：{exc}")
    print("总记录数", total, "有效记录", sum(counts.values()), "异常", dict(issues))
    if not counts:
        parser.error("无可统计记录")
    missing = sorted(counts.keys() - LABELS.keys())
    if missing:
        print("待核对关键词及含义的错误码", missing)
    export(counts, args.output)


if __name__ == "__main__":
    main()
