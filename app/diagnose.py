import json
import re
from pathlib import Path


KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge"

# 遮住常见 SQL 字符串、引用标识符和注释，同时保留字符偏移与换行。
# 遮罩用非空白字符，防止规则跨过被遮住的内容把两段 SQL 误当成相邻。
IGNORED_SQL = re.compile(
    r"""'(?:''|[^'])*'|"(?:""|[^"])*"|`(?:``|[^`])*`|--[^\r\n]*|/\*[\s\S]*?\*/"""
)


class DiagnoseEngine:
    def __init__(self) -> None:
        # 用源码位置定位知识库，避免依赖进程的当前工作目录。
        with (KNOWLEDGE_DIR / "schema.json").open(encoding="utf-8") as file:
            self.schema = json.load(file)
        with (KNOWLEDGE_DIR / "rules.json").open(encoding="utf-8") as file:
            rules = json.load(file)
        self.rules = [(re.compile(rule["regex"], re.IGNORECASE), rule) for rule in rules]

    def run(self, sql_text: str, error_msg: str) -> dict[str, str]:
        # 用 SQL 原文作为规则证据。报错文本可能包含本地化标点，
        # 仅用它判断兜底时是否需要提醒用户补充数据库原始报错。
        masked_sql = IGNORED_SQL.sub(
            lambda match: re.sub(r"[^\r\n]", "~", match.group()), sql_text
        )
        for pattern, rule in self.rules:
            match = pattern.search(masked_sql)
            if match is None:
                continue

            start, end = match.span()
            return {
                "translation": rule["translation"],
                "location": rule["location"].format(
                    line=sql_text.count("\n", 0, start) + 1,
                    column=start - sql_text.rfind("\n", 0, start),
                    match=repr(sql_text[start:end]),
                ),
                "concept": rule["concept"],
                "guidance": rule["guidance"],
            }

        # 规则库没有命中时，避免编造原因、位置或修复方案。
        return {
            "translation": "未知错误，当前规则库未命中。",
            "location": "现有规则无法定位错误。",
            "concept": "本地规则只覆盖已收录的错误模式。",
            "guidance": (
                "请查看数据库原始报错中的错误码和行号。"
                if error_msg.strip()
                else "请补充数据库返回的完整报错。"
            ),
        }
