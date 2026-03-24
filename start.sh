#!/bin/bash

echo "=== Personal ChatGPT Web App 啟動腳本 ==="

# 設定 conda 路徑
CONDA_PATH="/mnt/nas/users/xinya/miniconda3"
CONDA_ENV="xinya_project"

# 初始化 conda
echo "初始化 conda 環境..."
source $CONDA_PATH/bin/activate

# 檢查並啟動 conda 環境
if conda info --envs | grep -q "$CONDA_ENV"; then
    echo "啟動 conda 環境: $CONDA_ENV"
    conda activate $CONDA_ENV
else
    echo "使用 base conda 環境"
fi

# 確認 Python 和 pip 可用
echo "Python 版本: $(python --version)"
echo "pip 版本: $(pip --version)"

# 安裝依賴
echo "安裝 Python 依賴套件..."
pip install -r requirements.txt

# 檢查 .env 文件
if [ ! -f ".env" ]; then
    echo "錯誤：找不到 .env 文件，請確認文件存在"
    exit 1
fi

# 啟動應用
echo "啟動 FastAPI 應用..."
echo "應用將在 http://localhost:8000 運行"
echo "API 文檔可在 http://localhost:8000/docs 查看"
echo "按 Ctrl+C 停止應用"

python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload