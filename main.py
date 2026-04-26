# -*- coding: utf-8 -*-
import os
import json
import hmac
import hashlib
import secrets
import sys
import threading
import uuid
import re
import io
import mimetypes
import ast
import operator
import base64
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from openai import OpenAI
from dotenv import load_dotenv
from pypdf import PdfReader
from docx import Document
from PIL import Image
import httpx
import anyio
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

# 載入環境變數
load_dotenv()

APP_VERSION = "2.0.0"

app = FastAPI(title="Personal ChatGPT Web App", version=APP_VERSION)

# CORS 設定
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 檢查 API Key
groq_api_key = os.getenv("GROQ_API_KEY")
if not groq_api_key:
    raise ValueError("GROQ_API_KEY not found in environment variables. Please set it in .env file.")
openai_api_key = os.getenv("OPENAI_API_KEY")
gemini_api_key = os.getenv("GEMINI_API_KEY")

# 初始化 Groq 客戶端
client = OpenAI(
    api_key=groq_api_key,
    base_url="https://api.groq.com/openai/v1"
)

audio_client = OpenAI(api_key=openai_api_key) if openai_api_key else None

DATA_DIR = Path("data")
USERS_FILE = DATA_DIR / "users.json"
MEMORY_DIR = DATA_DIR / "memories"

# 支援的模型
AVAILABLE_MODELS = [
    {"name": "llama-3.3-70b-versatile", "display_name": "Llama 3.3 70B"},
    {"name": "llama-3.1-8b-instant", "display_name": "Llama 3.1 8B (Fast)"},
    {"name": "gemini-2.5-flash", "display_name": "Gemini 2.5 Flash"}
]

MODEL_CAPABILITIES = {
    "llama-3.3-70b-versatile": {
        "provider": "groq",
        "supports_image": False,
        "supports_audio": False,
        "strengths": {"code", "math", "analysis", "documents", "longform"},
        "latency_tier": 2,
        "cost_tier": 2,
    },
    "llama-3.1-8b-instant": {
        "provider": "groq",
        "supports_image": False,
        "supports_audio": False,
        "strengths": {"fast_qa", "shortform"},
        "latency_tier": 1,
        "cost_tier": 1,
    },
    "gemini-2.5-flash": {
        "provider": "gemini",
        "supports_image": True,
        "supports_audio": True,
        "strengths": {"creative", "multimodal", "ocr", "audio_understanding", "shortform"},
        "latency_tier": 1,
        "cost_tier": 1,
    },
}

AUTO_MODEL_OPTION = {
    "name": "auto",
    "display_name": "Auto Select",
    "description": "根據問題與附件內容自動選擇模型",
}

# Pydantic 模型
class Message(BaseModel):
    role: str = Field(default="user", description="訊息角色: user/assistant")
    content: str = Field(default="", description="訊息內容")

class AttachmentInput(BaseModel):
    type: str = Field(default="attachment", description="附件類型")
    name: str = Field(default="unknown", description="附件名稱")
    mime_type: str = Field(default="application/octet-stream", description="MIME 類型")
    extracted_text: str = Field(default="", description="擷取出的文字內容")
    summary: str = Field(default="", description="附件摘要")

class ChatRequest(BaseModel):
    model: str = Field(default="llama-3.3-70b-versatile", description="使用的模型")
    system_prompt: str = Field(default="You are a helpful assistant.", description="系統提示")
    messages: List[Message] = Field(default=[], description="聊天歷史")
    temperature: float = Field(default=0.7, ge=0.0, le=2.0, description="溫度參數")
    max_tokens: int = Field(default=1024, ge=1, le=4096, description="最大 token 數")
    top_p: float = Field(default=1.0, ge=0.0, le=1.0, description="Top-p 參數")
    username: Optional[str] = Field(default=None, description="用戶名稱（用於長期記憶）")
    attachments: List[AttachmentInput] = Field(default=[], description="本次訊息的附件")
    use_tools: bool = Field(default=True, description="是否啟用內建工具")

class AddMemoryRequest(BaseModel):
    content: str = Field(..., description="要記住的內容")
    importance: int = Field(default=5, ge=1, le=10, description="重要性 1-10")
    tags: List[str] = Field(default_factory=list, description="記憶標籤")

class UpdateMemoryRequest(BaseModel):
    content: str = Field(..., description="要記住的內容")
    importance: int = Field(default=5, ge=1, le=10, description="重要性 1-10")
    tags: List[str] = Field(default_factory=list, description="記憶標籤")

class ExecuteToolRequest(BaseModel):
    tool_name: str = Field(..., description="工具名稱")
    arguments: Dict[str, str] = Field(default_factory=dict, description="工具參數")

class ExportChatRequest(BaseModel):
    room_title: str = Field(..., description="聊天室標題")
    messages: List[Dict] = Field(default_factory=list, description="聊天室訊息")
    format: str = Field(default="markdown", description="導出格式: markdown/json")
    username: Optional[str] = Field(default=None, description="用戶名稱")

class ExportBackupRequest(BaseModel):
    username: str = Field(..., description="用戶名稱")
    data: Dict = Field(default_factory=dict, description="前端備份資料")

class ImportBackupRequest(BaseModel):
    username: str = Field(..., description="用戶名稱")
    backup_data: str = Field(..., description="base64 編碼的備份資料")

class BatchDeleteMemoriesRequest(BaseModel):
    memory_ids: List[str] = Field(default_factory=list, description="要刪除的記憶 ID")

class RegisterRequest(BaseModel):
    username: str = Field(..., description="登入帳號")
    nickname: str = Field(..., description="顯示暱稱")
    password: str = Field(..., min_length=6, description="登入密碼")

class LoginRequest(BaseModel):
    username: str = Field(..., description="登入帳號")
    password: str = Field(..., description="登入密碼")

def normalize_username(username: str) -> str:
    return username.strip().casefold()

def hash_password(password: str, salt: str) -> str:
    password_bytes = password.encode("utf-8")
    salt_bytes = salt.encode("utf-8")
    digest = hashlib.pbkdf2_hmac("sha256", password_bytes, salt_bytes, 120000)
    return digest.hex()

def verify_password(password: str, salt: str, expected_hash: str) -> bool:
    actual_hash = hash_password(password, salt)
    return hmac.compare_digest(actual_hash, expected_hash)

def load_users() -> Dict[str, Dict[str, str]]:
    if not USERS_FILE.exists():
        return {}

    try:
        raw_data = json.loads(USERS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}

    if not isinstance(raw_data, dict):
        return {}

    users: Dict[str, Dict[str, str]] = {}
    for username, record in raw_data.items():
        if not isinstance(record, dict):
            continue

        normalized_username = normalize_username(record.get("username", username))
        nickname = str(record.get("nickname", "")).strip()
        password_hash = str(record.get("password_hash", "")).strip()
        salt = str(record.get("salt", "")).strip()

        if not normalized_username or not nickname or not password_hash or not salt:
            continue

        users[normalized_username] = {
            "username": normalized_username,
            "nickname": nickname,
            "password_hash": password_hash,
            "salt": salt,
        }

    return users

def save_users(users: Dict[str, Dict[str, str]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    USERS_FILE.write_text(
        json.dumps(users, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

# ─── Token 估算 ──────────────────────────────────────────────────────────────

def estimate_tokens(text: str) -> int:
    """簡單 token 估算：約 1 token = 4 個英文字符或 1.5 個中文字"""
    if not text:
        return 0
    chinese_count = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
    other_count = len(text) - chinese_count
    return (chinese_count + 2) // 3 + other_count // 4

def count_messages_tokens(messages: List[Dict[str, str]], system_prompt: str = "") -> int:
    """計算訊息列表的總 token 數"""
    total = estimate_tokens(system_prompt)
    for msg in messages:
        content = msg.get("content", "")
        total += estimate_tokens(content) + 4  # 每條訊息額外 4 tokens 的開銷
    return total

def parse_iso_datetime(value: str) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None

# ─── 長期記憶 (Long-term Memory) ───────────────────────────────────────────

STOPWORDS = {
    # 英文
    'the','is','are','was','were','a','an','and','or','but','in','on','at',
    'to','for','of','with','by','i','you','he','she','it','we','they',
    'my','your','his','her','our','their','what','how','why','when','where',
    'do','did','does','have','has','had','be','been','being','can','could',
    'will','would','should','may','might','this','that','these','those',
    # 中文停用詞
    '的','了','是','在','我','你','他','她','它','們','這','那','有','不',
    '也','很','就','都','和','與','或','但','如果','因為','所以','可以',
    '我們','你們','他們','什麼','怎麼','為什麼','嗎','呢','吧','啊',
}

def extract_keywords(text: str) -> List[str]:
    """從文字中提取關鍵字（移除停用詞）"""
    words = re.findall(r'[a-zA-Z]{2,}|[\u4e00-\u9fff]+', text.lower())
    result = []
    for w in words:
        if w not in STOPWORDS:
            # 中文：拆成單字和雙字詞
            if re.match(r'[\u4e00-\u9fff]+', w):
                result.extend(list(w))           # 單字
                result.extend(w[i:i+2] for i in range(len(w)-1))  # 雙字詞
            else:
                result.append(w)
    return list(set(result))

def _memory_file(username: str) -> Path:
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    return MEMORY_DIR / f"{username}.json"

def load_memory_vault(username: str) -> List[Dict]:
    """載入指定用戶的記憶庫"""
    path = _memory_file(username)
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []

def save_memory_vault(username: str, memories: List[Dict]) -> None:
    """儲存指定用戶的記憶庫"""
    _memory_file(username).write_text(
        json.dumps(memories, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

def build_attachment_memory_content(analysis: Dict[str, str]) -> str:
    file_name = analysis.get("name", "unknown")
    attachment_type = analysis.get("type", "attachment")
    summary = sanitize_extracted_text(analysis.get("summary", ""), 240)
    extracted_text = sanitize_extracted_text(analysis.get("extracted_text", ""), 300)

    lines = [f"[附件記憶] ({attachment_type}) {file_name}"]
    if summary:
        lines.append(f"摘要：{summary}")
    if extracted_text:
        lines.append(f"內容重點：{extracted_text}")
    return "\n".join(lines)

def auto_save_attachment_memory(username: str, analysis: Dict[str, str]) -> Optional[Dict]:
    normalized_username = normalize_username(username)
    if not normalized_username:
        return None

    memory_content = build_attachment_memory_content(analysis)
    if memory_content.strip() == "":
        return None

    memories = load_memory_vault(normalized_username)
    new_memory = {
        "id": str(uuid.uuid4()),
        "content": memory_content,
        "keywords": extract_keywords(memory_content),
        "importance": 7,
        "created_at": datetime.now().isoformat(),
        "source": "attachment_upload",
        "attachment_name": analysis.get("name", "unknown"),
        "attachment_type": analysis.get("type", "unknown"),
    }
    memories.append(new_memory)
    save_memory_vault(normalized_username, memories)
    return new_memory

def search_memories(username: str, query: str, top_k: int = 5) -> List[Dict]:
    """
    在記憶庫中搜尋與 query 相關的記憶。
    以關鍵字重疊數計分，回傳前 top_k 筆（依 score × importance 降冪）。
    """
    memories = load_memory_vault(username)
    if not memories:
        return []

    query_kws = set(extract_keywords(query))
    scored = []
    for m in memories:
        mem_kws = set(m.get("keywords", []))
        overlap = len(query_kws & mem_kws)
        if overlap > 0:
            score = overlap * m.get("importance", 5)
            scored.append((score, m))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [m for _, m in scored[:top_k]]

def build_system_prompt_with_memory(base_prompt: str, username: Optional[str], query: str) -> str:
    """
    在處理 User Input 之前先檢索記憶，
    若有相關歷史則加入 System Prompt 的 [Context] 區塊。
    """
    if not username:
        return base_prompt

    relevant = search_memories(username, query)
    if not relevant:
        return base_prompt

    context_lines = "\n".join(f"- {m['content']}" for m in relevant)
    return f"{base_prompt}\n\n[Context - Long-term Memory]\n{context_lines}"

def sanitize_extracted_text(text: str, limit: int = 2500) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit] + "..."

def summarize_attachment_context(attachment: AttachmentInput) -> str:
    parts = [f"type={attachment.type}", f"name={attachment.name}"]
    if attachment.summary:
        parts.append(f"summary={attachment.summary}")
    if attachment.extracted_text:
        parts.append(f"text={sanitize_extracted_text(attachment.extracted_text, 1200)}")
    return " | ".join(parts)

def build_attachment_context(attachments: List[AttachmentInput]) -> str:
    if not attachments:
        return ""
    context_lines = [f"- {summarize_attachment_context(attachment)}" for attachment in attachments]
    return "[Attachment Context]\n" + "\n".join(context_lines)

def analyze_query_features(query: str, attachments: List[AttachmentInput]) -> Dict[str, object]:
    lowered_query = query.lower()
    attachment_types = {attachment.type for attachment in attachments}

    intent = "general"
    if any(keyword in lowered_query for keyword in ["code", "python", "javascript", "bug", "debug", "程式", "程式碼", "演算法"]):
        intent = "code"
    elif any(keyword in lowered_query for keyword in ["數學", "計算", "方程", "math", "equation", "calculate", "proof"]):
        intent = "math"
    elif any(keyword in lowered_query for keyword in ["故事", "文案", "創意", "詩", "短詩", "寫作", "短文", "文章", "poem", "story", "creative", "rewrite"]):
        intent = "creative"
    elif "document" in attachment_types:
        intent = "document"

    requires_multimodal = bool(attachment_types & {"image", "audio"})
    short_query = len(query.split()) <= 12
    language = "zh" if re.search(r"[\u4e00-\u9fff]", query) else "en"

    return {
        "intent": intent,
        "attachment_types": attachment_types,
        "requires_multimodal": requires_multimodal,
        "short_query": short_query,
        "language": language,
        "query_length": len(query.split()),
    }

def score_model(model_name: str, features: Dict[str, object]) -> (int, List[str]):
    profile = MODEL_CAPABILITIES[model_name]
    score = 0
    reasons: List[str] = []

    intent = features["intent"]
    attachment_types = features["attachment_types"]
    requires_multimodal = features["requires_multimodal"]
    short_query = features["short_query"]

    if requires_multimodal:
        if ("image" in attachment_types and profile["supports_image"]) or ("audio" in attachment_types and profile["supports_audio"]):
            score += 6
            reasons.append("supports multimodal attachments")
        else:
            score -= 5
            reasons.append("limited multimodal support")

    if intent == "code":
        if "code" in profile["strengths"]:
            score += 5
            reasons.append("strong for code tasks")
    elif intent == "math":
        if "math" in profile["strengths"]:
            score += 5
            reasons.append("strong for math tasks")
    elif intent == "creative":
        if "creative" in profile["strengths"]:
            score += 5
            reasons.append("strong for creative writing")
    elif intent == "document":
        if "documents" in profile["strengths"] or "multimodal" in profile["strengths"]:
            score += 4
            reasons.append("handles document-style context well")
    else:
        if short_query and "fast_qa" in profile["strengths"]:
            score += 4
            reasons.append("optimized for short questions")
        elif not short_query and "longform" in profile["strengths"]:
            score += 3
            reasons.append("better for longer responses")

    if short_query and profile["latency_tier"] == 1:
        score += 2
        reasons.append("low latency")

    if not short_query and profile["latency_tier"] > 1:
        score += 1
        reasons.append("acceptable latency for deeper tasks")

    if profile["provider"] == "gemini" and not gemini_api_key:
        score -= 100
        reasons.append("Gemini key unavailable")

    return score, reasons

def choose_model_for_request(query: str, attachments: List[AttachmentInput]) -> Dict[str, object]:
    features = analyze_query_features(query, attachments)
    candidates = []

    for model in AVAILABLE_MODELS:
        model_name = model["name"]
        score, reasons = score_model(model_name, features)
        candidates.append({
            "name": model_name,
            "score": score,
            "reasons": reasons,
        })

    candidates.sort(key=lambda item: item["score"], reverse=True)
    winner = candidates[0]
    route_reason = (
        f"intent={features['intent']}; attachments={','.join(sorted(features['attachment_types'])) or 'none'}; "
        f"selected={winner['name']}; reasons={', '.join(winner['reasons'][:3]) or 'best score'}"
    )
    return {
        "model_name": winner["name"],
        "route_reason": route_reason,
        "scores": candidates,
        "features": features,
    }

SAFE_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

BUILTIN_TOOLS = [
    {
        "name": "calculator",
        "description": "安全計算數學表達式",
        "arguments": ["expression"],
    },
    {
        "name": "current_time",
        "description": "取得目前本地日期與時間",
        "arguments": [],
    },
    {
        "name": "memory_search",
        "description": "搜尋目前使用者的長期記憶",
        "arguments": ["query", "username"],
    },
]

# MCP Tools (Model Context Protocol)
MCP_TOOL_FALLBACKS = [
    {
        "name": "read_file",
        "description": "讀取檔案內容（限於 /home/xinya/生成式AI/生成式HW1 目錄）",
        "arguments": ["file_path"],
    },
    {
        "name": "list_directory",
        "description": "列出目錄中的檔案和子目錄（限於 /home/xinya/生成式AI/生成式HW1 目錄）",
        "arguments": ["directory_path"],
    },
    {
        "name": "fetch_url",
        "description": "從 URL 獲取網頁內容（支援 HTTP/HTTPS）",
        "arguments": ["url"],
    },
    {
        "name": "write_file",
        "description": "寫入內容到檔案（限於 /home/xinya/生成式AI/生成式HW1 目錄，用於日誌/筆記）",
        "arguments": ["file_path", "content"],
    },
]

MCP_TOOL_NAMES = {tool["name"] for tool in MCP_TOOL_FALLBACKS}

def evaluate_math_expression(expression: str) -> float:
    def _eval(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.Num):
            return node.n
        if isinstance(node, ast.BinOp) and type(node.op) in SAFE_OPERATORS:
            return SAFE_OPERATORS[type(node.op)](_eval(node.left), _eval(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in SAFE_OPERATORS:
            return SAFE_OPERATORS[type(node.op)](_eval(node.operand))
        raise ValueError("Unsupported expression")

    parsed = ast.parse(expression, mode="eval")
    return _eval(parsed.body)

def detect_math_expression(query: str) -> Optional[str]:
    direct = query.strip().replace("=", "")
    if re.fullmatch(r"[\d\s\+\-\*\/\(\)\.\%]+", direct) and any(ch.isdigit() for ch in direct):
        return direct

    match = re.search(r"([\d\s\+\-\*\/\(\)\.\%]{3,})", query)
    if match and any(ch.isdigit() for ch in match.group(1)):
        return match.group(1).strip()
    return None

def parse_write_file_intent(query: str) -> Optional[Dict[str, str]]:
    patterns = [
        r"^\s*(?:write|save|create\s+file)\s+(?:file\s+)?(?P<file_path>[^\s]+)\s*(?P<content>.*)$",
        r"^\s*寫入\s*(?:檔案|文件)?\s*(?P<file_path>[^\s]+)\s*(?P<content>.*)$",
        r"^\s*儲存\s*(?:檔案|文件)?\s*(?P<file_path>[^\s]+)\s*(?P<content>.*)$",
    ]
    for pattern in patterns:
        match = re.match(pattern, query, flags=re.IGNORECASE)
        if match:
            file_path = match.group("file_path").strip(" ,，。!?\n\t\r\"'")
            content = match.group("content").strip()
            if file_path:
                return {
                    "file_path": file_path,
                    "content": content or query,
                }
    return None

BASE_DIR = Path("/home/xinya/生成式AI/生成式HW1").resolve()
MCP_SERVER_SCRIPT = BASE_DIR / "mcp_server.py"

def _extract_mcp_call_result(result: object):
    content_items = getattr(result, "content", []) or []
    text_chunks = []
    for item in content_items:
        text_value = getattr(item, "text", None)
        if isinstance(text_value, str) and text_value.strip():
            text_chunks.append(text_value)

    if text_chunks:
        return "\n".join(text_chunks)

    structured_content = getattr(result, "structuredContent", None)
    if structured_content is not None:
        return structured_content

    return ""

async def _mcp_call_tool_async(tool_name: str, arguments: Dict[str, str]):
    if not MCP_SERVER_SCRIPT.exists():
        raise FileNotFoundError("MCP server script not found.")

    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(MCP_SERVER_SCRIPT)],
        cwd=str(BASE_DIR),
        env=os.environ.copy(),
    )

    async with stdio_client(server_params) as streams:
        async with ClientSession(*streams) as session:
            await session.initialize()
            result = await session.call_tool(tool_name, arguments=arguments)
            if getattr(result, "isError", False):
                raise RuntimeError(_extract_mcp_call_result(result) or f"MCP tool failed: {tool_name}")
            return _extract_mcp_call_result(result)

def execute_mcp_tool(tool_name: str, arguments: Dict[str, str]):
    result_box: Dict[str, object] = {}
    error_box: Dict[str, Exception] = {}

    def _runner():
        try:
            result_box["value"] = anyio.run(_mcp_call_tool_async, tool_name, arguments)
        except Exception as exc:
            error_box["error"] = exc

    worker = threading.Thread(target=_runner, daemon=True)
    worker.start()
    worker.join()

    if "error" in error_box:
        raise error_box["error"]
    return result_box.get("value", "")

async def _list_mcp_tools_async() -> List[Dict[str, object]]:
    if not MCP_SERVER_SCRIPT.exists():
        return []

    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(MCP_SERVER_SCRIPT)],
        cwd=str(BASE_DIR),
        env=os.environ.copy(),
    )

    async with stdio_client(server_params) as streams:
        async with ClientSession(*streams) as session:
            await session.initialize()
            tool_list = await session.list_tools()

    normalized = []
    for tool in tool_list.tools:
        input_schema = getattr(tool, "inputSchema", {}) or {}
        properties = input_schema.get("properties", {}) if isinstance(input_schema, dict) else {}
        normalized.append({
            "name": tool.name,
            "description": tool.description or "",
            "arguments": list(properties.keys()),
            "source": "mcp",
        })
    return normalized

def list_mcp_tools() -> List[Dict[str, object]]:
    try:
        return anyio.run(_list_mcp_tools_async)
    except Exception:
        return []

def execute_tool(tool_name: str, arguments: Dict[str, str]) -> Dict[str, object]:
    if tool_name == "calculator":
        expression = arguments.get("expression", "").strip()
        if not expression:
            raise ValueError("缺少 expression")
        result = evaluate_math_expression(expression)
        return {"tool_name": tool_name, "result": str(result), "arguments": {"expression": expression}}

    if tool_name == "current_time":
        now = datetime.now().isoformat(timespec="seconds")
        return {"tool_name": tool_name, "result": now, "arguments": {}}

    if tool_name == "memory_search":
        username = arguments.get("username", "").strip()
        query = arguments.get("query", "").strip()
        if not username or not query:
            raise ValueError("缺少 username 或 query")
        matches = search_memories(username, query)
        return {
            "tool_name": tool_name,
            "result": [memory["content"] for memory in matches],
            "arguments": {"username": username, "query": query},
        }

    if tool_name in MCP_TOOL_NAMES:
        result = execute_mcp_tool(tool_name, arguments)
        return {"tool_name": tool_name, "result": result, "arguments": arguments}

    raise ValueError(f"Unsupported tool: {tool_name}")

def detect_tool_calls(query: str, username: Optional[str]) -> List[Dict[str, Dict[str, str]]]:
    tool_calls: List[Dict[str, Dict[str, str]]] = []
    lowered_query = query.lower()
    directory_keywords = {"list", "directory", "dir", "ls", "目錄", "資料夾", "列出"}
    write_intent_keywords = ["write", "save", "記錄", "寫入", "create file"]
    is_write_intent = any(keyword in lowered_query for keyword in write_intent_keywords)

    expression = detect_math_expression(query)
    if expression and any(keyword in lowered_query for keyword in ["calculate", "math", "數學", "計算", "+", "-", "*", "/"]):
        tool_calls.append({"tool_name": "calculator", "arguments": {"expression": expression}})

    if any(keyword in lowered_query for keyword in ["time", "date", "今天", "現在", "幾點", "日期"]):
        tool_calls.append({"tool_name": "current_time", "arguments": {}})

    if username and any(keyword in lowered_query for keyword in ["記得", "喜好", "偏好", "remember", "memory"]):
        tool_calls.append({"tool_name": "memory_search", "arguments": {"query": query, "username": username}})

    # MCP Tools Detection
    if (not is_write_intent) and any(keyword in lowered_query for keyword in ["read", "open", "show", "看", "讀", "打開", "display", "file"]):
        for word in query.split():
            if word.endswith((".txt", ".md", ".py", ".json", ".html", ".css", ".js", ".sh")):
                tool_calls.append({"tool_name": "read_file", "arguments": {"file_path": word}})
                break

    if any(keyword in lowered_query for keyword in directory_keywords):
        path = "."
        tokens = [token.strip(" ,，。!?\n\t\r\"'") for token in query.split() if token.strip(" ,，。!?\n\t\r\"'")]

        # Prefer the first non-keyword token that appears after a directory keyword.
        for idx, token in enumerate(tokens):
            if token.lower() in directory_keywords:
                for candidate in tokens[idx + 1:]:
                    if candidate.lower() not in directory_keywords:
                        path = candidate
                        break
                if path != ".":
                    break

        # Fallback: choose the last non-keyword token in the whole sentence.
        if path == ".":
            for candidate in reversed(tokens):
                if candidate.lower() not in directory_keywords:
                    path = candidate
                    break

        tool_calls.append({"tool_name": "list_directory", "arguments": {"directory_path": path}})

    if any(keyword in lowered_query for keyword in ["fetch", "url", "download", "http", "website", "網站", "下載"]):
        for word in query.split():
            if word.startswith(("http://", "https://")):
                tool_calls.append({"tool_name": "fetch_url", "arguments": {"url": word}})
                break

    if is_write_intent:
        parsed_write = parse_write_file_intent(query)
        if parsed_write:
            tool_calls.append({"tool_name": "write_file", "arguments": parsed_write})
        else:
            tool_calls.append({"tool_name": "write_file", "arguments": {"file_path": "notes.txt", "content": query}})

    return tool_calls

def build_tool_context(query: str, username: Optional[str], use_tools: bool) -> List[Dict[str, object]]:
    if not use_tools:
        return []

    results: List[Dict[str, object]] = []
    for tool_call in detect_tool_calls(query, username):
        try:
            results.append(execute_tool(tool_call["tool_name"], tool_call["arguments"]))
        except Exception as exc:
            results.append({
                "tool_name": tool_call["tool_name"],
                "result": f"tool error: {exc}",
                "arguments": tool_call["arguments"],
            })
    return results

def format_tool_results(tool_results: List[Dict[str, object]]) -> str:
    if not tool_results:
        return ""
    lines = []
    for item in tool_results:
        lines.append(f"- {item['tool_name']}: {json.dumps(item['result'], ensure_ascii=False)}")
    return "[Tool Results]\n" + "\n".join(lines)

def generate_with_gemini(
    model_name: str,
    system_prompt: str,
    messages: List[Dict[str, str]],
    temperature: float,
    max_tokens: int,
) -> str:
    if not gemini_api_key:
        raise ValueError("GEMINI_API_KEY is not configured.")

    return generate_with_gemini_parts(
        model_name=model_name,
        system_prompt=system_prompt,
        user_parts=[],
        temperature=temperature,
        max_tokens=max_tokens,
        messages=messages,
    )

def generate_with_gemini_parts(
    model_name: str,
    system_prompt: str,
    user_parts: List[Dict],
    temperature: float,
    max_tokens: int,
    messages: Optional[List[Dict[str, str]]] = None,
) -> str:
    if not gemini_api_key:
        raise ValueError("GEMINI_API_KEY is not configured.")

    contents = []
    if messages:
        for message in messages:
            if message["role"] == "system":
                continue
            role = "user" if message["role"] == "user" else "model"
            contents.append({"role": role, "parts": [{"text": message["content"]}]})
    elif user_parts:
        contents.append({"role": "user", "parts": user_parts})

    if not contents:
        contents = [{"role": "user", "parts": [{"text": "Hi"}]}]

    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
            "thinkingConfig": {
                "thinkingBudget": 0,
            },
        },
    }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    response = httpx.post(url, params={"key": gemini_api_key}, json=payload, timeout=45.0)
    response.raise_for_status()
    response_data = response.json()

    candidates = response_data.get("candidates", [])
    if not candidates:
        return ""
    parts = candidates[0].get("content", {}).get("parts", [])
    return "".join(part.get("text", "") for part in parts if isinstance(part, dict)).strip()

def read_text_file(file_bytes: bytes) -> str:
    return file_bytes.decode("utf-8", errors="ignore")

def read_pdf_text(file_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(file_bytes))
    texts = []
    for page in reader.pages:
        texts.append(page.extract_text() or "")
    return "\n".join(texts)

def read_docx_text(file_bytes: bytes) -> str:
    document = Document(io.BytesIO(file_bytes))
    return "\n".join(paragraph.text for paragraph in document.paragraphs if paragraph.text.strip())

def describe_image(file_bytes: bytes) -> str:
    with Image.open(io.BytesIO(file_bytes)) as image:
        width, height = image.size
        mode = image.mode
        image_format = image.format or "unknown"
        dominant_source = image.convert("RGB").resize((1, 1)).getpixel((0, 0))
        orientation = "landscape" if width > height else "portrait" if height > width else "square"
    return (
        f"image format={image_format}, dimensions={width}x{height}, mode={mode}, "
        f"orientation={orientation}, dominant_rgb={dominant_source}"
    )

def analyze_image_locally(file_bytes: bytes) -> Dict[str, str]:
    summary = describe_image(file_bytes)
    extracted_text = (
        "Local image analysis only. "
        "No OCR or vision caption was generated, but the file metadata was extracted successfully."
    )
    return {
        "summary": summary,
        "extracted_text": extracted_text,
    }

def analyze_image_with_gemini(file_bytes: bytes, mime_type: str) -> Dict[str, str]:
    if not gemini_api_key:
        return analyze_image_locally(file_bytes)

    encoded_image = base64.b64encode(file_bytes).decode("ascii")
    try:
        text = generate_with_gemini_parts(
            model_name="gemini-2.5-flash",
            system_prompt="You are a precise multimodal assistant.",
            user_parts=[
                {
                    "text": (
                        "Analyze this image for a chat assistant. "
                        "Describe key objects, scene context, and extract visible text (OCR) if present. "
                        "Respond in Traditional Chinese."
                    )
                },
                {
                    "inline_data": {
                        "mime_type": mime_type,
                        "data": encoded_image,
                    }
                },
            ],
            temperature=0.2,
            max_tokens=500,
        )
        summary = sanitize_extracted_text(text or "Gemini image analysis returned no content.", 1200)
        return {
            "summary": summary,
            "extracted_text": summary,
        }
    except Exception:
        return analyze_image_locally(file_bytes)

def analyze_image_with_openai(file_bytes: bytes, mime_type: str) -> Dict[str, str]:
    if not audio_client:
        return analyze_image_locally(file_bytes)

    encoded_image = base64.b64encode(file_bytes).decode("ascii")
    data_url = f"data:{mime_type};base64,{encoded_image}"

    try:
        response = audio_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Analyze this image for a chat assistant. "
                                "Return a concise visual summary and mention any visible text."
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": data_url},
                        },
                    ],
                }
            ],
            max_tokens=300,
        )
        content = response.choices[0].message.content if response.choices else ""
        summary = sanitize_extracted_text(content or "OpenAI image analysis returned no content.", 800)
        return {
            "summary": summary,
            "extracted_text": summary,
        }
    except Exception:
        return analyze_image_locally(file_bytes)

async def transcribe_audio_upload(upload: UploadFile, file_bytes: bytes) -> str:
    if not audio_client:
        return ""

    file_stream = io.BytesIO(file_bytes)
    file_stream.name = upload.filename or "audio-upload"
    transcript = audio_client.audio.transcriptions.create(
        model="whisper-1",
        file=file_stream,
    )
    return getattr(transcript, "text", "") or ""

def analyze_audio_with_gemini(file_bytes: bytes, mime_type: str) -> str:
    if not gemini_api_key:
        return ""

    encoded_audio = base64.b64encode(file_bytes).decode("ascii")
    try:
        return generate_with_gemini_parts(
            model_name="gemini-2.5-flash",
            system_prompt="You are a precise multimodal assistant.",
            user_parts=[
                {
                    "text": (
                        "Analyze this audio for a chat assistant. "
                        "If it contains speech, provide a transcript and key points. "
                        "If no clear speech, describe the likely audio content. "
                        "Respond in Traditional Chinese."
                    )
                },
                {
                    "inline_data": {
                        "mime_type": mime_type,
                        "data": encoded_audio,
                    }
                },
            ],
            temperature=0.2,
            max_tokens=500,
        )
    except Exception:
        return ""

async def analyze_upload(upload: UploadFile) -> Dict[str, str]:
    file_bytes = await upload.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="檔案內容為空。")

    if len(file_bytes) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="檔案大小不可超過 10MB。")

    mime_type = upload.content_type or mimetypes.guess_type(upload.filename or "")[0] or "application/octet-stream"
    file_name = upload.filename or "unnamed"
    extracted_text = ""
    summary = ""
    attachment_type = "binary"

    if mime_type.startswith("text/") or file_name.lower().endswith((".txt", ".md", ".csv", ".json")):
        attachment_type = "document"
        extracted_text = read_text_file(file_bytes)
        summary = "已擷取文字檔內容"
    elif mime_type == "application/pdf" or file_name.lower().endswith(".pdf"):
        attachment_type = "document"
        extracted_text = read_pdf_text(file_bytes)
        summary = "已擷取 PDF 文字"
    elif file_name.lower().endswith(".docx"):
        attachment_type = "document"
        extracted_text = read_docx_text(file_bytes)
        summary = "已擷取 Word 文字"
    elif mime_type.startswith("image/"):
        attachment_type = "image"
        image_analysis = analyze_image_with_gemini(file_bytes, mime_type)
        if not image_analysis.get("summary"):
            image_analysis = analyze_image_with_openai(file_bytes, mime_type)
        extracted_text = image_analysis["extracted_text"]
        summary = image_analysis["summary"]
    elif mime_type.startswith("audio/"):
        attachment_type = "audio"
        extracted_text = analyze_audio_with_gemini(file_bytes, mime_type)
        if extracted_text:
            summary = "已使用 Gemini 解析音訊內容"
        else:
            extracted_text = await transcribe_audio_upload(upload, file_bytes)
            summary = "已轉寫音訊內容" if extracted_text else "未設定可用的多模態音訊服務，僅保留音訊檔資訊"
    else:
        summary = "目前僅支援文字、PDF、DOCX、圖片與音訊的基礎解析"

    return {
        "type": attachment_type,
        "name": file_name,
        "mime_type": mime_type,
        "extracted_text": sanitize_extracted_text(extracted_text),
        "summary": summary,
        "size": str(len(file_bytes)),
    }

# ───────────────────────────────────────────────────────────────────────────

def create_stream_response(request: ChatRequest):
    """建立串流回應生成器"""
    try:
        # ── 長期記憶：在處理 User Input 之前先檢索關鍵字 ──
        last_user_query = ""
        for msg in reversed(request.messages):
            if msg.role == "user":
                last_user_query = msg.content
                break
        augmented_system_prompt = build_system_prompt_with_memory(
            request.system_prompt, request.username, last_user_query
        )
        attachment_context = build_attachment_context(request.attachments)
        tool_results = build_tool_context(last_user_query, request.username, request.use_tools)
        tool_context = format_tool_results(tool_results)
        output_text = ""
        selected_model = request.model
        if request.model == "auto":
            routing_decision = choose_model_for_request(last_user_query, request.attachments)
            selected_model = routing_decision["model_name"]
            yield f"data: {json.dumps({'model_selected': selected_model, 'route_reason': routing_decision['route_reason'], 'done': False}, ensure_ascii=False)}\n\n"
        elif request.model.startswith("gemini") and not gemini_api_key:
            selected_model = "llama-3.3-70b-versatile"
            yield f"data: {json.dumps({'model_selected': selected_model, 'done': False, 'notice': 'Gemini key missing; fallback to Groq'})}\n\n"
        for tool_result in tool_results:
            yield f"data: {json.dumps({'tool_used': tool_result['tool_name'], 'done': False}, ensure_ascii=False)}\n\n"

        # 準備訊息（限制最後10條對話）
        system_sections = [augmented_system_prompt]
        if tool_context:
            system_sections.append(tool_context)
        messages = [{"role": "system", "content": "\n\n".join(section for section in system_sections if section)}]
        
        # 只保留最後10條訊息以管理 token 使用量
        recent_messages = request.messages[-10:] if len(request.messages) > 10 else request.messages
        
        for index, msg in enumerate(recent_messages):
            content = msg.content
            if (
                attachment_context
                and index == len(recent_messages) - 1
                and msg.role == "user"
            ):
                content = f"{content}\n\n{attachment_context}"
            messages.append({"role": msg.role, "content": content})

        input_tokens = count_messages_tokens(messages)
        
        if selected_model.startswith("gemini"):
            try:
                gemini_text = generate_with_gemini(
                    model_name=selected_model,
                    system_prompt="\n\n".join(section for section in system_sections if section),
                    messages=messages,
                    temperature=request.temperature,
                    max_tokens=request.max_tokens,
                )
                if gemini_text:
                    output_text += gemini_text
                    yield f"data: {json.dumps({'content': gemini_text, 'done': False}, ensure_ascii=False)}\n\n"
            except Exception:
                selected_model = "llama-3.3-70b-versatile"
                yield f"data: {json.dumps({'model_selected': selected_model, 'done': False, 'notice': 'Gemini call failed; fallback to Groq'}, ensure_ascii=False)}\n\n"

        if not selected_model.startswith("gemini"):
            # 建立串流請求
            stream = client.chat.completions.create(
                model=selected_model,
                messages=messages,
                temperature=request.temperature,
                max_tokens=request.max_tokens,
                top_p=request.top_p,
                stream=True
            )
            
            # 處理串流chunks
            for chunk in stream:
                if (chunk.choices and 
                    len(chunk.choices) > 0 and 
                    chunk.choices[0].delta and 
                    chunk.choices[0].delta.content is not None):
                    
                    content = chunk.choices[0].delta.content
                    output_text += content
                    yield f"data: {json.dumps({'content': content, 'done': False})}\n\n"

        output_tokens = estimate_tokens(output_text)
        yield f"data: {json.dumps({'token_usage': {'input_tokens': input_tokens, 'output_tokens': output_tokens, 'total_tokens': input_tokens + output_tokens}, 'done': False}, ensure_ascii=False)}\n\n"
        
        # 發送結束信號        
        yield f"data: {json.dumps({'content': '', 'done': True})}\n\n"
        
    except Exception as e:
        # 發送錯誤信息
        yield f"data: {json.dumps({'error': str(e), 'done': True})}\n\n"

# API 端點
@app.get("/api")
async def api_root():
    return {"message": "Personal ChatGPT Web App API", "status": "running", "version": APP_VERSION}

@app.get("/api/version")
async def get_version():
    return {"version": APP_VERSION}

@app.get("/api/models")
async def get_models():
    """取得支援的模型列表"""
    return [AUTO_MODEL_OPTION, *AVAILABLE_MODELS]

@app.get("/api/tools")
async def get_tools():
    """列出可用的內建工具和 MCP 工具"""
    try:
        mcp_tools = await _list_mcp_tools_async()
    except Exception:
        mcp_tools = []
    return BUILTIN_TOOLS + (mcp_tools or MCP_TOOL_FALLBACKS)

@app.post("/api/tools/execute")
async def run_tool(request: ExecuteToolRequest):
    """直接執行指定工具"""
    try:
        if request.tool_name in MCP_TOOL_NAMES:
            result = await _mcp_call_tool_async(request.tool_name, request.arguments)
            return {
                "tool_name": request.tool_name,
                "result": result,
                "arguments": request.arguments,
            }
        return execute_tool(request.tool_name, request.arguments)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

@app.post("/api/auth/register")
async def register_user(request: RegisterRequest):
    normalized_username = normalize_username(request.username)
    nickname = request.nickname.strip()
    password = request.password

    if len(normalized_username) < 3:
        raise HTTPException(status_code=400, detail="帳號至少需要 3 個字元。")

    if not normalized_username.replace("_", "").isalnum():
        raise HTTPException(status_code=400, detail="帳號只能使用英數字與底線。")

    if len(nickname) < 2:
        raise HTTPException(status_code=400, detail="暱稱至少需要 2 個字元。")

    if len(password) < 6:
        raise HTTPException(status_code=400, detail="密碼至少需要 6 個字元。")

    users = load_users()
    if normalized_username in users:
        raise HTTPException(status_code=409, detail="此帳號已被註冊。")

    salt = secrets.token_hex(16)
    users[normalized_username] = {
        "username": normalized_username,
        "nickname": nickname,
        "salt": salt,
        "password_hash": hash_password(password, salt),
    }
    save_users(users)

    return {
        "message": "註冊成功",
        "user": {
            "username": normalized_username,
            "nickname": nickname,
        },
    }

@app.post("/api/auth/login")
async def login_user(request: LoginRequest):
    normalized_username = normalize_username(request.username)
    users = load_users()
    user = users.get(normalized_username)

    if not user or not verify_password(request.password, user["salt"], user["password_hash"]):
        raise HTTPException(status_code=401, detail="帳號或密碼錯誤。")

    return {
        "message": "登入成功",
        "user": {
            "username": user["username"],
            "nickname": user["nickname"],
        },
    }

@app.post("/api/chat")
async def chat_stream(request: ChatRequest):
    """聊天 API 端點，回傳串流回應"""
    # 驗證模型
    model_names = [model["name"] for model in AVAILABLE_MODELS]
    if request.model not in ["auto", *model_names]:
        raise HTTPException(
            status_code=400, 
            detail=f"Unsupported model: {request.model}. Available models: {['auto', *model_names]}"
        )
    
    # 回傳串流回應
    return StreamingResponse(
        create_stream_response(request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "*",
        }
    )

@app.post("/api/upload")
async def upload_attachment(
    file: UploadFile = File(...),
    username: Optional[str] = Form(default=None),
    auto_save_memory: bool = Form(default=True),
):
    """解析上傳附件並回傳可供聊天模型使用的文字化內容"""
    analysis = await analyze_upload(file)
    saved_memory = None
    if username and auto_save_memory:
        saved_memory = auto_save_attachment_memory(username, analysis)

    return {
        **analysis,
        "memory_saved": saved_memory is not None,
        "memory_id": saved_memory.get("id") if saved_memory else None,
    }

@app.get("/api/health")
async def health_check():
    """健康檢查端點"""
    return {"status": "healthy", "groq_api": "connected"}

# ─── 長期記憶 API ────────────────────────────────────────────────────────────

# 聊天導出相關函數

def generate_markdown_export(room_title: str, messages: List[Dict]) -> str:
    """生成 Markdown 格式的聊天記錄"""
    lines = [f"# {room_title}\n"]
    lines.append(f"*導出時間: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*\n")
    
    for msg in messages:
        role = msg.get("role", "unknown")
        content = msg.get("content", "")
        token_count = msg.get("token_count", "?")
        
        if role == "user":
            lines.append(f"## 💬 用戶\n{content}\n\n_(Token: {token_count})_\n")
        else:
            lines.append(f"## 🤖 AI 助理\n{content}\n\n_(Token: {token_count})_\n")
    
    return "\n".join(lines)

def generate_json_export(room_title: str, messages: List[Dict], username: Optional[str] = None) -> Dict:
    """生成 JSON 格式的聊天記錄"""
    return {
        "title": room_title,
        "exported_at": datetime.now().isoformat(),
        "username": username,
        "message_count": len(messages),
        "total_tokens": sum(msg.get("token_count", 0) for msg in messages),
        "messages": messages,
    }

@app.post("/api/export/chat")
async def export_chat(request: ExportChatRequest):
    """導出聊天記錄"""
    room_title = request.room_title.strip() or "新對話"
    messages = [dict(msg) for msg in request.messages]

    # 估算 token
    for msg in messages:
        if "token_count" not in msg:
            msg["token_count"] = estimate_tokens(msg.get("content", ""))
    
    if request.format == "json":
        data = generate_json_export(room_title, messages, request.username)
        return {
            "format": "json",
            "data": data,
            "filename": f"chat-{room_title.replace(' ', '_')}-{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        }
    else:
        markdown = generate_markdown_export(room_title, messages)
        return {
            "format": "markdown",
            "data": markdown,
            "filename": f"chat-{room_title.replace(' ', '_')}-{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        }

@app.post("/api/export/backup")
async def export_backup(request: ExportBackupRequest):
    """備份整個應用資料（聊天室 + 記憶）"""
    username = request.username
    data = request.data
    
    backup_data = {
        "backup_at": datetime.now().isoformat(),
        "username": username,
        "version": "1.0",
        "rooms": data.get("rooms", []),
        "memories": load_memory_vault(username) if username else [],
    }
    
    json_str = json.dumps(backup_data, ensure_ascii=False, indent=2)
    encoded = base64.b64encode(json_str.encode("utf-8")).decode("utf-8")
    
    return {
        "backup_encoded": encoded,
        "filename": f"backup-{username or 'guest'}-{datetime.now().strftime('%Y%m%d_%H%M%S')}.bak",
    }

@app.post("/api/import/backup")
async def import_backup(request: ImportBackupRequest):
    """還原備份資料"""
    username = request.username
    backup_data = request.backup_data
    
    try:
        decoded = base64.b64decode(backup_data).decode("utf-8")
        data = json.loads(decoded)
        
        if data.get("username") != username:
            raise HTTPException(status_code=400, detail="備份用戶不匹配")
        
        memories = data.get("memories", [])
        if memories and username:
            save_memory_vault(username, memories)
        
        return {
            "message": "備份已還原",
            "rooms_count": len(data.get("rooms", [])),
            "memories_count": len(memories),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"備份還原失敗: {str(exc)}") from exc

@app.get("/api/memory/{username}")
async def get_memories(username: str):
    """取得指定用戶的所有記憶"""
    memories = load_memory_vault(username)
    return {"memories": memories, "count": len(memories)}

@app.post("/api/memory/{username}")
async def add_memory(username: str, request: AddMemoryRequest):
    """新增一筆記憶到用戶的記憶庫"""
    memories = load_memory_vault(username)
    new_memory = {
        "id": str(uuid.uuid4()),
        "content": request.content.strip(),
        "keywords": extract_keywords(request.content),
        "importance": request.importance,
        "tags": [tag.strip() for tag in request.tags if tag.strip()],
        "created_at": datetime.now().isoformat(),
    }
    memories.append(new_memory)
    save_memory_vault(username, memories)
    return {"message": "記憶已儲存", "memory": new_memory}

@app.put("/api/memory/{username}/{memory_id}")
async def update_memory(username: str, memory_id: str, request: UpdateMemoryRequest):
    """更新一筆記憶"""
    memories = load_memory_vault(username)
    found = False
    for i, mem in enumerate(memories):
        if mem.get("id") == memory_id:
            mem["content"] = request.content.strip()
            mem["importance"] = request.importance
            mem["tags"] = [tag.strip() for tag in request.tags if tag.strip()]
            mem["keywords"] = extract_keywords(request.content)
            found = True
            break
    if not found:
        raise HTTPException(status_code=404, detail="找不到指定記憶")
    save_memory_vault(username, memories)
    return {"message": "記憶已更新"}

@app.get("/api/memory/{username}/search")
async def search_memories_filtered(
    username: str,
    query: Optional[str] = None,
    tag: Optional[str] = None,
    days: Optional[int] = None,
):
    """搜尋記憶（支援標籤和時間篩選）"""
    memories = load_memory_vault(username)
    
    # 時間篩選
    if days:
        from datetime import timedelta
        cutoff = datetime.now() - timedelta(days=days)
        filtered = []
        for m in memories:
            created_at = parse_iso_datetime(m.get("created_at", ""))
            if created_at and created_at >= cutoff:
                filtered.append(m)
        memories = filtered
    
    # 標籤篩選
    if tag:
        tag_lower = tag.lower().strip()
        memories = [
            m for m in memories
            if any(t.lower() == tag_lower for t in m.get("tags", []))
        ]
    
    # 關鍵字搜尋
    if query:
        relevant = search_memories(username, query, top_k=100)
        relevant_ids = {m["id"] for m in relevant}
        memories = [m for m in memories if m.get("id") in relevant_ids]
    
    return {"memories": memories, "count": len(memories)}

@app.post("/api/memory/{username}/batch-delete")
async def batch_delete_memories(username: str, request: BatchDeleteMemoriesRequest):
    """批量刪除記憶"""
    memories = load_memory_vault(username)
    original_count = len(memories)
    memory_id_set = set(request.memory_ids)
    memories = [m for m in memories if m.get("id") not in memory_id_set]
    deleted_count = original_count - len(memories)
    save_memory_vault(username, memories)
    return {"message": f"已刪除 {deleted_count} 筆記憶", "deleted_count": deleted_count}

# 靜態檔案服務 (必須放在最後)
app.mount("/", StaticFiles(directory=".", html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)