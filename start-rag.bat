@echo off
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

if not exist "%ROOT%\.venv\Scripts\python.exe" (
    echo [ERROR] Python virtual environment not found at "%ROOT%\.venv".
    echo Run setup first:
    echo   python -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)

if not exist "%ROOT%\chat-ui\node_modules" (
    echo [ERROR] Frontend dependencies not installed in "%ROOT%\chat-ui\node_modules".
    echo Run setup first:
    echo   cd chat-ui ^&^& npm install
    pause
    exit /b 1
)

echo Checking Ollama server on port 11434...
curl.exe -s http://localhost:11434/api/version >nul 2>&1
if errorlevel 1 (
    where ollama >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] Ollama is not running and "ollama" was not found on PATH.
        echo Please start the Ollama app first, then re-run this script.
        pause
        exit /b 1
    )
    echo Starting Ollama Server...
    start "Ollama Server" cmd /k ollama serve
    timeout /t 3 /nobreak >nul
) else (
    echo Ollama Server is already running.
)

echo Starting FastAPI Backend on port 8000...
start "RAG FastAPI Backend (port 8000)" /D "%ROOT%" cmd /k .venv\Scripts\python.exe -m uvicorn api:app --port 8000

echo Starting React Chat UI on port 5173...
start "RAG React Chat UI (port 5173)" /D "%ROOT%\chat-ui" cmd /k npm run dev

timeout /t 3 /nobreak >nul
start "" http://localhost:5173
echo All services launched. Keep the opened terminal windows running while chatting.
