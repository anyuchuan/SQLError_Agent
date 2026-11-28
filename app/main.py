from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .diagnose import DiagnoseEngine


app = FastAPI(title="SQL 报错诊断智能体")
# 进程启动时读取一次知识库，各请求共用已编译的规则。
engine = DiagnoseEngine()


class DiagnoseRequest(BaseModel):
    """前端提交的请求体，允许暂时没有数据库报错文本。"""

    sql_text: str
    error_msg: str = ""


PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>SQL 报错诊断智能体</title>
  <style>
    * { box-sizing: border-box; }
    body { margin: 0; background: #f5f7fa; color: #172638; font: 16px/1.6 system-ui, sans-serif; }
    main { max-width: 720px; margin: 40px auto; padding: 0 20px; }
    form, dl { background: #fff; border: 1px solid #dce3ea; border-radius: 12px; padding: 20px; }
    label, dt { display: block; font-weight: 600; }
    textarea { width: 100%; margin: 6px 0 16px; padding: 10px; border: 1px solid #8394a8;
               border-radius: 6px; resize: vertical; font: 15px/1.5 monospace; }
    button { padding: 8px 20px; border: 0; border-radius: 6px; background: #174f8c;
             color: #fff; font: inherit; cursor: pointer; }
    button:disabled { opacity: .65; cursor: wait; }
    dd { margin: 0 0 12px; overflow-wrap: anywhere; }
    dd:last-child { margin-bottom: 0; }
  </style>
</head>
<body>
  <main>
    <h1>SQL 报错诊断智能体</h1>
    <form id="diagnose-form">
      <label for="sql">SQL 语句</label>
      <textarea id="sql" rows="6" required spellcheck="false"></textarea>
      <label for="error">数据库报错（可选）</label>
      <textarea id="error" rows="3" spellcheck="false"></textarea>
      <button type="submit">诊断</button>
    </form>
    <p id="status" role="status"></p>
    <dl id="result" aria-label="诊断结果" hidden></dl>
  </main>
  <script>
    const form = document.querySelector("#diagnose-form");
    const button = form.querySelector("button");
    const statusMessage = document.querySelector("#status");
    const result = document.querySelector("#result");

    form.addEventListener("submit", async (event) => {
      // 拦截表单默认提交，留在当前页面并通过同源 API 发送 JSON。
      event.preventDefault();
      const sql = document.querySelector("#sql").value;
      result.hidden = true;
      if (!sql.trim()) {
        statusMessage.textContent = "请输入 SQL 语句。";
        return;
      }

      // 等待服务器响应时禁用按钮，同时用状态区反馈进度。
      button.disabled = true;
      statusMessage.textContent = "正在诊断…";
      try {
        const response = await fetch("/api/diagnose", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            sql_text: sql,
            error_msg: document.querySelector("#error").value
          })
        });
        // fetch 收到 HTTP 错误响应时仍会完成，需要显式检查状态码。
        if (!response.ok) throw new Error(`诊断请求失败（HTTP ${response.status}）。`);
        const data = await response.json();

        const fields = [
          ["translation", "报错解读"], ["location", "问题位置"],
          ["concept", "相关概念"], ["guidance", "修正指引"]
        ];
        result.replaceChildren();
        for (const [key, title] of fields) {
          const term = document.createElement("dt");
          const detail = document.createElement("dd");
          term.textContent = title;
          // 结果可能含有用户输入的 SQL 片段，用纯文本渲染。
          detail.textContent = data[key];
          result.append(term, detail);
        }
        result.hidden = false;
        statusMessage.textContent = "诊断完成。";
      } catch (error) {
        statusMessage.textContent = error.message || "请求失败，请重试。";
      } finally {
        button.disabled = false;
      }
    });
  </script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    """返回内嵌页面，无需独立前端服务。"""
    return PAGE


@app.post("/api/diagnose")
def diagnose(request: DiagnoseRequest) -> dict[str, str]:
    """将已校验的请求交给本地规则引擎。"""
    return engine.run(request.sql_text, request.error_msg)
