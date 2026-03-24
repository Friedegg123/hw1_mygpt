# 🤖 極簡 AI 對話應用

一個功能豐富、介面簡潔的AI聊天應用，支援多種AI模型、角色人設管理、智能快捷指令等創新功能。

![AI Chat Demo](https://img.shields.io/badge/AI-Chat-blue) ![License](https://img.shields.io/badge/license-MIT-green)

## ✨ 主要功能

### 🧠 **核心對話功能** 
- **多AI模型支援**：Llama 3.3 70B、Llama 3.1 70B/8B、Mixtral 8x7B、Gemma 2 9B
- **串流回應**：即時顯示AI回應，支援中斷生成
- **多聊天室**：支援多個對話會話，獨立管理
- **語音輸入**：支援繁體中文語音輸入 (Web Speech API)

### 🎭 **角色人設系統**
- **預設角色**：友善助理、耐心老師、程式教練
- **自訂人設**：創建個性化AI角色，包含專屬頭像和人格設定
- **角色記憶**：每個角色維持獨立的對話風格
- **一鍵切換**：快速切換不同專業領域的AI助手

### ⚡ **效率增強工具**
- **智能快捷指令**：
  - `/sum` - 總結內容
  - `/trans` - 翻譯成英文  
  - `/code` - 生成程式碼
  - `/explain` - 簡化解釋
  - `/fix` - 錯誤修正
  - 更多指令...
- **即時搜尋**：全文搜索所有對話記錄，高亮關鍵字
- **打字機效果**：優雅的文字動畫顯示
- **文本選取詢問**：選擇任意文字快速提問

### 🔐 **用戶管理**
- **多用戶支援**：註冊/登入系統，數據完全隔離
- **本地存儲**：資料儲存在本機，保護隱私
- **訪客模式**：無需註冊即可使用（不保存記錄）
- **設定同步**：用戶個人設定自動保存

## 🚀 快速開始

### 環境需求
- Python 3.8+
- 支援現代瀏覽器（Chrome, Firefox, Safari, Edge）

### 安裝步驟

1. **克隆專案**
```bash
git clone https://github.com/your-username/ai-chat-app.git
cd ai-chat-app
```

2. **創建虛擬環境**
```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
```

3. **安裝依賴**
```bash
pip install -r requirements.txt
```

4. **設定環境變數**
```bash
# 創建 .env 檔案並添加 API 金鑰
echo "GROQ_API_KEY=your_groq_api_key_here" > .env
```

5. **啟動應用**
```bash
python main.py
```

6. **開啟瀏覽器**
訪問：`http://localhost:8000`

## 📁 專案結構

```
ai-chat-app/
├── main.py              # FastAPI 後端服務
├── index.html           # 前端主頁面
├── auth.html           # 登入/註冊頁面
├── requirements.txt    # Python 依賴
├── data/
│   └── users.json     # 用戶資料（自動生成）
├── .env               # 環境變數（需自建）
└── README.md         # 專案說明
```
chmod +x start.sh
./start.sh

# 方法二：直接啟動
python main.py

# 方法三：使用 uvicorn
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### 3. 驗證運行
- 應用地址：http://localhost:8000
- API 文檔：http://localhost:8000/docs
- 健康檢查：http://localhost:8000/health

## API 端點

### `GET /` 
根路由，返回應用狀態

### `GET /models`
取得支援的模型列表

### `GET /health`
健康檢查端點

### `POST /chat`
主要聊天端點，支援串流回應

**請求參數：**
```json
{
  "model": "llama-3.3-70b-versatile",
  "system_prompt": "You are a helpful assistant.",
  "messages": [
    {
      "role": "user",
      "content": "Hello!"
    }
  ],
  "temperature": 0.7,
  "max_tokens": 1024,
  "top_p": 1.0
}
```

## 測試範例

### 使用 curl 測試基本功能
```bash
# 測試健康檢查
curl http://localhost:8000/health

# 測試模型列表
curl http://localhost:8000/models

# 測試聊天 API
curl -X POST "http://localhost:8000/chat" \
     -H "Content-Type: application/json" \
     -d '{
       "model": "llama-3.3-70b-versatile",
       "system_prompt": "你是一個友善的中文助手。",
       "messages": [
         {
           "role": "user",
           "content": "你好，請介紹一下自己"
         }
       ],
       "temperature": 0.7
     }'
```

### JavaScript 前端串流範例
```javascript
async function streamChat(message) {
    const response = await fetch('http://localhost:8000/chat', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({
            model: 'llama-3.3-70b-versatile',
            system_prompt: '你是一個友善的助手。',
            messages: [
                { role: 'user', content: message }
            ],
            temperature: 0.7
        })
    });

    const reader = response.body.getReader();
    
    while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        
        const chunk = new TextDecoder().decode(value);
        const lines = chunk.split('\n');
        
        for (const line of lines) {
            if (line.startsWith('data: ')) {
                const data = JSON.parse(line.substring(6));
                if (data.content) {
                    console.log(data.content); // 輸出串流內容
                }
                if (data.done) {
                    console.log('串流完成');
                    return;
                }
            }
        }
    }
}
```

## 配置說明

### 環境變數 (.env)
- `GROQ_API_KEY`：Groq API 金鑰
- `APP_HOST`：應用主機地址
- `APP_PORT`：應用埠號
- `DEBUG`：除錯模式

### 支援的模型
- `llama-3.3-70b-versatile`：Llama 3.3 70B（推薦）
- `llama-3.1-70b-versatile`：Llama 3.1 70B
- `llama-3.1-8b-instant`：Llama 3.1 8B（速度快）
- `mixtral-8x7b-32768`：Mixtral 8x7B
- `gemma2-9b-it`：Gemma 2 9B

## 安全考量

- ✅ API 金鑰存放在 .env 文件中
- ✅ 設定 CORS 中間件
- ✅ 輸入參數驗證
- ✅ 錯誤處理和異常捕獲
- ⚠️  生產環境請限制 CORS 來源網域

## 疑難排解

### 常見問題

1. **ImportError**: 確認已安裝所需套件
2. **API Key Error**: 檢查 .env 文件中的 GROQ_API_KEY
3. **Port 佔用**: 修改 .env 中的 APP_PORT
4. **CORS 錯誤**: 檢查前端請求的來源網域

### 除錯模式
```bash
# 開啟詳細日誌
uvicorn main:app --host 0.0.0.0 --port 8000 --reload --log-level debug
```# hw1_mygpt
