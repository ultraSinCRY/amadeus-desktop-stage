@echo off
chcp 65001 >nul
cd /d "%~dp0\.."

echo === [1/4] 创建 Python 虚拟环境 ===
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
)

echo === [2/4] 安装基础依赖 ===
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt

echo === [3/4] 生成 config.json ===
if not exist "config.json" (
    copy config.example.json config.json >nul
    echo 已生成 config.json，默认使用零显存 Edge-TTS，可按需修改。
)

echo === [4/4] 下载开源公共模型（THA3 / Real-ESRGAN / SenseVoiceSmall / IS-Net） ===
.venv\Scripts\python.exe scripts\download_models.py

echo.
echo [完成] 如需启用 GPU 加速 THA3 实时骨骼，请确认 .venv 中安装了匹配你 CUDA 版本的 PyTorch：
echo   pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
echo 启动方式：双击 scripts\start_silent.vbs（静默无黑框）或 scripts\start_debug.bat（带日志）
pause
