@echo off
rem Makes "Gus.exe" next to this file, using the C# compiler that comes with Windows.
setlocal enabledelayedexpansion
cd /d "%~dp0source"
set R=
for %%f in (moves\*.png moves\*.txt) do set R=!R! /resource:%%f,%%~nxf
"%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /optimize+ /platform:anycpu /win32icon:gus.ico /out:..\Gus.exe !R! /r:System.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll Gus.cs
if errorlevel 1 (
  echo.
  echo Could not build Gus.exe. If Gus is running, say Goodbye to him first, then try again.
  pause
  exit /b 1
)
rem The compiler stamps in the time and a random ID. Swap them for a zero and a hash of the program, so the same source always makes the same file.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $p=(Resolve-Path '..\Gus.exe').ProviderPath; $b=[IO.File]::ReadAllBytes($p); $id=[Reflection.Assembly]::Load($b).ManifestModule.ModuleVersionId.ToByteArray(); $l=[Text.Encoding]::GetEncoding(28591); $t=$l.GetString($b); $at=$t.IndexOf($l.GetString($id),[StringComparison]::Ordinal); if ($at -lt 0) { throw 'ID not found' }; [Array]::Clear($b,[BitConverter]::ToInt32($b,60)+8,4); [Array]::Clear($b,$at,16); $h=[Security.Cryptography.SHA256]::Create().ComputeHash($b); [Array]::Copy($h,0,$b,$at,16); [IO.File]::WriteAllBytes($p,$b)"
if errorlevel 1 echo Gus.exe works, but its build stamp could not be fixed, so it may differ from other builds.
echo Built Gus.exe. Double-click it to let him out.
