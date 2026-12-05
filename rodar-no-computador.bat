@echo off
chcp 65001 >nul
title Suprema Corte FC - rodar no computador
cd /d "%~dp0"

echo.
echo ===========================================================
echo  Suprema Corte FC - modo de teste no seu computador
echo  Usa um banco LOCAL de exemplo. NAO mexe no banco real.
echo ===========================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo [ERRO] Python nao encontrado. Instale em https://www.python.org/downloads/
  echo        e marque a opcao "Add python.exe to PATH". Depois rode este arquivo de novo.
  pause
  exit /b 1
)
where npm >nul 2>nul
if errorlevel 1 (
  echo [ERRO] Node.js nao encontrado. Instale a versao LTS em https://nodejs.org/
  echo        Depois rode este arquivo de novo.
  pause
  exit /b 1
)

echo [1/4] Preparando o backend (so demora na primeira vez)...
cd backend
if not exist "venv\Scripts\python.exe" (
  python -m venv venv
  if errorlevel 1 goto erro
)
venv\Scripts\python.exe -m pip install -q -r requirements.txt
if errorlevel 1 goto erro

echo [2/4] Preparando o banco de exemplo com o elenco do time...
rem Carrega o elenco uma unica vez (marcador elenco-v1). Depois disso mantem os seus dados.
rem Para recarregar o elenco original, apague backend\local.db e backend\local.db.elenco-v1
if not exist "local.db.elenco-v1" (
  venv\Scripts\python.exe seed_elenco.py
  if errorlevel 1 goto erro
  echo ok> local.db.elenco-v1
) else (
  echo       Banco local ja existe, mantendo os dados.
)
cd ..

echo [3/4] Preparando o site (so demora na primeira vez)...
cd frontend
if not exist "node_modules" (
  call npm install
  if errorlevel 1 goto erro
)
cd ..

echo [4/4] Abrindo backend e site em janelas separadas...
start "Backend (porta 8000) - nao feche" cmd /k "cd /d %~dp0backend && set LOCAL_DB=1&& venv\Scripts\python.exe -m uvicorn main:app --port 8000"
rem Forca o site a falar com o backend LOCAL (ignora qualquer .env antigo na pasta frontend).
start "Site (porta 3000) - nao feche" cmd /k "cd /d %~dp0frontend && set VITE_API_BASE_URL=http://127.0.0.1:8000&& npm run dev -- --port 3000"

echo.
echo Aguardando o backend responder...
set /a tentativas=0
:espera
curl -s -o nul http://127.0.0.1:8000/docs
if not errorlevel 1 goto backend_ok
set /a tentativas+=1
if %tentativas% geq 30 goto backend_falhou
timeout /t 2 /nobreak >nul
goto espera

:backend_falhou
echo.
echo [ERRO] O backend nao respondeu em http://127.0.0.1:8000
echo        Olhe a janela preta "Backend" e me mande a mensagem de erro que aparece nela.
pause
exit /b 1

:backend_ok
echo Backend respondendo. Aguardando o site subir...
timeout /t 8 /nobreak >nul
start http://localhost:3000

echo.
echo ===========================================================
echo  Pronto! O site abre em http://localhost:3000
echo  Login de teste (admin):  admin@suprema.com  /  admin123
echo  Para encerrar: feche as duas janelas pretas (Backend e Site).
echo ===========================================================
pause
exit /b 0

:erro
echo.
echo [ERRO] Algo falhou na etapa acima. Copie a mensagem de erro e me mande.
pause
exit /b 1
