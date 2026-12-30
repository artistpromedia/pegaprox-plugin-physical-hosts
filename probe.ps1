# Optional Windows OpenSSH forced-command probe. Use a non-administrator account.
$ErrorActionPreference = 'Stop'
$cfg = Get-Content -LiteralPath "$env:ProgramData\PhysicalHosts\probe.json" -Raw | ConvertFrom-Json
$os = Get-CimInstance Win32_OperatingSystem
$system = Get-CimInstance Win32_ComputerSystem
$cpu = Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'"
$net = Get-NetAdapterStatistics
$volumes = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Where-Object { $_.Size -gt 0 } | ForEach-Object {
    @{ path=$_.DeviceID; size=$_.Size; free=$_.FreeSpace }
})
$services = @{}
foreach ($name in $cfg.services) {
    if ($name -notmatch '^[a-zA-Z0-9_.-]+$') { throw 'Invalid service' }
    $svc = Get-Service -Name $name -ErrorAction SilentlyContinue
    $services[$name] = if (!$svc) { 'unknown' } elseif ($svc.Status -eq 'Running') { 'active' } else { 'inactive' }
}
$health = @{}
try {
    foreach ($disk in Get-PhysicalDisk) {
        $health["Disk $($disk.DeviceId)"] = switch ($disk.HealthStatus) {
            'Healthy' { 'ok' }
            'Unknown' { 'unknown' }
            default { 'critical' }
        }
    }
} catch { $health['Storage'] = 'unknown' }
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
@{
    id=$cfg.id; schema=1; os=$os.Caption; cores=$system.NumberOfLogicalProcessors
    ram=([long]$os.TotalVisibleMemorySize * 1024); available=([long]$os.FreePhysicalMemory * 1024)
    uptime=[long]((Get-Date) - $os.LastBootUpTime).TotalSeconds
    cpu=$cpu.PercentProcessorTime; load=$null; temp=$null
    rx=($net | Measure-Object -Property ReceivedBytes -Sum).Sum
    tx=($net | Measure-Object -Property SentBytes -Sum).Sum
    volumes=$volumes; services=$services; health=$health; updates=$null
} | ConvertTo-Json -Compress -Depth 5
