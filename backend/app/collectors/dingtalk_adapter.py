import hashlib
import os
import re
import subprocess
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional
from sqlmodel import Session, select
from app.models import SourceChannel, now_local
from app.pipeline.ingestor import ingest_item
from app.settings_store import get_setting, parse_whitelist


_PS_OCR_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Drawing, System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime]

function Await($WinRtTask, $ResultType) {
    $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    })[0]
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}

$srcPath = $env:DT_OCR_IMG
$cropRight = ($env:DT_OCR_CROP_RIGHT -eq '1')
$img = [System.Drawing.Bitmap]::FromFile($srcPath)
try {
    $aspect = $img.Width / [double][Math]::Max(1, $img.Height)
    if ($cropRight -and $aspect -gt 1.15) {
        $cropX = [int]($img.Width * 0.36)
    } else {
        $cropX = 0
    }
    $cropW = [Math]::Max(1, $img.Width - $cropX)
    $cropH = [Math]::Max(1, $img.Height)
    $scale = if ($cropW -lt 1500) { 2 } else { 1 }
    $outW = $cropW * $scale
    $outH = $cropH * $scale

    $scaled = New-Object System.Drawing.Bitmap($outW, $outH)
    $g = [System.Drawing.Graphics]::FromImage($scaled)
    $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $g.DrawImage($img, (New-Object System.Drawing.Rectangle(0, 0, $outW, $outH)), $cropX, 0, $cropW, $cropH, [System.Drawing.GraphicsUnit]::Pixel)
    $g.Dispose()
} finally {
    $img.Dispose()
}

$tmpPath = [System.IO.Path]::Combine([System.IO.Path]::GetTempPath(), ("dt_ocr_" + [System.Guid]::NewGuid().ToString("N") + ".png"))
try {
    $scaled.Save($tmpPath, [System.Drawing.Imaging.ImageFormat]::Png)
    $scaled.Dispose()

    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($tmpPath)) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    try {
        $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
        if ($null -eq $engine) {
            $lang = [Windows.Globalization.Language]::new('zh-Hans-CN')
            $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
        }
        if ($null -eq $engine) {
            throw 'Windows OCR 语言包未就绪，请在系统设置中启用中文 OCR'
        }
        $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $coordFactor = 1246.0 / [double][Math]::Max(1, $outW)
        foreach ($line in $result.Lines) {
            $rect = ($line.Words | Select-Object -First 1).BoundingRect
            $nx = [int][Math]::Round($rect.X * $coordFactor)
            $ny = [int][Math]::Round($rect.Y * $coordFactor)
            $cleanLine = ($line.Text -replace '\s+', '')
            if ($cleanLine) {
                Write-Output ("[{0},{1}] {2}" -f $nx, $ny, $cleanLine)
            }
        }
    } finally {
        $stream.Dispose()
    }
} finally {
    Remove-Item $tmpPath -ErrorAction SilentlyContinue
}
"""


_PS_CAPTURE_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Drawing

$procs = Get-Process -Name 'DingTalk' -ErrorAction SilentlyContinue
if (-not $procs) {
    Write-Output 'ERROR|NO_PROCESS|未检测到运行中的钉钉客户端，请先打开钉钉'
    exit 0
}
$dtPids = [int[]]@($procs | ForEach-Object { $_.Id })

$code = @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

public class DtWin32 {
    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    [StructLayout(LayoutKind.Sequential)]
    public struct RECT {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }

    [DllImport("user32.dll")]
    public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);

    [DllImport("user32.dll")]
    public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);

    [DllImport("user32.dll")]
    public static extern bool IsWindowVisible(IntPtr hWnd);

    [DllImport("user32.dll")]
    public static extern bool IsIconic(IntPtr hWnd);

    [DllImport("user32.dll")]
    public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);

    [DllImport("user32.dll")]
    public static extern bool PrintWindow(IntPtr hwnd, IntPtr hdcBlt, uint nFlags);

    public static List<IntPtr> FindWindows(HashSet<int> pids) {
        var found = new List<IntPtr>();
        EnumWindows((hWnd, lParam) => {
            if (!IsWindowVisible(hWnd)) return true;
            uint pid;
            GetWindowThreadProcessId(hWnd, out pid);
            if (!pids.Contains((int)pid)) return true;
            RECT r;
            if (!GetWindowRect(hWnd, out r)) return true;
            int w = r.Right - r.Left;
            int h = r.Bottom - r.Top;
            if (w >= 360 && h >= 300) {
                found.Add(hWnd);
            }
            return true;
        }, IntPtr.Zero);
        return found;
    }

    public static string ReadTitle(IntPtr hWnd) {
        var sb = new StringBuilder(256);
        GetWindowText(hWnd, sb, sb.Capacity);
        return sb.ToString();
    }
}
"@
Add-Type -TypeDefinition $code

$pidSet = New-Object 'System.Collections.Generic.HashSet[int]'
foreach ($p in $dtPids) { [void]$pidSet.Add($p) }

$hwnds = [DtWin32]::FindWindows($pidSet)
if ($hwnds.Count -eq 0) {
    Write-Output 'ERROR|NO_WINDOW|未找到可见的钉钉主窗口（可能已最小化到托盘，或服务端处于隔离桌面会话中）'
    exit 0
}

$bestHwnd = [IntPtr]::Zero
$bestArea = 0
$hasMinimized = $false

foreach ($h in $hwnds) {
    if ([DtWin32]::IsIconic($h)) {
        $hasMinimized = $true
        continue
    }
    $rect = New-Object DtWin32+RECT
    [void][DtWin32]::GetWindowRect($h, [ref]$rect)
    $w = $rect.Right - $rect.Left
    $hgt = $rect.Bottom - $rect.Top
    $area = $w * $hgt
    if ($area -gt $bestArea) {
        $bestArea = $area
        $bestHwnd = $h
    }
}

if ($bestHwnd -eq [IntPtr]::Zero) {
    if ($hasMinimized) {
        Write-Output 'ERROR|MINIMIZED|钉钉窗口当前已最小化，请还原窗口（可放后台无需置顶）后再同步'
    } else {
        Write-Output 'ERROR|NO_WINDOW|未找到有效的钉钉主窗口'
    }
    exit 0
}

$rect = New-Object DtWin32+RECT
[void][DtWin32]::GetWindowRect($bestHwnd, [ref]$rect)
$w = [Math]::Max(1, $rect.Right - $rect.Left)
$h = [Math]::Max(1, $rect.Bottom - $rect.Top)
$title = [DtWin32]::ReadTitle($bestHwnd)

$bmp = New-Object System.Drawing.Bitmap($w, $h)
$g = [System.Drawing.Graphics]::FromImage($bmp)
try {
    $hdc = $g.GetHdc()
    try {
        $ok = [DtWin32]::PrintWindow($bestHwnd, $hdc, 2)
        if (-not $ok) {
            $ok = [DtWin32]::PrintWindow($bestHwnd, $hdc, 0)
        }
    } finally {
        $g.ReleaseHdc($hdc)
    }
} finally {
    $g.Dispose()
}

if (-not $ok) {
    $bmp.Dispose()
    Write-Output 'ERROR|CAPTURE_FAILED|无法截取钉钉窗口图像，请手动截图后导入'
    exit 0
}

# Check that captured frame is not completely flat/black
$sampleColors = New-Object 'System.Collections.Generic.HashSet[int]'
foreach ($fx in @(0.25, 0.5, 0.75)) {
    foreach ($fy in @(0.25, 0.5, 0.75)) {
        $px = [int]($w * $fx)
        $py = [int]($h * $fy)
        [void]$sampleColors.Add($bmp.GetPixel($px, $py).ToArgb())
    }
}
if ($sampleColors.Count -le 1) {
    $bmp.Dispose()
    Write-Output 'ERROR|BLANK_FRAME|钉钉窗口返回空白帧（GPU 硬件加速限制），请使用截图导入或关闭钉钉硬件加速'
    exit 0
}

$outPath = [System.IO.Path]::Combine([System.IO.Path]::GetTempPath(), ("dt_win_" + [System.Guid]::NewGuid().ToString("N") + ".png"))
$bmp.Save($outPath, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Write-Output ("OK|{0}|{1}" -f $outPath, $title)
"""


def clean_dingtalk_ocr_text(s: str) -> str:
    """Fix recurring Windows OCR misrecognitions on DingTalk desktop UI text."""
    t = (s or "").strip()
    if not t:
        return ""
    t = re.sub(r"0看详情|查[看着]详情", "查看详情", t)
    t = re.sub(r"瞍索或提问|搜[索素]或提[问闷]", "搜索或提问", t)
    t = re.sub(r"工作[涌]知|工作知", "工作通知", t)
    t = re.sub(r"[杭航]州电[了子]科技[人太]学", "杭州电子科技大学", t)
    t = re.sub(r"上[泮]啦", "上课啦", t)
    t = re.sub(r"下(?:氵少|少)校区", "下沙校区", t)
    t = re.sub(r"教[岍]楼", "教研楼", t)
    t = re.sub(r"讲比赛(?:央赛|忌袂)", "讲比赛总决赛", t)
    t = re.sub(r"（团委[冫\)]", "（团委）", t)
    t = re.sub(r"上演·(?=[欢请])", "上演。", t)
    t = re.sub(r"(\d{1,2})[启](\d{1,2}日)", r"\1月\2", t)
    t = re.sub(r"(?<!\d)(1[0-2])([0-3]\d日)", r"\1月\2", t)
    t = re.sub(r"(\d{1,2}月\d{1,2})[囗H]", r"\1日", t)
    t = re.sub(
        r"(\d{1,2})\s*[:：]\s*(\d{2})\s*[·•一~～\-]\s*(\d{1,2})\s*[:：]\s*(\d{2})",
        r"\1:\2-\3:\4",
        t,
    )
    t = re.sub(r"(\d{1,2})\s*[:：]\s*(\d{2})", r"\1:\2", t)
    t = re.sub(r"可获0(\d)分", r"可获0.\1分", t)
    return t


def _parse_dingtalk_timestamp(raw: str, ref_dt: Optional[datetime] = None) -> Optional[str]:
    if not raw:
        return None
    now = ref_dt or now_local()
    s = clean_dingtalk_ocr_text(raw).strip()

    m = re.search(
        r"(?:(?P<year>20\d{2})年)?(?P<month>\d{1,2})月(?P<day>\d{1,2})日(?:\s*(?P<hour>\d{1,2}):(?P<minute>\d{2}))?",
        s,
    )
    if m:
        year = int(m.group("year")) if m.group("year") else now.year
        month = int(m.group("month"))
        day = int(m.group("day"))
        hour = int(m.group("hour")) if m.group("hour") is not None else 0
        minute = int(m.group("minute")) if m.group("minute") is not None else 0
        try:
            dt = datetime(year, month, day, hour, minute)
            if not m.group("year") and (dt - now).days > 180:
                dt = dt.replace(year=year - 1)
            return dt.strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError:
            return None

    m_rel = re.search(r"(?P<rel>今天|昨天|前天)(?:\s*(?P<hour>\d{1,2}):(?P<minute>\d{2}))?", s)
    if m_rel:
        offset = {"今天": 0, "昨天": 1, "前天": 2}[m_rel.group("rel")]
        target_date = now.date() - timedelta(days=offset)
        hour = int(m_rel.group("hour")) if m_rel.group("hour") is not None else 0
        minute = int(m_rel.group("minute")) if m_rel.group("minute") is not None else 0
        return datetime(target_date.year, target_date.month, target_date.day, hour, minute).strftime(
            "%Y-%m-%dT%H:%M:%S"
        )

    m_hm = re.fullmatch(r"(?P<hour>\d{1,2}):(?P<minute>\d{2})", s)
    if m_hm:
        try:
            return datetime(
                now.year, now.month, now.day, int(m_hm.group("hour")), int(m_hm.group("minute"))
            ).strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError:
            return None

    return None


def _is_ui_noise(x: int, y: int, text: str) -> bool:
    if not text:
        return True
    if y < 60:
        return True
    if "搜索或提问" in text or "Ctrl+Shift+F" in text or "CtrI+Shift+F" in text:
        return True
    if x > 900 and len(text) <= 4:
        return True
    if re.fullmatch(r"[O0口□三Q\.·•\-_=+×✕]+", text) and len(text) <= 4:
        return True
    return False


def _is_centered_timestamp(x: int, text: str) -> bool:
    if x <= 420 or len(text) > 24:
        return False
    return bool(
        re.fullmatch(
            r"(?:\d{4}年)?\d{1,2}月\d{1,2}日(?:\s*\d{1,2}[:：]?\d{0,2})?"
            r"|(?:今天|昨天|前天)(?:\s*\d{1,2}:\d{2})?"
            r"|\d{1,2}:\d{2}",
            text,
        )
    )


def _match_sender_tag(text: str) -> Optional[tuple[str, Optional[str]]]:
    """Match card header/footer lines such as '消息中心', '消息中心 11月21日 13:54', or '上课啦 11月18日 19:09'."""
    t = text.strip()
    if re.fullmatch(r"(?:消息)?中心", t):
        return ("消息中心", None)

    m_mc = re.fullmatch(r"(?:消息)?中心\s*((?:\d{4}年)?\d{1,2}月\d{1,2}日.*|(?:今天|昨天|前天).*|\d{1,2}:\d{2})", t)
    if m_mc:
        return ("消息中心", _parse_dingtalk_timestamp(m_mc.group(1)))

    m_gen = re.fullmatch(
        r"(?P<sender>[\u4e00-\u9fa5A-Za-z_()（）]{2,14}|[\u4e00-\u9fa5A-Za-z0-9_()（）]{2,14}(?=\s))\s*"
        r"(?P<ts>(?:\d{4}年)?(?:1[0-2]|0?[1-9])月[0-3]?\d日(?:\s*\d{1,2}:\d{2})?|(?:今天|昨天|前天)\s*\d{1,2}:\d{2})",
        t,
    )
    if m_gen:
        sender = m_gen.group("sender").strip()
        if not any(stop in sender for stop in ("将在", "举行", "上演", "截止", "提交", "报名", "请于")):
            return (sender, _parse_dingtalk_timestamp(m_gen.group("ts")))
    return None


def _join_ocr_lines(lines: list[str]) -> str:
    if not lines:
        return ""
    buf = lines[0]
    for nxt in lines[1:]:
        if not nxt:
            continue
        if nxt.startswith(("（", "(")) or re.match(r"^[0-9一二三四五六七八九十]+[、.．]", nxt):
            buf += "\n" + nxt
        elif buf.endswith(("。", "！", "？", "；", "：")) and len(nxt) >= 12:
            buf += "\n" + nxt
        elif buf[-1].isascii() and buf[-1].isalnum() and nxt[0].isascii() and nxt[0].isalnum():
            buf += " " + nxt
        else:
            buf += nxt
    return clean_dingtalk_ocr_text(buf).strip()


def _derive_title(sender_name: str, content: str, session_name: str) -> str:
    first_line = next((ln.strip() for ln in content.splitlines() if ln.strip()), content.strip())
    if len(first_line) > 46:
        snippet = first_line[:44] + "…"
    else:
        snippet = first_line
    if sender_name and sender_name not in ("消息中心", session_name) and not snippet.startswith(sender_name):
        return f"{sender_name}：{snippet}"[:48]
    return snippet or session_name or "钉钉通知"


def parse_dingtalk_pane_lines(
    lines: list[tuple[int, int, str]],
    default_session_title: str = "钉钉工作通知",
) -> list[dict[str, Any]]:
    """
    Parse 2x-normalized DingTalk right-pane OCR lines (x, y, text) into
    structured notification/announcement items ready for ingest.
    """
    cleaned_rows: list[tuple[int, int, str]] = []
    for x, y, raw_txt in lines:
        txt = clean_dingtalk_ocr_text(raw_txt)
        if not _is_ui_noise(x, y, txt):
            cleaned_rows.append((int(x), int(y), txt))

    cleaned_rows.sort(key=lambda item: (item[1], item[0]))
    if not cleaned_rows:
        return []

    session_title = default_session_title
    body_rows: list[tuple[int, int, str]] = []
    header_captured = False

    for x, y, txt in cleaned_rows:
        if (
            not header_captured
            and 60 <= y <= 145
            and x < 450
            and not _is_centered_timestamp(x, txt)
            and len(txt) >= 2
        ):
            session_title = txt
            header_captured = True
            continue
        body_rows.append((x, y, txt))

    cards: list[dict[str, Any]] = []
    current_lines: list[str] = []
    current_sender = ""
    current_pub_at: Optional[str] = None
    pending_ts: Optional[str] = None
    last_y: Optional[int] = None
    just_saw_divider = False

    def flush_card() -> None:
        nonlocal current_lines, current_sender, current_pub_at
        if not current_lines:
            current_sender = ""
            current_pub_at = None
            return
        content = _join_ocr_lines(current_lines)
        if len(content) >= 6:
            sender = current_sender or session_title
            pub = current_pub_at
            core = re.sub(r"[\s\W_]+", "", content)[:120]
            digest = hashlib.sha256(f"{session_title}:{sender}:{core}".encode("utf-8")).hexdigest()[:24]
            cards.append(
                {
                    "external_id": f"dt:{digest}",
                    "session_name": session_title,
                    "sender_name": sender,
                    "title": _derive_title(sender, content, session_title),
                    "content": content,
                    "published_at": pub,
                }
            )
        current_lines = []
        current_sender = ""
        current_pub_at = None

    for x, y, txt in body_rows:
        if txt in ("查看详情", "展开全文", "点击查看"):
            flush_card()
            last_y = y
            just_saw_divider = False
            continue

        if _is_centered_timestamp(x, txt):
            flush_card()
            pending_ts = _parse_dingtalk_timestamp(txt) or pending_ts
            last_y = y
            just_saw_divider = True
            continue

        sender_match = _match_sender_tag(txt)
        if sender_match is not None:
            m_sender, m_ts = sender_match
            is_top_header = (
                m_sender == "消息中心"
                or not current_lines
                or just_saw_divider
            )
            if is_top_header:
                flush_card()
                current_sender = m_sender
                current_pub_at = m_ts or pending_ts
                pending_ts = None
            else:
                # Card footer line (e.g., "上课啦 11月18日 19:09")
                current_sender = m_sender
                current_pub_at = m_ts or current_pub_at or pending_ts
                pending_ts = None
                flush_card()
            last_y = y
            just_saw_divider = False
            continue

        if last_y is not None and (y - last_y) > 110 and current_lines:
            flush_card()
            if pending_ts:
                current_pub_at = pending_ts
                pending_ts = None

        if not current_lines and pending_ts and not current_pub_at:
            current_pub_at = pending_ts
            pending_ts = None

        current_lines.append(txt)
        last_y = y
        just_saw_divider = False

    flush_card()
    return cards


def run_windows_ocr_on_image(
    image_path: str,
    crop_right_pane: bool = True,
) -> list[tuple[int, int, str]]:
    """Run Windows WinRT OCR on an image file and return normalized (x, y, text) lines."""
    p = Path(image_path)
    if not p.is_file():
        raise FileNotFoundError(f"图像文件不存在: {image_path}")

    env = os.environ.copy()
    env["DT_OCR_IMG"] = str(p)
    env["DT_OCR_CROP_RIGHT"] = "1" if crop_right_pane else "0"

    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", _PS_OCR_SCRIPT],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=30,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"Windows OCR 执行失败: {err[:240]}")

    lines: list[tuple[int, int, str]] = []
    for raw_line in (proc.stdout or "").splitlines():
        m = re.match(r"^\[(-?\d+),(-?\d+)\]\s*(.+)$", raw_line.strip())
        if m:
            lines.append((int(m.group(1)), int(m.group(2)), m.group(3).strip()))
    return lines


def capture_live_dingtalk_window_image() -> dict[str, Any]:
    """Capture the open DingTalk desktop window via Win32 PrintWindow and extract OCR notifications."""
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", _PS_CAPTURE_SCRIPT],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
    except Exception as exc:
        return {"ok": False, "status": "offline", "error": f"调用窗口捕获失败: {exc}", "items": []}

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        return {"ok": False, "status": "error", "error": f"窗口捕获异常: {err[:220]}", "items": []}

    lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    result_line = next((ln for ln in reversed(lines) if ln.startswith(("OK|", "ERROR|"))), "")
    if not result_line:
        return {"ok": False, "status": "offline", "error": "未能获取钉钉窗口输出", "items": []}

    parts = result_line.split("|", 2)
    if parts[0] == "ERROR":
        err_msg = parts[2] if len(parts) >= 3 else "钉钉窗口不可用"
        return {"ok": False, "status": "offline", "error": err_msg, "items": []}

    img_path = parts[1]
    win_title = parts[2] if len(parts) >= 3 else ""
    try:
        ocr_lines = run_windows_ocr_on_image(img_path, crop_right_pane=True)
        items = parse_dingtalk_pane_lines(
            ocr_lines,
            default_session_title=win_title or "钉钉工作通知",
        )
        return {"ok": True, "status": "ok", "window_title": win_title, "items": items}
    except Exception as exc:
        return {"ok": False, "status": "error", "error": str(exc)[:240], "items": []}
    finally:
        try:
            Path(img_path).unlink(missing_ok=True)
        except Exception:
            pass


def _parse_iso_dt(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    cleaned = val.strip().replace("Z", "")
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(cleaned)
        return dt.replace(tzinfo=None) if dt.tzinfo else dt
    except ValueError:
        return None


async def ingest_dingtalk_items(
    session: Session,
    items: list[dict[str, Any]],
    channel: Optional[SourceChannel] = None,
    school_tag_override: str = "",
    source_name_override: str = "",
) -> dict[str, Any]:
    """Ingest extracted DingTalk notifications into RawMessage + NoticeCard."""
    if channel is None:
        channel = session.exec(
            select(SourceChannel).where(SourceChannel.source_type == "dingtalk")
        ).first()

    whitelist = parse_whitelist(get_setting(session, "dingtalk_session_whitelist", ""))
    created = 0
    duplicates = 0
    skipped = 0
    created_card_ids: list[int] = []

    for item in items:
        content = str(item.get("content") or "").strip()
        if not content:
            continue
        session_name = str(item.get("session_name") or "").strip()
        sender_name = str(item.get("sender_name") or session_name or "钉钉通知").strip()
        title = str(item.get("title") or "").strip()

        if whitelist and not any(
            w in hay for w in whitelist for hay in (session_name, sender_name, title, content) if hay
        ):
            skipped += 1
            continue

        ext_id = str(item.get("external_id") or "").strip()
        if not ext_id:
            core = re.sub(r"[\s\W_]+", "", content)[:120]
            digest = hashlib.sha256(f"{session_name}:{sender_name}:{core}".encode("utf-8")).hexdigest()[:24]
            ext_id = f"dt:{digest}"

        custom_name = source_name_override.strip()
        if custom_name and custom_name != "手动录入":
            ch_name = custom_name
        else:
            ch_name = session_name or (channel.name if channel else "钉钉通知与公告")

        school_tag = school_tag_override.strip() or (channel.school_tag if channel else "杭电")
        pub_dt = _parse_iso_dt(item.get("published_at"))

        outcome = await ingest_item(
            session,
            source_type="dingtalk",
            external_id=ext_id,
            title=title or _derive_title(sender_name, content, ch_name),
            raw_content=content,
            channel_id=channel.id if channel else None,
            channel_name=ch_name,
            school_tag=school_tag,
            sender_name=sender_name,
            source_url=str(item.get("source_url") or ""),
            attachments=item.get("attachments") or [],
            published_at=pub_dt,
        )
        if outcome.status == "created":
            created += 1
            if outcome.card_id:
                created_card_ids.append(outcome.card_id)
        elif outcome.status == "duplicate_raw":
            duplicates += 1
        else:
            skipped += 1

    return {
        "created": created,
        "duplicates": duplicates,
        "skipped": skipped,
        "total": len(items),
        "created_card_ids": created_card_ids,
    }


async def poll_local_dingtalk(session: Session, force: bool = False) -> dict[str, Any]:
    """Poll the locally running DingTalk desktop window when enabled."""
    channel = session.exec(
        select(SourceChannel).where(SourceChannel.source_type == "dingtalk")
    ).first()
    if channel and not channel.enabled and not force:
        return {"ok": True, "skipped": True}
    if not force and get_setting(session, "dingtalk_poll_enabled", "true").lower() != "true":
        return {"ok": True, "skipped": True}

    now = now_local()
    if channel:
        channel.last_check_at = now

    capture = capture_live_dingtalk_window_image()
    if not capture.get("ok"):
        err_msg = str(capture.get("error") or "未捕获到钉钉窗口")
        if channel:
            channel.status = capture.get("status", "offline")
            channel.last_error = err_msg[:280]
            session.add(channel)
            session.commit()
        return {"ok": False, "status": capture.get("status", "offline"), "error": err_msg}

    items = capture.get("items") or []
    res = await ingest_dingtalk_items(session, items, channel=channel)

    if channel:
        channel.status = "ok"
        channel.last_success_at = now_local()
        channel.last_error = None
        session.add(channel)
        session.commit()

    return {"ok": True, **res}
