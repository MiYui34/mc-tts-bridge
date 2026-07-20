# Build MC-Plugin with system Gradle + JDK 25 (when gradle-wrapper.jar is unavailable).
param(
  [string]$JavaHome = "C:\Program Files\Zulu\zulu-25",
  [string]$GradleHome = "D:\gradle-9.4.1",
  [string]$Task = "build"
)

$ErrorActionPreference = "Stop"
$env:JAVA_HOME = $JavaHome
$env:PATH = "$JavaHome\bin;$GradleHome\bin;$env:PATH"
Set-Location $PSScriptRoot
Write-Host "JAVA_HOME=$env:JAVA_HOME"
java -version
gradle $Task --no-daemon
Get-ChildItem .\build\libs | Format-Table Name, Length
