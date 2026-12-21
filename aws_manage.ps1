<#
.SYNOPSIS
    Cost-optimized AWS lifecycle manager for AI Travel Booking System.

.DESCRIPTION
    Manages ONLY isolated resources tagged `Project=ai-travel-booking-system`.
    Includes hard safety guards to NEVER touch `aws_bank` or any unrelated AWS resources.
    Provisions a 4-hour auto-shutdown systemd timer on EC2 so compute charges automatically
    stop after 4 hours even if you forget to shut it down manually.

.EXAMPLE
    .\aws_manage.ps1 -Action status
    .\aws_manage.ps1 -Action deploy
    .\aws_manage.ps1 -Action start
    .\aws_manage.ps1 -Action stop
    .\aws_manage.ps1 -Action teardown
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("status", "deploy", "start", "stop", "teardown")]
    [string]$Action,

    [string]$Region = "",
    [string]$InstanceType = "t3.small",
    [int]$AutoShutdownHours = 4,
    [string]$RepoUrl = "https://github.com/Rajendra4512/AI_Travel_booking_system.git",
    [switch]$Force
)

$ErrorActionPreference = "Stop"

# ── Isolated Resource Constants (NEVER collides with aws_bank) ────────────────
$ProjectTag      = "ai-travel-booking-system"
$InstanceName    = "ai-travel-booking-ec2"
$SgName          = "ai-travel-booking-sg"
$KeyName         = "ai-travel-booking-key"
$AppPort         = 6041
$KeyDir          = Join-Path $PSScriptRoot ".aws-keys"
$KeyFile         = Join-Path $KeyDir "$KeyName.pem"
$LocalEnvFile    = Join-Path $PSScriptRoot ".env"

if ([string]::IsNullOrWhiteSpace($Region)) {
    $Region = (aws configure get region 2>$null)
    if ([string]::IsNullOrWhiteSpace($Region)) { $Region = "ap-southeast-2" }
}

function Assert-AwsAuthenticated {
    $id = aws sts get-caller-identity --region $Region --output json 2>$null
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($id)) {
        throw "AWS CLI is not authenticated or session expired. Run 'aws login' first, then retry."
    }
    return ($id | ConvertFrom-Json)
}

function Assert-NotAwsBank([string]$Value, [string]$Context) {
    if ($Value -match "aws_bank|aws-bank|bank") {
        throw "SAFETY ABORT: Refusing to touch resource '$Value' ($Context) because it matches protected 'aws_bank' pattern."
    }
}

function Get-TravelInstance {
    $raw = aws ec2 describe-instances `
        --region $Region `
        --filters "Name=tag:Project,Values=$ProjectTag" "Name=instance-state-name,Values=pending,running,stopping,stopped" `
        --query "Reservations[].Instances[]" `
        --output json
    if ($LASTEXITCODE -ne 0) { throw "Failed to query EC2 instances." }
    $instances = $raw | ConvertFrom-Json
    if (-not $instances -or $instances.Count -eq 0) { return $null }
    $inst = $instances[0]
    $nameTag = ($inst.Tags | Where-Object { $_.Key -eq "Name" } | Select-Object -First 1).Value
    Assert-NotAwsBank $nameTag "EC2 Instance $($inst.InstanceId)"
    return $inst
}

function Wait-ForHealth([string]$PublicIp, [int]$MaxAttempts = 40) {
    $url = "http://${PublicIp}:${AppPort}/_stcore/health"
    Write-Host "Waiting for Streamlit health check at $url ..." -ForegroundColor Cyan
    for ($i = 1; $i -le $MaxAttempts; $i++) {
        try {
            $resp = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 5
            if ($resp.StatusCode -eq 200 -and $resp.Content.Trim() -eq "ok") {
                Write-Host "HEALTHY: $url returned 'ok'." -ForegroundColor Green
                return $true
            }
        } catch {
            # Still starting up
        }
        Start-Sleep -Seconds 6
    }
    Write-Warning "Health check timed out at $url. Check container logs via SSH."
    return $false
}

function Show-Status {
    $caller = Assert-AwsAuthenticated
    Write-Host "=== AI Travel Booking System — AWS Status ($Region | Account $($caller.Account)) ===" -ForegroundColor Cyan
    $inst = Get-TravelInstance
    if (-not $inst) {
        Write-Host "EC2 Instance ($InstanceName): NOT DEPLOYED" -ForegroundColor Yellow
    } else {
        $ip = if ($inst.PublicIpAddress) { $inst.PublicIpAddress } else { "N/A (stopped)" }
        Write-Host "Instance ID     : $($inst.InstanceId)"
        Write-Host "Instance Type   : $($inst.InstanceType)"
        Write-Host "State           : $($inst.State.Name)" -ForegroundColor $(if ($inst.State.Name -eq "running") { "Green" } else { "Yellow" })
        Write-Host "Public IP       : $ip"
        Write-Host "Auto-Shutdown   : ${AutoShutdownHours}h after boot (systemd OnBootSec=${AutoShutdownHours}h -> EC2 stop)"
        if ($inst.State.Name -eq "running" -and $inst.PublicIpAddress) {
            Write-Host "Live App URL    : http://$($inst.PublicIpAddress):$AppPort" -ForegroundColor Green
            try {
                $h = (Invoke-WebRequest -Uri "http://$($inst.PublicIpAddress):$AppPort/_stcore/health" -UseBasicParsing -TimeoutSec 5).Content.Trim()
                Write-Host "Health Endpoint : $h" -ForegroundColor Green
            } catch {
                Write-Host "Health Endpoint : unreachable (container may still be booting)" -ForegroundColor Yellow
            }
        }
    }

    $sgId = aws ec2 describe-security-groups --region $Region --filters "Name=group-name,Values=$SgName" --query "SecurityGroups[0].GroupId" --output text 2>$null
    Write-Host "Security Group  : $(if ($sgId -and $sgId -ne 'None') { "$SgName ($sgId)" } else { 'NOT CREATED' })"
    Write-Host "Safety Check    : Scoped strictly to tag Project=$ProjectTag (aws_bank untouched)." -ForegroundColor DarkGray
}

function Invoke-Deploy {
    $caller = Assert-AwsAuthenticated
    Write-Host "=== Deploying AI Travel Booking System to AWS ($Region | Account $($caller.Account)) ===" -ForegroundColor Cyan

    if (-not (Test-Path $LocalEnvFile)) {
        throw "Local .env file not found at $LocalEnvFile. Populate your API keys before deploying."
    }

    $existing = Get-TravelInstance
    if ($existing) {
        Write-Host "Instance $($existing.InstanceId) already exists (state: $($existing.State.Name)). Use '-Action start' or '-Action teardown' first." -ForegroundColor Yellow
        Show-Status
        return
    }

    # 1. Detect caller public IP for restricted SSH (/32)
    $myIp = (Invoke-RestMethod -Uri "https://checkip.amazonaws.com" -TimeoutSec 10).Trim()
    Write-Host "Restricting SSH port 22 to your IP: $myIp/32" -ForegroundColor Cyan

    # 2. Default VPC & latest Ubuntu 24.04 LTS AMI in target region
    $vpcId = (aws ec2 describe-vpcs --region $Region --filters "Name=isDefault,Values=true" --query "Vpcs[0].VpcId" --output text).Trim()
    if (-not $vpcId -or $vpcId -eq "None") { throw "No default VPC found in $Region." }

    $amiId = (aws ssm get-parameter --region $Region --name "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id" --query "Parameter.Value" --output text).Trim()
    if (-not $amiId) { throw "Failed to resolve Ubuntu 24.04 AMI in $Region." }
    Write-Host "Using VPC: $vpcId | AMI: $amiId | Type: $InstanceType"

    # 3. Create or reuse isolated Security Group
    $sgId = (aws ec2 describe-security-groups --region $Region --filters "Name=group-name,Values=$SgName" "Name=vpc-id,Values=$vpcId" --query "SecurityGroups[0].GroupId" --output text 2>$null).Trim()
    if (-not $sgId -or $sgId -eq "None") {
        $sgTags = "ResourceType=security-group,Tags=[{Key=Name,Value=$SgName},{Key=Project,Value=$ProjectTag},{Key=ManagedBy,Value=aws_manage.ps1}]"
        $sgId = (aws ec2 create-security-group `
            --region $Region `
            --group-name $SgName `
            --description "Isolated SG for AI Travel Booking System (port $AppPort + SSH)" `
            --vpc-id $vpcId `
            --tag-specifications $sgTags `
            --query "GroupId" --output text).Trim()
        aws ec2 authorize-security-group-ingress --region $Region --group-id $sgId --protocol tcp --port $AppPort --cidr "0.0.0.0/0" | Out-Null
        aws ec2 authorize-security-group-ingress --region $Region --group-id $sgId --protocol tcp --port 22 --cidr "$myIp/32" | Out-Null
        Write-Host "Created Security Group: $SgName ($sgId)" -ForegroundColor Green
    } else {
        Write-Host "Reusing Security Group: $SgName ($sgId)"
    }

    # 4. Create or reuse isolated Key Pair
    New-Item -ItemType Directory -Force -Path $KeyDir | Out-Null
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $existingKey = aws ec2 describe-key-pairs --region $Region --key-names $KeyName --query "KeyPairs[0].KeyName" --output text 2>$null
    $kpExit = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    if ($kpExit -ne 0 -or -not $existingKey -or $existingKey -eq "None") {
        $kpTags = "ResourceType=key-pair,Tags=[{Key=Name,Value=$KeyName},{Key=Project,Value=$ProjectTag}]"
        $pem = aws ec2 create-key-pair `
            --region $Region `
            --key-name $KeyName `
            --tag-specifications $kpTags `
            --query "KeyMaterial" --output text
        $pemText = (($pem -join "`n") -replace "`r`n", "`n").Trim() + "`n"
        [System.IO.File]::WriteAllText($KeyFile, $pemText, (New-Object System.Text.UTF8Encoding($false)))
        icacls $KeyFile /inheritance:r /grant:r "$($env:USERNAME):(R)" | Out-Null
        Write-Host "Created Key Pair: $KeyName -> $KeyFile" -ForegroundColor Green
    } elseif (-not (Test-Path $KeyFile)) {
        throw "Key pair '$KeyName' exists in AWS but local file $KeyFile is missing. Delete it or run teardown."
    }

    # 5. UserData: install Docker + Compose + 4-hour auto-shutdown systemd timer
    $userDataTemplate = @'
#!/bin/bash
set -euxo pipefail

# Install Docker Engine + Compose plugin + git
apt-get update
apt-get install -y ca-certificates curl git gnupg
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
usermod -aG docker ubuntu
systemctl enable --now docker

# Configure automatic __AUTO_SHUTDOWN_HOURS__-hour shutdown after every boot
cat <<'EOF' > /etc/systemd/system/ai-travel-autoshutdown.service
[Unit]
Description=Auto-shutdown AI Travel Booking EC2 to save AWS cost

[Service]
Type=oneshot
ExecStart=/sbin/shutdown -h now "Scheduled __AUTO_SHUTDOWN_HOURS__h auto-shutdown for AI Travel Booking System"
EOF

cat <<'EOF' > /etc/systemd/system/ai-travel-autoshutdown.timer
[Unit]
Description=Trigger EC2 shutdown __AUTO_SHUTDOWN_HOURS__ hours after boot

[Timer]
OnBootSec=__AUTO_SHUTDOWN_HOURS__h
Unit=ai-travel-autoshutdown.service

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now ai-travel-autoshutdown.timer

# Clone app repository & aviationstack-mcp dependency
mkdir -p /opt/ai-travel
chown -R ubuntu:ubuntu /opt/ai-travel
sudo -u ubuntu git clone __REPO_URL__ /opt/ai-travel/app
sudo -u ubuntu git clone https://github.com/Pradumnasaraf/aviationstack-mcp.git /opt/ai-travel/app/aviationstack-mcp
touch /opt/ai-travel/.cloud_init_ready
'@
    $userData = $userDataTemplate.Replace("__AUTO_SHUTDOWN_HOURS__", "$AutoShutdownHours").Replace("__REPO_URL__", $RepoUrl)
    $userDataFile = Join-Path $KeyDir "userdata.sh"
    [System.IO.File]::WriteAllText($userDataFile, ($userData -replace "`r`n", "`n"), (New-Object System.Text.UTF8Encoding($false)))

    # 6. Launch EC2 instance with shutdown-behavior=stop and 20GB gp3 volume
    $instTags = "ResourceType=instance,Tags=[{Key=Name,Value=$InstanceName},{Key=Project,Value=$ProjectTag},{Key=ManagedBy,Value=aws_manage.ps1},{Key=AutoShutdownHours,Value=$AutoShutdownHours}]"
    $bdmFile = Join-Path $KeyDir "bdm.json"
    [System.IO.File]::WriteAllText($bdmFile, '[{"DeviceName":"/dev/sda1","Ebs":{"VolumeSize":20,"VolumeType":"gp3","DeleteOnTermination":true}}]', (New-Object System.Text.UTF8Encoding($false)))
    $instanceId = (aws ec2 run-instances `
        --region $Region `
        --image-id $amiId `
        --instance-type $InstanceType `
        --key-name $KeyName `
        --security-group-ids $sgId `
        --instance-initiated-shutdown-behavior stop `
        --block-device-mappings "file://$bdmFile" `
        --user-data "file://$userDataFile" `
        --tag-specifications $instTags `
        --query "Instances[0].InstanceId" --output text).Trim()

    Write-Host "Launched EC2 Instance: $instanceId. Waiting for running state..." -ForegroundColor Green
    aws ec2 wait instance-running --region $Region --instance-ids $instanceId

    $publicIp = (aws ec2 describe-instances --region $Region --instance-ids $instanceId --query "Reservations[0].Instances[0].PublicIpAddress" --output text).Trim()
    Write-Host "Instance running at Public IP: $publicIp. Waiting for Docker bootstrap..." -ForegroundColor Cyan

    # Wait for SSH + cloud-init marker
    $ready = $false
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    for ($i = 1; $i -le 45; $i++) {
        $chk = ssh -i $KeyFile -o StrictHostKeyChecking=no -o BatchMode=yes -o ConnectTimeout=5 "ubuntu@$publicIp" "test -f /opt/ai-travel/.cloud_init_ready && echo READY" 2>$null
        if ($chk -eq "READY") { $ready = $true; break }
        Start-Sleep -Seconds 8
    }
    $ErrorActionPreference = $prevEap
    if (-not $ready) { throw "Timed out waiting for cloud-init on $publicIp. Inspect /var/log/cloud-init-output.log via SSH." }

    # 7. Upload local .env securely over SCP and start Docker Compose
    Write-Host "Uploading .env securely via SCP and building containers..." -ForegroundColor Cyan
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    scp -i $KeyFile -o StrictHostKeyChecking=no $LocalEnvFile "ubuntu@${publicIp}:/opt/ai-travel/app/.env"
    if ($LASTEXITCODE -ne 0) { $ErrorActionPreference = $prevEap; throw "SCP of .env failed." }
    ssh -i $KeyFile -o StrictHostKeyChecking=no "ubuntu@$publicIp" "chmod 600 /opt/ai-travel/app/.env && cd /opt/ai-travel/app && docker compose up --build -d"
    $sshExit = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    if ($sshExit -ne 0) { throw "Remote 'docker compose up --build -d' failed." }

    Wait-ForHealth -PublicIp $publicIp | Out-Null
    Write-Host ""
    Write-Host "LIVE URL      : http://${publicIp}:${AppPort}" -ForegroundColor Green
    Write-Host "AUTO-SHUTDOWN : Automatically stops ${AutoShutdownHours}h after boot." -ForegroundColor Yellow
    Write-Host "STOP EARLY    : .\aws_manage.ps1 -Action stop" -ForegroundColor Cyan
    Write-Host "FULL TEARDOWN : .\aws_manage.ps1 -Action teardown" -ForegroundColor Cyan
}

function Invoke-Start {
    Assert-AwsAuthenticated | Out-Null
    $inst = Get-TravelInstance
    if (-not $inst) {
        throw "No '$InstanceName' instance found. Run '.\aws_manage.ps1 -Action deploy' first."
    }
    Assert-NotAwsBank $inst.InstanceId "start"
    if ($inst.State.Name -eq "running") {
        Write-Host "Instance $($inst.InstanceId) is already running." -ForegroundColor Green
    } else {
        Write-Host "Starting $($inst.InstanceId) ($InstanceName)..." -ForegroundColor Cyan
        aws ec2 start-instances --region $Region --instance-ids $inst.InstanceId | Out-Null
        aws ec2 wait instance-running --region $Region --instance-ids $inst.InstanceId
    }
    $publicIp = (aws ec2 describe-instances --region $Region --instance-ids $inst.InstanceId --query "Reservations[0].Instances[0].PublicIpAddress" --output text).Trim()
    Wait-ForHealth -PublicIp $publicIp | Out-Null
    Write-Host "LIVE URL      : http://${publicIp}:${AppPort}" -ForegroundColor Green
    Write-Host "AUTO-SHUTDOWN : Fresh ${AutoShutdownHours}h countdown started on boot." -ForegroundColor Yellow
}

function Invoke-Stop {
    Assert-AwsAuthenticated | Out-Null
    $inst = Get-TravelInstance
    if (-not $inst) {
        Write-Host "No '$InstanceName' instance found. Nothing to stop." -ForegroundColor Yellow
        return
    }
    Assert-NotAwsBank $inst.InstanceId "stop"
    if ($inst.State.Name -eq "stopped") {
        Write-Host "Instance $($inst.InstanceId) is already stopped ($0/hr compute)." -ForegroundColor Green
        return
    }
    Write-Host "Stopping $($inst.InstanceId) ($InstanceName) to halt compute billing..." -ForegroundColor Yellow
    aws ec2 stop-instances --region $Region --instance-ids $inst.InstanceId | Out-Null
    aws ec2 wait instance-stopped --region $Region --instance-ids $inst.InstanceId
    Write-Host "STOPPED: $($inst.InstanceId). Compute cost is now $0/hr (aws_bank untouched)." -ForegroundColor Green
}

function Invoke-Teardown {
    Assert-AwsAuthenticated | Out-Null
    if (-not $Force) {
        $confirm = Read-Host "Type 'DELETE-TRAVEL-APP' to permanently delete ONLY $ProjectTag AWS resources (aws_bank is untouched)"
        if ($confirm -ne "DELETE-TRAVEL-APP") {
            Write-Host "Teardown cancelled." -ForegroundColor Yellow
            return
        }
    }

    $inst = Get-TravelInstance
    if ($inst) {
        Assert-NotAwsBank $inst.InstanceId "terminate"
        Write-Host "Terminating $($inst.InstanceId) ($InstanceName)..." -ForegroundColor Yellow
        aws ec2 terminate-instances --region $Region --instance-ids $inst.InstanceId | Out-Null
        aws ec2 wait instance-terminated --region $Region --instance-ids $inst.InstanceId
        Write-Host "Terminated $($inst.InstanceId) and its EBS volume." -ForegroundColor Green
    }

    $sgId = (aws ec2 describe-security-groups --region $Region --filters "Name=group-name,Values=$SgName" --query "SecurityGroups[0].GroupId" --output text 2>$null).Trim()
    if ($sgId -and $sgId -ne "None") {
        Assert-NotAwsBank $SgName "delete-security-group"
        aws ec2 delete-security-group --region $Region --group-id $sgId
        Write-Host "Deleted Security Group: $SgName ($sgId)." -ForegroundColor Green
    }

    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $kp = aws ec2 describe-key-pairs --region $Region --key-names $KeyName --query "KeyPairs[0].KeyName" --output text 2>$null
    $kpExit = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    if ($kpExit -eq 0 -and $kp -and $kp -ne "None") {
        Assert-NotAwsBank $KeyName "delete-key-pair"
        aws ec2 delete-key-pair --region $Region --key-name $KeyName
        Write-Host "Deleted Key Pair: $KeyName." -ForegroundColor Green
    }

    if (Test-Path $KeyDir) {
        Remove-Item -Recurse -Force $KeyDir
    }
    Write-Host "TEARDOWN COMPLETE: Ongoing AWS cost for $ProjectTag is now $0.00/month (aws_bank untouched)." -ForegroundColor Green
}

switch ($Action) {
    "status"   { Show-Status }
    "deploy"   { Invoke-Deploy }
    "start"    { Invoke-Start }
    "stop"     { Invoke-Stop }
    "teardown" { Invoke-Teardown }
}
