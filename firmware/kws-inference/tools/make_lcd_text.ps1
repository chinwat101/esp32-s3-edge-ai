# Makes main/kws_lcd_text.c: the Thai command words and the fonts used by kws_display.c.
#
# The words are drawn here, on Windows, and stored as pictures, because Thai vowels and tone
# marks must be stacked correctly and the board has no text engine that can do that.
# Run it again only if you change a word, a font or a size:
#
#   powershell -ExecutionPolicy Bypass -File tools\make_lcd_text.ps1
#
# Keep this file saved as "UTF-8 with BOM"; Windows PowerShell misreads the Thai text otherwise.
param(
    [string]$OutFile = (Join-Path $PSScriptRoot '..\main\kws_lcd_text.c'),
    [string]$PreviewDir = ''      # optional: also save each picture as PNG here
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

$FontName = 'Leelawadee UI'       # ships with Windows 10 and 11
$MaxWordWidth = 304               # the screen is 320 pixels wide

# label in kws_labels.h -> word on the screen
$Words = [ordered]@{
    forward  = 'เดินหน้า'
    backward = 'ถอยหลัง'
    left     = 'เลี้ยวซ้าย'
    right    = 'เลี้ยวขวา'
    stop     = 'หยุด'
}
$Listening = 'กำลังฟัง...'

Add-Type -ReferencedAssemblies System.Drawing -TypeDefinition @'
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.Runtime.InteropServices;
public static class LcdText {
    // White text on black: the brightness of a pixel is how much of it the letter covers.
    // Returns {left, top, width, height, coverage...} of the inked part.
    public static int[] Render(string text, Font font) {
        int w = 900, h = 260;
        using (var bmp = new Bitmap(w, h, PixelFormat.Format32bppArgb))
        using (var g = Graphics.FromImage(bmp)) {
            g.Clear(Color.Black);
            g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
            g.DrawString(text, font, Brushes.White, 40f, 40f, StringFormat.GenericTypographic);
            var d = bmp.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
            var px = new byte[d.Stride * h];
            Marshal.Copy(d.Scan0, px, 0, px.Length);
            int stride = d.Stride;
            bmp.UnlockBits(d);
            int x0 = w, y0 = h, x1 = -1, y1 = -1;
            for (int y = 0; y < h; y++)
                for (int x = 0; x < w; x++)
                    if (px[y * stride + x * 4 + 1] > 7) {
                        x0 = Math.Min(x0, x); x1 = Math.Max(x1, x);
                        y0 = Math.Min(y0, y); y1 = Math.Max(y1, y);
                    }
            if (x1 < 0) return new int[] { 0, 0, 0, 0 };
            if (x0 == 0 || y0 == 0 || x1 == w - 1 || y1 == h - 1) throw new Exception("text does not fit the canvas");
            int bw = x1 - x0 + 1, bh = y1 - y0 + 1;
            var r = new int[4 + bw * bh];
            r[0] = x0 - 40; r[1] = y0 - 40; r[2] = bw; r[3] = bh;
            for (int y = 0; y < bh; y++)
                for (int x = 0; x < bw; x++)
                    r[4 + y * bw + x] = px[(y0 + y) * stride + (x0 + x) * 4 + 1];
            return r;
        }
    }
    public static float Advance(string text, Font font) {
        using (var bmp = new Bitmap(1, 1))
        using (var g = Graphics.FromImage(bmp)) {
            g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
            var f = new StringFormat(StringFormat.GenericTypographic);
            f.FormatFlags |= StringFormatFlags.MeasureTrailingSpaces;
            return g.MeasureString(text, font, 2000, f).Width;
        }
    }
    // 4 bits per pixel, two pixels per byte (left pixel in the high half), each row starts on a new byte.
    public static byte[] Pack(int[] r) {
        int w = r[2], h = r[3], s = (w + 1) / 2;
        var o = new byte[s * h];
        for (int y = 0; y < h; y++)
            for (int x = 0; x < w; x++) {
                int v = (r[4 + y * w + x] * 15 + 127) / 255;
                o[y * s + x / 2] |= (byte)((x & 1) == 0 ? v << 4 : v);
            }
        return o;
    }
    public static void Save(int[] r, string path) {
        using (var b = new Bitmap(Math.Max(1, r[2]), Math.Max(1, r[3]))) {
            for (int y = 0; y < r[3]; y++)
                for (int x = 0; x < r[2]; x++) { int v = r[4 + y * r[2] + x]; b.SetPixel(x, y, Color.FromArgb(v, v, v)); }
            b.Save(path, ImageFormat.Png);
        }
    }
}
'@

$out = New-Object System.Text.StringBuilder
function Add-Line([string]$s) { [void]$out.Append($s + "`n") }
function Add-Bytes([byte[]]$bytes) {
    for ($i = 0; $i -lt $bytes.Length; $i += 24) {
        $last = [Math]::Min($i + 23, $bytes.Length - 1)
        Add-Line ('    ' + (($bytes[$i..$last] | ForEach-Object { '0x{0:x2},' -f $_ }) -join ''))
    }
}
function New-LcdFont([float]$px, [System.Drawing.FontStyle]$style) {
    $f = New-Object System.Drawing.Font($FontName, $px, $style, [System.Drawing.GraphicsUnit]::Pixel)
    if ($f.Name -ne $FontName) { throw "font '$FontName' is not installed" }
    $f
}
# A picture of one word. Shrinks the font until the word fits the screen.
function Add-Picture([string]$name, [string]$text, [float]$px, [System.Drawing.FontStyle]$style) {
    do {
        $f = New-LcdFont $px $style
        $r = [LcdText]::Render($text, $f)
        $px -= 2
    } while ($r[2] -gt $MaxWordWidth)
    if ($PreviewDir) { [LcdText]::Save($r, (Join-Path $PreviewDir "$name.png")) }
    Add-Line "static const uint8_t ${name}_px[] = {   // $text"
    Add-Bytes ([LcdText]::Pack($r))
    Add-Line '};'
    Write-Host ("{0,-10} {1} x {2} pixels, font {3} px" -f $name, $r[2], $r[3], ($px + 2))
    "{ $($r[2]), $($r[3]), ${name}_px }"
}
# ASCII 32..126 as separate letters.
function Add-Font([string]$name, [float]$px, [System.Drawing.FontStyle]$style) {
    $f = New-LcdFont $px $style
    $data = New-Object System.Collections.Generic.List[byte]
    $glyphs = @(); $top = 999; $bottom = 0
    foreach ($code in 32..126) {
        $ch = [string][char]$code
        $r = [LcdText]::Render($ch, $f)
        $adv = [int][Math]::Round([LcdText]::Advance($ch, $f))
        $glyphs += , @($data.Count, $r[0], $r[1], $r[2], $r[3], $adv, $ch)
        if ($r[2]) {
            $data.AddRange([LcdText]::Pack($r))
            $top = [Math]::Min($top, $r[1]); $bottom = [Math]::Max($bottom, $r[1] + $r[3])
        }
    }
    Add-Line "static const uint8_t ${name}_px[] = {"
    Add-Bytes $data.ToArray()
    Add-Line '};'
    Add-Line "static const kws_glyph_t ${name}_glyphs[] = {   // offset, x, y, width, height, advance"
    foreach ($g in $glyphs) {
        $y = if ($g[3]) { $g[2] - $top } else { 0 }
        $shown = if ($g[6] -eq '\') { 'backslash' } else { $g[6] }
        Add-Line ("    {{ {0}, {1}, {2}, {3}, {4}, {5} }},   // {6}" -f $g[0], $g[1], $y, $g[3], $g[4], $g[5], $shown)
    }
    Add-Line '};'
    Add-Line "const kws_font_t $name = { $($bottom - $top), ${name}_glyphs, ${name}_px };"
    Add-Line ''
    Write-Host ("{0,-10} {1} pixels high, {2} bytes" -f $name, ($bottom - $top), $data.Count)
}

$bold = [System.Drawing.FontStyle]::Bold
$regular = [System.Drawing.FontStyle]::Regular
Add-Line '// Generated by tools/make_lcd_text.ps1 - do not edit by hand.'
Add-Line "// Text drawn with the Windows font $FontName, 4 bits per pixel."
Add-Line '#include "kws_lcd_text.h"'
Add-Line ''
$rows = foreach ($label in $Words.Keys) { "    { `"$label`", $(Add-Picture "word_$label" $Words[$label] 84 $bold) }," }
$listen = Add-Picture 'listening' $Listening 44 $regular
Add-Line ''
Add-Line 'const kws_word_t kKwsWords[] = {'
$rows | ForEach-Object { Add-Line $_ }
Add-Line '};'
Add-Line "const int kKwsWordCount = $($Words.Count);"
Add-Line "const kws_picture_t kKwsListening = $listen;"
Add-Line ''
Add-Font 'kKwsFontBig' 48 $bold
Add-Font 'kKwsFontSmall' 20 $regular
[System.IO.File]::WriteAllText([System.IO.Path]::GetFullPath($OutFile), $out.ToString(), (New-Object System.Text.UTF8Encoding($false)))
Write-Host "wrote $([System.IO.Path]::GetFullPath($OutFile))"
