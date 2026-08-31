@echo off
chcp 65001 >nul
title ERP AI COPILOT - Demarrage

echo ==========================================
echo DEMARRAGE DE L'ERP AI COPILOT
echo ==========================================

REM Se placer automatiquement dans le dossier du fichier .bat
cd /d "%~dp0"

echo.
echo [0/3] Arret des anciens processus Python...
taskkill /F /IM python.exe >nul 2>&1

echo.
echo [1/3] Lancement de PostgreSQL avec Docker...
docker compose up -d

echo.
echo [2/3] Ouverture du Backend FastAPI...
start "ERP Backend FastAPI" cmd /k "cd /d "%~dp0backend" && call venv\Scripts\activate.bat && python -m uvicorn app.main:app --reload"

echo.
echo [3/3] Ouverture du Frontend Streamlit...
start "ERP Frontend Streamlit" cmd /k "cd /d "%~dp0" && call frontend && streamlit run streamlit_app.py"

echo.
echo ==========================================
echo Tout est en cours de demarrage !
echo ==========================================
echo.
echo Backend : http://127.0.0.1:8000
echo Frontend : http://localhost:8501
echo.
pause