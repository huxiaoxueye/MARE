from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
import os, time, uuid, asyncio
import httpx

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(APP_DIR)
app = FastAPI(title="MARE - Multi-Agent Research Engine", version="0.2.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

class TaskRequest(BaseModel):
    task: str = Field(min_length=8, max_length=5000)
    model: Optional[str] = None
    use_mock: bool = False
    workflow_mode: str = Field(default="parallel", pattern="^(parallel|sequential)$")
    max_retries: int = Field(default=1, ge=0, le=3)

class ConfigRequest(BaseModel):
    api_key: str = Field(min_length=1)
    model: str = "MiniMax-M2.5"
    base_url: str = "https://api.minimaxi.com/v1"

CONFIG = {
    "api_key": os.getenv("MINIMAX_API_KEY", ""),
    "model": os.getenv("MINIMAX_MODEL", "MiniMax-M2.5"),
    "base_url": os.getenv("MINIMAX_BASE_URL", "https://api.minimaxi.com/v1")
}
TASKS: Dict[str, Any] = {}

@app.get("/api/health")
def health():
    return {"status": "ok", "version": "0.2.0", "api_key_configured": bool(CONFIG["api_key"])}

@app.get("/api/config")
def get_config():
    return {"configured": bool(CONFIG["api_key"]), "model": CONFIG["model"], "base_url": CONFIG["base_url"]}

@app.post("/api/config")
def set_config(req: ConfigRequest):
    CONFIG.update(req.model_dump())
    return {"ok": True, "configured": True, "model": CONFIG["model"], "base_url": CONFIG["base_url"], "note": "当前配置仅保存在服务进程内存中；正式部署应使用环境变量或安全密钥管理。"}

async def call_model(messages: List[dict], model: Optional[str] = None):
    if not CONFIG["api_key"]:
        raise HTTPException(400, "尚未配置 MiniMax API Key。请先在模型设置中填写，或启用演示模式。")
    base = CONFIG["base_url"].rstrip("/")
    url = base + "/chat/completions"
    headers = {"Authorization": f"Bearer {CONFIG['api_key']}", "Content-Type": "application/json"}
    payload = {"model": model or CONFIG["model"], "messages": messages, "temperature": 0.2}
    async with httpx.AsyncClient(timeout=120) as client:
        try:
            r = await client.post(url, headers=headers, json=payload)
            r.raise_for_status()
            data = r.json()
            return data["choices"][0]["message"]["content"], data.get("usage", {})
        except httpx.HTTPStatusError as e:
            detail = e.response.text[:1200]
            raise RuntimeError(f"MiniMax API HTTP {e.response.status_code}: {detail}")
        except Exception as e:
            raise RuntimeError(f"模型调用失败：{str(e)}")

AGENT_SPECS = {
    "planner": ("任务规划 Agent", "你是任务规划专家。将用户任务拆成4至7个子任务，输出结构化计划，包含目标、步骤、每步所需证据、完成标准和依赖关系。明确哪些步骤可并行。不要编造事实。"),
    "researcher": ("资料研究 Agent", "你是严谨的研究员。依据任务和计划，整理需要核实的事实、关键概念、证据类型与资料缺口。没有外部检索工具时，明确标记待核实，绝不编造来源、网址或数据。"),
    "analyst": ("综合分析 Agent", "你是独立分析专家。依据任务和计划构建逻辑分析，区分已知事实、推断和未知信息，指出假设、反例及结论依据。不要伪造数据。"),
    "verifier": ("独立验证 Agent", "你是独立审查员。检查研究与分析中的逻辑跳跃、未经证实事实、遗漏、偏差和过度确定表述。输出问题清单、严重程度、修订建议及是否可通过。不能确认的内容标注待验证。"),
    "reporter": ("报告生成 Agent", "你是研究报告编辑。综合前序结果，生成结构化报告，包含摘要、方法、证据与分析、验证结果、局限、结论和下一步实验。不得把建议或假设写成已验证事实。")
}

async def run_agent(key: str, task: str, context: str, req: TaskRequest):
    name, system = AGENT_SPECS[key]
    if req.use_mock:
        await asyncio.sleep(0.12)
        content = (f"【离线演示】{name}已完成模拟步骤。\n研究任务：{task[:180]}\n\n"
                   "此内容为流程演示，不是模型生成的研究结论，也不是实验数据。真实运行需配置MiniMax API。")
        return {"agent": key, "name": name, "content": content, "usage": {}, "status": "completed", "attempts": 1, "duration_seconds": 0.12}
    messages = [
        {"role": "system", "content": system + "\n研究诚信要求：严禁伪造数据、论文、网址、引用或实验结果；明确区分事实、推断与待核验事项。"},
        {"role": "user", "content": f"研究任务：\n{task}\n\n已有上下文：\n{context or '无'}"}
    ]
    last_error = None
    started = time.time()
    for attempt in range(req.max_retries + 1):
        try:
            content, usage = await call_model(messages, req.model)
            return {"agent": key, "name": name, "content": content, "usage": usage,
                    "status": "completed", "attempts": attempt + 1,
                    "duration_seconds": round(time.time() - started, 2)}
        except Exception as e:
            last_error = str(e)
            if attempt < req.max_retries:
                await asyncio.sleep(0.8 * (attempt + 1))
    return {"agent": key, "name": name, "content": f"执行失败：{last_error}", "usage": {},
            "status": "failed", "attempts": req.max_retries + 1,
            "duration_seconds": round(time.time() - started, 2), "error": last_error}

@app.post("/api/tasks")
async def run_task(req: TaskRequest):
    task_id = str(uuid.uuid4())[:8]
    started = time.time()
    outputs = []
    total_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    planner = await run_agent("planner", req.task, "", req)
    outputs.append(planner)
    if planner["status"] != "completed":
        raise HTTPException(502, "Planner Agent执行失败：" + planner["content"])
    plan_context = "任务计划：\n" + planner["content"]

    if req.workflow_mode == "parallel":
        research, analysis = await asyncio.gather(
            run_agent("researcher", req.task, plan_context, req),
            run_agent("analyst", req.task, plan_context, req)
        )
    else:
        research = await run_agent("researcher", req.task, plan_context, req)
        analysis = await run_agent("analyst", req.task, plan_context + "\n资料研究：\n" + research["content"], req)
    outputs.extend([research, analysis])

    verification_context = (plan_context + "\n资料研究：\n" + research["content"] +
                            "\n综合分析：\n" + analysis["content"])
    verifier = await run_agent("verifier", req.task, verification_context, req)
    outputs.append(verifier)

    report_context = verification_context + "\n独立验证：\n" + verifier["content"]
    reporter = await run_agent("reporter", req.task, report_context, req)
    outputs.append(reporter)

    for output in outputs:
        usage = output.get("usage") or {}
        for key in total_usage:
            total_usage[key] += int(usage.get(key, 0) or 0)

    failed = [o["agent"] for o in outputs if o["status"] != "completed"]
    result = {
        "id": task_id, "task": req.task, "outputs": outputs, "usage": total_usage,
        "duration_seconds": round(time.time() - started, 2),
        "created_at": time.strftime('%Y-%m-%d %H:%M:%S'),
        "workflow_mode": req.workflow_mode, "retry_limit": req.max_retries,
        "status": "completed" if not failed else "partial_failure",
        "failed_agents": failed,
        "execution_note": "研究与分析阶段并行执行" if req.workflow_mode == "parallel" else "按顺序执行"
    }
    TASKS[task_id] = result
    return result

@app.get("/api/tasks")
def list_tasks():
    return list(TASKS.values())[::-1]

@app.get("/api/tasks/{task_id}")
def get_task(task_id: str):
    if task_id not in TASKS:
        raise HTTPException(404, "任务不存在")
    return TASKS[task_id]

app.mount("/", StaticFiles(directory=os.path.join(ROOT_DIR, "frontend"), html=True), name="frontend")
