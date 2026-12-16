# MARE V0.2 — Multi-Agent Research Engine

用于研究大语言模型多智能体协作、复杂任务规划、并行执行、独立验证和报告生成的可运行原型。

## V0.2能力
- Planner、Researcher、Analyst、Verifier、Reporter五个专业Agent。
- Researcher与Analyst支持并行协作，也可切换顺序执行作为实验对照。
- 单Agent失败重试（0—3次），记录状态、尝试次数与耗时。
- 任务级状态、失败Agent列表、端到端耗时及API Token usage记录。
- MiniMax OpenAI兼容接口配置、离线演示模式、Markdown报告导出。

## 本地运行
要求 Python 3.10+

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --reload
```
浏览器打开 http://127.0.0.1:8000 。

## 配置MiniMax
1. 在MiniMax开放平台创建API Key。
2. 页面右侧模型设置中填写API Key、模型名称和Base URL。
3. 默认Base URL为 `https://api.minimaxi.com/v1`；模型名称和接口地址以账号控制台及官方文档为准。
4. 点击保存后发起一个短任务测试。API Key仅保存在后端进程内存，重启后需重新配置。

也可使用环境变量 `MINIMAX_API_KEY`、`MINIMAX_MODEL`、`MINIMAX_BASE_URL`。

## 研究模式
- 并行协作：Planner完成后，Researcher和Analyst并行执行，再交由Verifier与Reporter。
- 顺序执行：Researcher完成后再执行Analyst，可用于对照实验。
- 离线演示：仅演示流程，不调用模型，不产生真实研究结果或实验数据。

## 安全与局限
- 不要将API Key提交到GitHub或发到聊天中。
- 当前未实现登录、数据库、速率限制、持久化密钥管理和生产级安全，不应直接公开部署。
- Researcher没有联网检索能力；外部事实必须标注待核验。
- 当前是受控Agent工作流原型，不应描述为完全自治Agent平台。
- 实验数据必须来自真实重复运行与可复现记录，不得把演示数据当作研究结论。
