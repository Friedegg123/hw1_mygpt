#!/bin/bash

# 快速啟動腳本 - 使用系統 Python3
echo "=== 使用系統 Python3 啟動 ==="

# 切換到項目目錄
cd /mnt/nas/users/xinya/生成式HW1

# 檢查 python3 是否可用
if ! command -v python3 &> /dev/null; then
    echo "❌ python3 未找到，請安裝 Python 3"
    exit 1
fi

# 檢查 pip3 是否可用，如果沒有就嘗試使用 conda pip
if command -v pip3 &> /dev/null; then
    PIP_CMD="pip3"
elif [ -f "/mnt/nas/users/xinya/miniconda3/bin/pip" ]; then
    PIP_CMD="/mnt/nas/users/xinya/miniconda3/bin/pip"
    export PATH="/mnt/nas/users/xinya/miniconda3/bin:$PATH"
else
    echo "❌ pip 未找到，嘗試安裝："
    echo "sudo apt update && sudo apt install python3-pip"
    exit 1
fi

echo "使用 Python: $(python3 --version)"
echo "使用 pip: $PIP_CMD"

# 安裝依賴
echo "安裝依賴套件..."
$PIP_CMD install -r requirements.txt

# 檢查 .env 文件
if [ ! -f ".env" ]; then
    echo "❌ 找不到 .env 文件"
    exit 1
fi

# 啟動應用
echo "🚀 啟動 FastAPI 應用..."
echo "📱 應用地址: http://localhost:8000"
echo "📚 API 文檔: http://localhost:8000/docs"
echo "⏹️  按 Ctrl+C 停止應用"

python3 -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload