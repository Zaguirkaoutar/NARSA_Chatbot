param(
    [string]$JmeterBin = "C:\Users\kaoutar\Downloads\apache-jmeter-5.6.3\bin\jmeter.bat",
    [string]$TargetHost = "127.0.0.1",
    [int]$Port = 8000,
    [int]$Threads = 20,
    [int]$RampUp = 10,
    [int]$Loops = 3,
    [string]$Tag = "load_20u",
    [string]$Plan = "narsa_api_load_test.jmx",
    [string]$AdminUser = "",
    [string]$AdminPass = ""
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Resolve-Path (Join-Path $ScriptDir "..\..\..")
$ReportRoot = Join-Path $RepoRoot "reports\jmeter\$Tag"
$JtlFile = Join-Path $ReportRoot "results.jtl"
$HtmlDir = Join-Path $ReportRoot "html_dashboard"

if (Test-Path $ReportRoot) {
    Remove-Item $ReportRoot -Recurse -Force
}
New-Item -ItemType Directory -Path $ReportRoot -Force | Out-Null

$jmArgs = @(
    "-n",
    "-t", (Join-Path $ScriptDir $Plan),
    "-JHOST=$TargetHost",
    "-JPORT=$Port",
    "-JTHREADS=$Threads",
    "-JRAMP_UP=$RampUp",
    "-JLOOPS=$Loops",
    "-l", $JtlFile,
    "-e",
    "-o", $HtmlDir
)
if ($AdminUser) {
    $jmArgs += "-JADMIN_USER=$AdminUser"
}
if ($AdminPass) {
    $jmArgs += "-JADMIN_PASS=$AdminPass"
}

& $JmeterBin @jmArgs

Write-Host "JMeter run '$Tag' finished. Results: $JtlFile | Dashboard: $HtmlDir"
