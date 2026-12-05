[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime] | Out-Null

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | ? { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]

function AwaitOperation($winRtOp, $resultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($resultType)
    $netTask = $asTask.Invoke($null, @($winRtOp))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}

$path = "C:\Users\Acer\.gemini\antigravity\brain\8f479f65-7987-4d3b-ab05-5e8b764c424c\.user_uploaded\media_1793635770234_4b2d387a.jpg"
$fileOp = [Windows.Storage.StorageFile]::GetFileFromPathAsync($path)
$file = AwaitOperation $fileOp ([Windows.Storage.StorageFile])

$streamOp = $file.OpenAsync([Windows.Storage.FileAccessMode]::Read)
$stream = AwaitOperation $streamOp ([Windows.Storage.Streams.IRandomAccessStream])

$decOp = [Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)
$decoder = AwaitOperation $decOp ([Windows.Graphics.Imaging.BitmapDecoder])

$bmpOp = $decoder.GetSoftwareBitmapAsync()
$bitmap = AwaitOperation $bmpOp ([Windows.Graphics.Imaging.SoftwareBitmap])

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$ocrOp = $engine.RecognizeAsync($bitmap)
$result = AwaitOperation $ocrOp ([Windows.Media.Ocr.OcrResult])

Write-Output "=== FULL OCR OF MEDIA 4b2d387a (CANVA MODAL) ==="
Write-Output "Image size: $($decoder.PixelWidth) x $($decoder.PixelHeight)"
foreach ($line in $result.Lines) {
    $words = @($line.Words)
    if ($words.Count -gt 0) {
        $w0 = $words[0]
        $rect = $w0.BoundingRect
        $x = [int]$rect.X
        $y = [int]$rect.Y
        $w = [int]$rect.Width
        $h = [int]$rect.Height
        Write-Output "$($line.Text) | ($x, $y) [$w x $h]"
    }
}

