<#
.SYNOPSIS
Render the 295 company XMLs to PDF exactly as the HDDT detail view does.

.DESCRIPTION
Reproduces KeToan.HDDT XmlCommon.GetHtml: load the XML, append a <CssData>
element carrying invoice.css, run Xslt/InvoiceND70/invoice.xslt, then print the
resulting HTML to PDF with headless Chromium (EdgeCore msedge.exe).

Why not Word COM, which is the obvious choice on an Office machine: on this box
Word's save path deadlocks. Documents.Open works (206 ms) and pagination works
(177 ms), but SaveAs2 and ExportAsFixedFormat both hang with zero CPU and no
dialog -- and they hang on a one-line trivial HTML too, so it is the environment,
not the invoice. Probed 2026-12-14; see SESSION_STATE.md. Headless Chromium
renders the same invoice in 1.9 s and honours the stylesheet's own
'@page { size: A4 }', so pages come out at exactly 595 x 841.9 pt like the real
A4 corpus.

Two details are load-bearing and were found the hard way:
  * The transform's output starts with an <?xml ... ?> declaration. It is
    stripped, and the HTML is written UTF-8 with a BOM, so the browser cannot
    mistake the code page. Get this wrong and every Vietnamese diacritic is
    mojibake, which silently destroys exact-view scoring.
  * The render is only faithful if the stylesheet is present, so invoice.css is
    inlined as the CssData element the C# service appends; without it the page
    is unstyled text.

Rendering is idempotent: an existing non-empty PDF is skipped unless -Force.
Every result is appended to render_log.jsonl, so a crash loses at most one file.

.PARAMETER Limit
Render at most N files (0 = all). Use 3 for a smoke test.

.PARAMETER Skip
Skip the first N planned entries.

.EXAMPLE
powershell -NoProfile -ExecutionPolicy Bypass -File eval\render_hddt.ps1 -Limit 3 -Force

.EXAMPLE
powershell -NoProfile -ExecutionPolicy Bypass -File eval\render_hddt.ps1
#>
param(
    [string]$Plan,
    [int]$Limit = 0,
    [int]$Skip = 0,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

$repo = Split-Path -Parent $PSScriptRoot
if (-not $Plan) { $Plan = Join-Path $repo 'data\hddt_render\RENDER_PLAN.json' }

$xsltPath = 'D:\Codes\ESC\ketoan_v2\ketoan-sme-backend\KeToan.App\KeToan.App\Xslt\InvoiceND70\invoice.xslt'
$cssPath  = 'D:\Codes\ESC\ketoan_v2\ketoan-sme-backend\KeToan.App\KeToan.App\Xslt\InvoiceND70\invoice.css'
$browser  = 'C:\Program Files (x86)\Microsoft\EdgeCore\158.0.4370.61\msedge.exe'
$utf8Bom  = New-Object System.Text.UTF8Encoding($true)

foreach ($p in @($Plan, $xsltPath, $cssPath, $browser)) {
    if (-not (Test-Path -LiteralPath $p)) { throw "missing required file: $p" }
}

$planData = Get-Content -LiteralPath $Plan -Raw -Encoding UTF8 | ConvertFrom-Json
$entries  = @($planData.entries)
$outRoot  = [string]$planData.out_root
if (-not [System.IO.Path]::IsPathRooted($outRoot)) { $outRoot = Join-Path $repo $outRoot }
$corpusRoot = [string]$planData.corpus_root
if (-not [System.IO.Path]::IsPathRooted($corpusRoot)) { $corpusRoot = Join-Path $repo $corpusRoot }

$todo = $entries
if ($Skip -gt 0) {
    if ($Skip -ge $todo.Count) { throw "Skip $Skip >= planned $($todo.Count)" }
    $todo = $todo[$Skip..($todo.Count - 1)]
}
if ($Limit -gt 0 -and $Limit -lt $todo.Count) { $todo = $todo[0..($Limit - 1)] }

$tmpDir = Join-Path $env:TEMP 'hddt_render_work'
if (-not (Test-Path -LiteralPath $tmpDir)) { New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null }
$profileDir = Join-Path $env:TEMP 'hddt_render_profile'
$logPath = Join-Path $repo 'data\hddt_render\render_log.jsonl'

Write-Host ("planned {0}  selected {1}  out {2}" -f $entries.Count, $todo.Count, $outRoot)

$cssText = [System.IO.File]::ReadAllText($cssPath)
$xct = New-Object System.Xml.Xsl.XslCompiledTransform
$xct.Load($xsltPath)

$t0 = Get-Date
$done = 0
$failed = 0
$skipped = 0
$i = 0

foreach ($e in $todo) {
    $i++
    $xmlFull = Join-Path $corpusRoot ([string]$e.xml)
    $pdfFull = Join-Path $outRoot ([string]$e.pdf)

    if ((-not $Force) -and (Test-Path -LiteralPath $pdfFull)) {
        if ((Get-Item -LiteralPath $pdfFull).Length -gt 0) { $skipped++; continue }
    }

    $pdfDir = Split-Path -Parent $pdfFull
    if (-not (Test-Path -LiteralPath $pdfDir)) { New-Item -ItemType Directory -Force -Path $pdfDir | Out-Null }

    $htmlPath = Join-Path $tmpDir ('p' + $i + '.html')
    $started = Get-Date
    $sw = $null
    try {
        $xmlDoc = New-Object System.Xml.XmlDocument
        $xmlDoc.PreserveWhitespace = $true
        $xmlDoc.XmlResolver = $null
        $xmlDoc.Load($xmlFull)

        $cssEl = $xmlDoc.CreateElement('CssData')
        $cssEl.InnerText = $cssText
        $xmlDoc.DocumentElement.AppendChild($cssEl) | Out-Null

        $sw = New-Object System.IO.StringWriter
        $xct.Transform($xmlDoc, $null, $sw)
        $html = [regex]::Replace($sw.ToString(), '^\s*<\?xml[^>]*\?>\s*', '')
        [System.IO.File]::WriteAllText($htmlPath, $html, $utf8Bom)

        $uri = ([System.Uri]$htmlPath).AbsoluteUri
        # Path-valued switches MUST be quoted: the corpus lives under
        # "Tai lieu khoa luan", and an unquoted spaced path makes Chromium read
        # the remainder as extra targets ("Multiple targets are not supported
        # in headless mode") and exit without writing anything.
        $bargs = @(
            '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
            '--disable-extensions', '--disable-sync', '--disable-background-networking',
            '--run-all-compositor-stages-before-draw', '--virtual-time-budget=3000',
            ('--user-data-dir="' + $profileDir + '"'),
            ('--print-to-pdf="' + $pdfFull + '"'), '--print-to-pdf-no-header', ('"' + $uri + '"')
        )
        $proc = Start-Process -FilePath $browser -ArgumentList $bargs -PassThru -NoNewWindow -RedirectStandardOutput (Join-Path $tmpDir ('o' + $i + '.txt')) -RedirectStandardError (Join-Path $tmpDir ('e' + $i + '.txt'))
        $finished = $proc.WaitForExit(120000)
        if (-not $finished) {
            try { $proc.Kill() } catch { }
            throw 'browser did not finish within 120 s'
        }
        if (-not (Test-Path -LiteralPath $pdfFull)) { throw 'no PDF produced' }
        if ((Get-Item -LiteralPath $pdfFull).Length -eq 0) { throw 'PDF is empty' }

        $ms = [int]((Get-Date) - $started).TotalMilliseconds
        $done++
        $line = @{ xml = [string]$e.xml; pdf = [string]$e.pdf; ok = $true; ms = $ms } | ConvertTo-Json -Compress
        Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
    }
    catch {
        $failed++
        $line = @{
            xml = [string]$e.xml; pdf = [string]$e.pdf; ok = $false
            error = ($_.Exception.Message -replace '\s+', ' ')
        } | ConvertTo-Json -Compress
        Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
        Write-Host ("  ! {0}: {1}" -f $e.xml, $_.Exception.Message)
    }
    finally {
        if ($sw) { $sw.Dispose() }
        if (Test-Path -LiteralPath $htmlPath) { Remove-Item -LiteralPath $htmlPath -Force -ErrorAction SilentlyContinue }
    }

    if ($i % 25 -eq 0 -or $i -eq $todo.Count) {
        $elapsed = (Get-Date) - $t0
        $rate = 0
        if (($done + $failed) -gt 0) { $rate = $elapsed.TotalSeconds / ($done + $failed) }
        Write-Host ("  [{0}/{1}] ok={2} fail={3} skip={4} {5:N2}s/file" -f $i, $todo.Count, $done, $failed, $skipped, $rate)
    }
}

$total = (Get-Date) - $t0
Write-Host ("DONE ok={0} fail={1} skipped={2} in {3:N1} min" -f $done, $failed, $skipped, $total.TotalMinutes)
if ($failed -gt 0) { exit 1 } else { exit 0 }
