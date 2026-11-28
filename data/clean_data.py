"""统计原始 SQL 报错的错误码、未知列名和典型样例。"""

import csv
import random
import re
from collections import Counter


DATA_DIR = __file__.replace("\\", "/").rpartition("/")[0] or "."
ERROR_CODE = re.compile(r"ERROR (\d+)")
UNKNOWN_COLUMN = re.compile(r"Unknown column '([^']+)'")
NO_CODE = "无错误码"


def field(row, index):
    """字段或列缺失时用空字符串保留该记录。"""
    try:
        return row[index]
    except (IndexError, TypeError):
        return ""


def write_csv(filename, header, rows):
    with open(f"{DATA_DIR}/{filename}", "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)


def main():
    code_counts = Counter()
    column_counts = Counter()
    samples_by_code = {}

    try:
        with open(
            f"{DATA_DIR}/raw_errors.csv", encoding="utf-8-sig", newline=""
        ) as file:
            # csv.reader 会返回空行，同时把带引号的多行字段读作同一条记录。
            reader = csv.reader(file)
            header = [name.strip() for name in next(reader, [])]
            positions = {name: index for index, name in enumerate(header)}
            for name in ("error_message", "sql_text"):
                if name not in positions:
                    print(f"提示：表头缺少 {name}，该字段按空字符串处理。")

            for row in reader:
                message = field(row, positions.get("error_message"))
                sql = field(row, positions.get("sql_text"))
                match = ERROR_CODE.search(message)
                code = match.group(1) if match else NO_CODE
                code_counts[code] += 1
                # 同组内按记录抽样，重复内容也有独立的抽样机会。
                samples = samples_by_code.setdefault(code, [])
                if len(samples) < 3:
                    samples.append((code, sql, message))
                else:
                    index = random.randrange(code_counts[code])
                    if index < 3:
                        samples[index] = (code, sql, message)

                # 记录中每个成功提取的列名都计数，包括重复记录和无错误码记录。
                column_counts.update(UNKNOWN_COLUMN.findall(message))
    except (OSError, UnicodeError, csv.Error) as error:
        raise SystemExit(f"读取 raw_errors.csv 失败：{error}") from error

    total = sum(code_counts.values())
    ranked_codes = code_counts.most_common()

    try:
        write_csv(
            "out_1_all_codes.csv",
            ("MySQL错误码", "报错次数", "占比"),
            ((code, count, f"{count / total:.2%}") for code, count in ranked_codes),
        )
        write_csv(
            "out_2_unknown_columns.csv",
            ("错误列名", "出现次数"),
            column_counts.most_common(),
        )

        write_csv(
            "out_3_typical_samples.csv",
            ("MySQL错误码", "sql_text", "error_message"),
            (sample for code, _ in ranked_codes[:3] for sample in samples_by_code[code]),
        )
    except (OSError, csv.Error) as error:
        raise SystemExit(f"写入分析结果失败：{error}") from error

    print(f"读取到的原始数据总条数：{total}")
    print("Top 5 错误码统计：")
    for code, count in ranked_codes[:5]:
        print(f"  {code}：{count} 条（{count / total:.2%}）")


if __name__ == "__main__":
    main()
