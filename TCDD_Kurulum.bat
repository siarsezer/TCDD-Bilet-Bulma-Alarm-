@echo off
chcp 65001 >nul
echo ============================================
echo   TCDD Bilet Bulucu - Servis Kurulumu
echo ============================================
echo.

:: Yonetici kontrolu
fltmc >nul 2>&1 || (
    echo [!] Yonetici izni gerekiyor. Lutfen gelen ekrana EVET deyin...
    PowerShell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process cmd -ArgumentList '/c \"\"%~f0\"\"' -Verb RunAs"
    exit /b
)

set "NSSM=c:\Users\siar sezer\Desktop\tcdd-bilet-bulucu\nssm-2.24\win64\nssm.exe"
set "PYTHON=C:\Users\siar sezer\AppData\Local\Programs\Python\Python314\python.exe"
set "APPDIR=c:\Users\siar sezer\Desktop\tcdd-bilet-bulucu"

echo [1/4] Servis kuruluyor...
"%NSSM%" install TCDDBiletBulucu "%PYTHON%"
if %ERRORLEVEL% NEQ 0 (
    echo [!] Servis zaten kurulu olabilir veya bir hata olustu.
    echo     Devam ediliyor...
)

echo [2/4] Servis parametreleri ayarlaniyor...
"%NSSM%" set TCDDBiletBulucu AppParameters main.py
"%NSSM%" set TCDDBiletBulucu AppDirectory "%APPDIR%"
"%NSSM%" set TCDDBiletBulucu Description "TCDD Bilet Bulucu Arka Plan Servisi"

echo [3/4] Log ayarlari yapiliyor...
"%NSSM%" set TCDDBiletBulucu AppStdout "%APPDIR%\service_log.txt"
"%NSSM%" set TCDDBiletBulucu AppStderr "%APPDIR%\service_error.txt"
"%NSSM%" set TCDDBiletBulucu AppStdoutCreationDisposition 4
"%NSSM%" set TCDDBiletBulucu AppStderrCreationDisposition 4
"%NSSM%" set TCDDBiletBulucu AppRotateFiles 1
"%NSSM%" set TCDDBiletBulucu AppRotateBytes 1048576

echo [4/4] Servis baslatiliyor...
"%NSSM%" start TCDDBiletBulucu

echo.
echo ============================================
echo   Kurulum tamamlandi!
echo   Servis arka planda calisiyor.
echo   Masaustundeki .bat dosyalari ile
echo   istediginiz zaman baslat/durdur yapabilirsiniz.
echo ============================================
pause
