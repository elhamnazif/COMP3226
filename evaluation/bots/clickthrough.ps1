# stops your real mouse from reaching the bot browser windows, so it's not
# recorded as the bot moving. Ctrl+C to stop
Add-Type -Name Win -Namespace Demo -MemberDefinition @"
public delegate bool EnumProc(System.IntPtr h, System.IntPtr p);
[DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc f, System.IntPtr p);
[DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(System.IntPtr h, out uint pid);
[DllImport("user32.dll")] public static extern int GetWindowLong(System.IntPtr h, int i);
[DllImport("user32.dll")] public static extern int SetWindowLong(System.IntPtr h, int i, int v);
[DllImport("user32.dll")] public static extern bool SetLayeredWindowAttributes(System.IntPtr h, uint k, byte a, uint f);
[DllImport("user32.dll")] public static extern bool IsWindowVisible(System.IntPtr h);
"@

$LAYERED_TRANSPARENT = 0x80020
Write-Host "Watching for Playwright browser windows..."
while ($true) {
    $pids = Get-Process chrome -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -like "*\ms-playwright\*" } |
        ForEach-Object { [uint32]$_.Id }
    if ($pids) {
        [Demo.Win]::EnumWindows({
            param($h, $p)
            $procId = 0
            [Demo.Win]::GetWindowThreadProcessId($h, [ref]$procId) | Out-Null
            if ($pids -contains $procId -and [Demo.Win]::IsWindowVisible($h)) {
                $style = [Demo.Win]::GetWindowLong($h, -20)
                if (($style -band $LAYERED_TRANSPARENT) -ne $LAYERED_TRANSPARENT) {
                    [Demo.Win]::SetWindowLong($h, -20, $style -bor $LAYERED_TRANSPARENT) | Out-Null
                    [Demo.Win]::SetLayeredWindowAttributes($h, 0, 255, 2) | Out-Null
                    Write-Host "Ignoring real mouse on window $h"
                }
            }
            return $true
        }, [IntPtr]::Zero) | Out-Null
    }
    Start-Sleep -Milliseconds 300
}
