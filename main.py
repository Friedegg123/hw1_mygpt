# -*- coding: utf-8 -*-
import os
import json
import hmac
import hashlib
import secrets
from pathlib import Path
from typing import List, Dict
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from openai import OpenAI
from dotenv import load_dotenv

# 載入環境變數
load_dotenv()

app = FastAPI(title="Personal ChatGPT Web App", version="1.0.0")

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

# 初始化 Groq 客戶端
client = OpenAI(
    api_key=groq_api_key,
    base_url="https://api.groq.com/openai/v1"
)

DATA_DIR = Path("data")
USERS_FILE = DATA_DIR / "users.json"

# 支援的模型
AVAILABLE_MODELS = [
    {"name": "llama-3.3-70b-versatile", "display_name": "Llama 3.3 70B"},
    {"name": "llama-3.1-70b-versatile", "display_name": "Llama 3.1 70B"},
    {"name": "llama-3.1-8b-instant", "display_name": "Llama 3.1 8B (Fast)"},
    {"name": "mixtral-8x7b-32768", "display_name": "Mixtral 8x7B"},
    {"name": "gemma2-9b-it", "display_name": "Gemma 2 9B"}
]

# Pydantic 模型
class Message(BaseModel):
    role: str = Field(..., description="訊息角色: user/assistant")
    content: str = Field(..., description="訊息內容")

class ChatRequest(BaseModel):
    model: str = Field(default="llama-3.3-70b-versatile", description="使用的模型")
    system_prompt: str = Field(default="You are a helpful assistant.", description="系統提示")
    messages: List[Message] = Field(default=[], description="聊天歷史")
    temperature: float = Field(default=0.7, ge=0.0, le=2.0, description="溫度參數")
    max_tokens: int = Field(default=1024, ge=1, le=4096, description="最大 token 數")
    top_p: float = Field(default=1.0, ge=0.0, le=1.0, description="Top-p 參數")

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

def create_stream_response(request: ChatRequest):
    """建立串流回應生成器"""
    try:
        # 準備訊息（限制最後10條對話）
        messages = [{"role": "system", "content": request.system_prompt}]
        
        # 只保留最後10條訊息以管理 token 使用量
        recent_messages = request.messages[-10:] if len(request.messages) > 10 else request.messages
        
        for msg in recent_messages:
            messages.append({"role": msg.role, "content": msg.content})
        
        # 建立串流請求
        stream = client.chat.completions.create(
            model=request.model,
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
                yield f"data: {json.dumps({'content': content, 'done': False})}\n\n"
        
        # 發送結束信號        
        yield f"data: {json.dumps({'content': '', 'done': True})}\n\n"
        
    except Exception as e:
        # 發送錯誤信息
        yield f"data: {json.dumps({'error': str(e), 'done': True})}\n\n"

# API 端點
@app.get("/api")
async def api_root():
    return {"message": "Personal ChatGPT Web App API", "status": "running"}

@app.get("/api/models")
async def get_models():
    """取得支援的模型列表"""
    return AVAILABLE_MODELS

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
    if request.model not in model_names:
        raise HTTPException(
            status_code=400, 
            detail=f"Unsupported model: {request.model}. Available models: {model_names}"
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

@app.get("/api/health")
async def health_check():
    """健康檢查端點"""
    return {"status": "healthy", "groq_api": "connected"}

# 靜態檔案服務 (必須放在最後)
app.mount("/", StaticFiles(directory=".", html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)