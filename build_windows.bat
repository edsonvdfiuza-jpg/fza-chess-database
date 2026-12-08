@echo off
chcp 65001 > nul

REM Vai para a pasta onde este .bat esta localizado
cd /d "%~dp0"

echo.
echo  =========================================
echo   FZA Chess Database - Build para Windows
echo  =========================================
echo.
echo  Pasta: %CD%
echo.

REM Verifica Python
python --version > nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [ERRO] Python nao encontrado.
    echo Baixe em: https://www.python.org/downloads/
    pause
    exit /b 1
)

echo [OK] Python encontrado.
echo.

REM Instala dependencias
echo [1/4] Instalando dependencias...
pip install PyQt6 PyQt6-Qt6 PyQt6-sip reportlab matplotlib pyinstaller
if %ERRORLEVEL% neq 0 (
    echo [ERRO] Falha ao instalar dependencias.
    pause
    exit /b 1
)

echo.
echo [2/4] Limpando builds anteriores...
if exist dist\FZA_Chess_Database rmdir /s /q dist\FZA_Chess_Database
if exist build rmdir /s /q build

echo.
echo [3/4] Compilando executavel (pode demorar alguns minutos)...
pyinstaller FZA_Chess.spec --noconfirm
if %ERRORLEVEL% neq 0 (
    echo [ERRO] Falha na compilacao.
    pause
    exit /b 1
)

echo.
echo [4/4] Criando pacote ZIP...
cd dist
powershell -command "Compress-Archive -Path FZA_Chess_Database -DestinationPath FZA_Chess_Database_Beta.zip -Force"
cd ..

echo.
echo  =========================================
echo   Build concluido com sucesso!
echo   Pacote: dist\FZA_Chess_Database_Beta.zip
echo  =========================================
echo.
echo  Para distribuir, envie o arquivo ZIP.
echo  Os usuarios devem extrair e executar:
echo    FZA_Chess_Database\FZA_Chess_Database.exe
echo.
pause
