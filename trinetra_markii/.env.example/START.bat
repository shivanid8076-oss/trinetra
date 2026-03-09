@echo off
REM ═══════════════════════════════════════════════════════════════════════
REM TRINETRA AEGIS Mark III — Quick Start Script (Windows)
REM ═══════════════════════════════════════════════════════════════════════

title TRINETRA AEGIS Mark III - Startup
color 0B
echo.
echo  ╔══════════════════════════════════════════════════════════════════╗
echo  ║   TRINETRA AEGIS Mark III - Autonomous Fire Fighting System      ║
echo  ║   Starting Backend API Server                                    ║
echo  ╚══════════════════════════════════════════════════════════════════╝
echo.

REM Check if Python is installed
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed or not in PATH
    echo [INFO] Download Python from: https://www.python.org/downloads/
    pause
    exit /b 1
)

REM Check if virtual environment exists
if not exist "backend\venv" (
    echo [SETUP] Creating virtual environment...
    cd backend
    python -m venv venv
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to create virtual environment
        pause
        exit /b 1
    )
    cd ..
    echo [SUCCESS] Virtual environment created
) else (
    echo [INFO] Virtual environment found
)

REM Activate virtual environment and install dependencies
echo [INFO] Activating virtual environment...
cd backend
call venv\Scripts\activate.bat
if %errorlevel% neq 0 (
    echo [ERROR] Failed to activate virtual environment
    pause
    exit /b 1
)

REM Check if dependencies are installed
echo [INFO] Checking dependencies...
pip show flask >nul 2>&1
if %errorlevel% neq 0 (
    echo [INSTALL] Installing Python dependencies...
    echo [INFO] This may take 5-10 minutes on first run...
    pip install -r requirements.txt
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to install dependencies
        pause
        exit /b 1
    )
    echo [SUCCESS] All dependencies installed
)

REM Check if .env file exists
if not exist ".env" (
    echo.
    echo [WARNING] .env file not found!
    echo [INFO] Creating .env from template...
    if exist ".env.example" (
        copy ".env.example" ".env"
        echo [SUCCESS] .env file created
        echo [ACTION REQUIRED] Please edit backend\.env with your API keys
        echo.
        notepad .env
    ) else (
        echo [WARNING] No .env template found. Server will use defaults.
    )
    echo.
)

REM Check if YOLO model exists
if not exist "yolo11n.pt" (
    if not exist "yolov8n.pt" (
        echo [INFO] YOLO model not found - will auto-download on first detection
    )
)

REM Start the API server
echo.
echo ═══════════════════════════════════════════════════════════════════
echo  🚀 Starting TRINETRA AEGIS API Server...
echo ═══════════════════════════════════════════════════════════════════
echo.
echo [INFO] Dashboard will be available at: http://localhost:5000
echo [INFO] Press Ctrl+C to stop the server
echo.

python api_server.py

if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Server exited with error code: %errorlevel%
    pause
    exit /b 1
)

REM Cleanup on exit
echo.
echo [INFO] Server stopped
pause
