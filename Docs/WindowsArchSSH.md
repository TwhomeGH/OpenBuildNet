# 從 Windows 操作 Arch Linux 建構節點

Windows 是日常開發與操作端，裝有 Arch Linux 的 MacBook Pro 是遠端建構節點。初次啟用 SSH 和核對主機金鑰需要在筆電上操作。之後可在 Windows 開 PowerShell，透過 SSH 更新程式、重建 Docker 映像、跑測試及查看結果。兩台先接在同一個區域網路。

## 在 Arch 筆電做一次設定

用日後要登入的 Arch 帳號執行。若套件已安裝，可跳過安裝。

```bash
sudo pacman -Syu openssh git python docker
sudo systemctl enable --now sshd docker
sudo usermod -aG docker "$USER"
ip -br -4 address
sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

記下 Arch 帳號、區域網路 IP 和主機金鑰指紋。新 SSH 工作階段會取得更新後的群組權限。Docker 群組具備相當於 root 的主機權限，只應加入受你信任的本機帳號。[ArchWiki OpenSSH](https://wiki.archlinux.org/title/OpenSSH) · [Docker 官方文件](https://docs.docker.com/engine/install/linux-postinstall/)

## 從 Windows 設定登入

PowerShell 中執行 `Get-Command ssh, scp, ssh-keygen`。若找不到指令，先安裝 Windows 選用功能 **OpenSSH 用戶端**。在 `$env:USERPROFILE\.ssh\config` 加入以下段落，將 IP 與帳號換成上一步記下的值。若已有設定檔，將段落加到既有內容中。

```sshconfig
Host build-arch
    HostName 192.168.1.50
    User archuser
    IdentityFile ~/.ssh/openbuildnet_arch
    IdentitiesOnly yes
```

在 PowerShell 建立有密碼片語的金鑰。若同名金鑰已存在，沿用該金鑰或改用新檔名。

```powershell
ssh-keygen -t ed25519 -f "$env:USERPROFILE/.ssh/openbuildnet_arch"
Get-Content "$env:USERPROFILE/.ssh/openbuildnet_arch.pub" |
    ssh build-arch 'umask 077; mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys'
ssh build-arch 'hostname; python --version; docker info'
```

首次連線先比對指紋，再接受主機金鑰並輸入 Arch 帳號密碼。若 Arch 禁用密碼登入，可從筆電終端將 Windows 的 `.pub` 公鑰追加到該帳號的 `~/.ssh/authorized_keys`。私鑰留在 Windows。需要讓 OpenBuildNet 的批次 SSH 連線使用有密碼片語的金鑰時，先啟動 Windows 的 `ssh-agent` 並用 `ssh-add` 載入私鑰。[Microsoft OpenSSH 金鑰管理](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_keymanagement)

## 從 VS Code 連線與開啟遠端資料夾

1. 在 Windows 的 VS Code 安裝 Microsoft 的 **Remote - SSH** 擴充功能（`ms-vscode-remote.remote-ssh`）。
2. 先在 PowerShell 確認 `ssh build-arch` 能登入。若設定檔已有 `Host build-arch`，VS Code 可直接沿用。也可在命令面板執行 `Remote-SSH: Add New SSH Host...`，輸入 SSH 指令並選擇 Windows 使用者的 `.ssh\config`。
3. 按 `Ctrl+Shift+P`，執行 `Remote-SSH: Connect to Host...`，選擇 `build-arch`。若詢問平台，選 Linux。首次連線會在筆電上設定 VS Code Server。
4. 左下角顯示 `SSH: build-arch` 後，選「檔案 → 開啟資料夾」，開啟 Arch 上的專案目錄。也可以先照下一節上傳，再開啟命令印出的遠端測試目錄。
5. 在遠端視窗開啟整合式終端機。可執行 `hostname` 確認所在主機，再跑 `docker build -t openbuildnet-dev:v0.1 docker/dev` 和 `python -B Testing/run_tests.py --suite integration`。

遠端視窗儲存的變更會直接寫到 Arch 上。若以 Windows 的 `F:\OpenBuildNet` 為主要開發目錄，請在本機視窗編輯，再按下一節上傳要測的版本。Remote - SSH 不會自動同步這兩份檔案。[VS Code Remote - SSH 官方文件](https://code.visualstudio.com/docs/remote/ssh)

## 從 Windows 傳送目前版本並遠端測試

從 Windows 的 repo 根目錄執行。這個方式會將目前工作目錄中的開發檔案傳到筆電，因此也能測試尚未提交的變更。每次解壓到獨立目錄，方便核對是哪一批測試。

```powershell
.\scripts\Send-ArchDevelopmentSnapshot.ps1
```

只驗證封裝內容時使用 `-PackageOnly`，不連線遠端。Docker 尚未就緒時，使用 `-UploadOnly` 先驗證上傳與解包。若尚未設定 `build-arch`，先在 Arch 終端執行 `whoami` 確認帳號，再用 `ip -br -4 address` 查詢 IPv4。選擇和 Windows 連到同一區網的 Wi-Fi 或有線介面。例如輸出為 `192.168.0.103/24`，SSH 位址只填 `192.168.0.103`。

回到 Windows PowerShell 執行以下範例，將 `user332` 和 `192.168.0.103` 換成自己的 Arch 帳號與區網 IPv4。

```powershell
.\scripts\Send-ArchDevelopmentSnapshot.ps1 -UploadOnly -SshHost user332@192.168.0.103
```

命令會印出遠端目錄，測試輸出直接回到 Windows。封裝批次保留在 `data/runs/<UTC>-worker-bundle/`，含 `payload/version.json` 與壓縮檔；Arch 端解壓在登入帳號的家目錄。筆電需要保持開機與連網。腳本若連不上 Docker，先透過 SSH 確認 `id -nG` 包含 `docker`，以及 `systemctl is-active docker` 回傳 `active`。

## 合蓋、睡眠與休眠

電源設定由 Arch 節點管理員手動套用。Windows 的 `Send-ArchDevelopmentSnapshot.ps1` 負責上傳開發檔案及執行測試。筆電平常也要使用時，先選「只停用合蓋睡眠」。若這台機器專供遠端派工，且需要避免桌面或閒置程式要求睡眠，再套用「專用節點停用 systemd 睡眠與休眠」。

在 Arch 上檢查 systemd 的設定、桌面是否接管合蓋事件，以及這次開機的睡眠紀錄。

```bash
cat /sys/class/dmi/id/product_name
cat /proc/acpi/button/lid/*/state
systemd-analyze cat-config systemd/logind.conf
systemd-analyze cat-config systemd/sleep.conf
systemd-inhibit --list
journalctl -b -u systemd-logind --no-pager | grep -Ei 'lid|suspend|hibernate'
```

若日誌有 `Lid closed.` 隨即出現 `Suspending...`，代表合蓋後確實進入睡眠。若 inhibitor 清單有 `handle-lid-switch`，先查持有者的桌面電源設定。桌面也可能透過自己的快捷鍵或閒置程式另外要求睡眠，日誌會顯示請求來源。[systemd logind 設定](https://www.freedesktop.org/software/systemd/man/latest/logind.conf.html)

### 只停用合蓋睡眠

在 Arch 建立 `/etc/systemd/logind.conf.d/90-openbuildnet-lid.conf`。可先用 `sudo mkdir -p /etc/systemd/logind.conf.d` 建立目錄，再用 `sudoedit` 編輯檔案。

```ini
[Login]
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=ignore
HandleLidSwitchDocked=ignore
```

### 專用節點停用 systemd 睡眠與休眠

若也要關閉桌面或閒置程式透過 systemd 要求的睡眠，在 `/etc/systemd/sleep.conf.d/90-openbuildnet-awake.conf` 加入以下設定。可先用 `sudo mkdir -p /etc/systemd/sleep.conf.d` 建立目錄，再用 `sudoedit` 編輯檔案。[systemd 睡眠設定](https://www.freedesktop.org/software/systemd/man/255/systemd-sleep.conf.html)

```ini
[Sleep]
AllowSuspend=no
AllowHibernation=no
AllowHybridSleep=no
AllowSuspendThenHibernate=no
```

### 多系統重新開機與驗收

如果同一台筆電安裝了 Arch、macOS 或 Windows，執行 `sudo reboot` 前先確認開機選單的預設項目，或安排人在現場選擇 Arch。重新開機會中斷 SSH。若韌體開到另一個系統、停在選單或等待磁碟解鎖，Arch 的 SSH 服務就還沒上線。

Intel MacBook Pro 2014 可在啟動時按住 **Option（⌥）** 進入 Apple 的啟動管理程式，選擇能進入 Arch 的 EFI 啟動項目。若該項目再開啟 GRUB 等開機選單，依實際配置選 Arch。[Apple 的 Intel Mac 開機組合鍵](https://support.apple.com/en-us/102603)

若打算靠 Wake-on-LAN 遠端喚醒，先針對實際使用的網路介面、韌體設定及電源狀態驗證。喚醒成功後仍依現有開機設定選擇系統。第一次測試請在能接觸筆電時進行。

重新進入 Arch 後，從 Windows 執行 `ssh -o BatchMode=yes build-arch 'cat /etc/os-release; uptime'`，確認連回的是 Arch。接上電源、保持通風，合蓋後再執行同一條指令，並於開蓋後核對本次開機的 logind 日誌。若要還原，移走上述新增的設定檔後重新開機。

2026-11-17 實測 MacBookPro11,1 在套用合蓋忽略設定並重開後，筆電維持合蓋時，Windows 的 `ssh -o BatchMode=yes build-arch uptime` 成功回傳。此結果確認當次合蓋時 SSH 可用。

## 進入雙節點驗收

上述流程可從 Windows 完成 Arch 上的單節點測試。要從 Windows 派工給 Arch，在 Arch 的驗收版本目錄中執行以下指令。入口使用登入帳號的 `~/.local/bin/openbuildnet-peer`，因此無須將該目錄加到 SSH 工作階段的 `PATH`。

```bash
mkdir -p ~/.local/bin ~/.local/share/openbuildnet
install -m 600 scripts/openbuildnet.py scripts/openbuildnet_peer.py scripts/worker_events.py scripts/bounded_process.py scripts/version_info.py ~/.local/share/openbuildnet/
install -m 600 version.json ~/.local/share/openbuildnet/
cat > ~/.local/bin/openbuildnet-peer <<'EOF'
#!/bin/sh
exec python "$HOME/.local/share/openbuildnet/openbuildnet_peer.py" "$@"
EOF
chmod 700 ~/.local/bin/openbuildnet-peer
```

之後更新接收端時，在新的遠端版本目錄重新執行上面的 `install` 指令。接收端會從 `version.json` 回報 `worker_version`；回到 Windows 用 `status` 比對。優先比對 worker 程式內容的 `content_sha256`，相同即使 commit 不同也算一致；文件、Web 或本機 dashboard 的提交不會讓 worker 被標成落後。worker 未回報內容雜湊時退回 release／commit 比對；內容不同、協定不同或 worker 自身標記 dirty 時回傳 1。

```powershell
python scripts/openbuildnet_peer.py status build-arch
```

版本一致後再查詢能力，並依回報的平台提交範例。其他操作見[開發手冊](Development.md#雙節點協作)。

```powershell
python scripts/openbuildnet_peer.py capabilities build-arch
python scripts/openbuildnet_peer.py submit build-arch examples/single-node-task.json --platform linux/amd64
```

要驗收 Arch 反向派工給 Windows，Windows 也要啟用 OpenSSH Server、設定 Arch 端的公鑰與 Windows 的接收入口。這個方向仍可坐在 Windows 前操作，先 SSH 登入 Arch，再從 Arch 執行提交指令。初次連線同樣要從可信管道核對 Windows 主機金鑰。

## 原子更新與回滾

初次安裝仍照上一節建立 wrapper、`contracts-venv` 與政策。之後更新與回滾直接從 Windows 執行：

```powershell
python scripts/deploy_worker.py deploy build-arch
python scripts/deploy_worker.py deploy build-arch --force
python scripts/deploy_worker.py rollback build-arch
```

### 版本包 manifest

每次封裝會在 `data/runs/<UTC>-<commit>-worker-release/manifest.json` 產生契約：

- `release_id`：commit 前 12 碼加 worker 內容 SHA-256 前 12 碼；同內容重包仍是同一識別
- `archive.sha256`／`size`：壓縮檔完整性與大小
- `worker.protocol_version`／`features`：安裝後由 `capabilities` 回報並核對
- `compatibility.min_bootstrap`／`min_dashboard`、`channel`、`yanked`／`expires_at`
- `signature`：Ed25519 簽章，涵蓋排除 `signature` 欄位後的 canonical manifest；包含 `algorithm`、`key_id`、`value`
- `created_at`／`built_at` 是 UTC；部署 CLI 會另外印出本地封裝時間與 UTC 偏移，目錄名維持 UTC

簽章金鑰：

```powershell
openssl genpkey -algorithm ed25519 -out data/release-signing-key.pem
openssl pkey -in data/release-signing-key.pem -pubout -out config/release-public-key.pem
```

- 私鑰 `data/release-signing-key.pem` 由 Git 忽略，**不要備份到專案目錄內**；遺失私鑰後無法簽新版本，必須以新的公鑰重新建立 worker 信任。
- 公鑰 `config/release-public-key.pem` 進版控，是目前的信任根。
- 輪替或遺失：先產新金鑰並更新 `config/release-public-key.pem`；在 worker 移除舊 trust 檔，再以 `--force` 部署，讓新簽章與新公鑰重新建立信任：

```powershell
ssh build-arch 'rm -f ~/.local/share/openbuildnet/trust/release-public-key.pem'
python scripts/deploy_worker.py deploy --all --force
```

移除 trust 前先確認新私鑰已離線備份；這是明確的信任重置，不是一般更新。
- 封裝產生 `manifest.canonical.json` 與 `manifest.signature.bin`；部署上傳後，worker 會用 `~/.local/share/openbuildnet/trust/release-public-key.pem` 驗簽。第一次部署若 trust 檔不存在，會先用上傳的公鑰驗簽，成功後才寫入 trust；日後固定使用該檔，輪替需明確替換。

`version.json` 同步寫入 `release_id`、`content_sha256`、`protocol_version` 與 `features`。`content_sha256` 只涵蓋 worker payload（程式檔與 schemas），不含文件、Web 與本機工具。部署流程是：

1. 封裝、簽章並以本機公鑰驗證 manifest、archive 雜湊。
2. 若 worker 已回報相同 `content_sha256`，直接略過；舊 worker 沒有內容雜湊時才退回 `release_id`。`--force` 才重新安裝。
3. 上傳 manifest、canonical payload、簽章與公鑰；worker 先以 trust 公鑰驗簽，再驗 archive SHA-256。
4. 解壓並核對 `version.json` 的 release_id；切換後以 `capabilities` 核對 release_id 與 protocol，不符或安裝失敗就切回上一版。

- 程式安裝在 `~/.local/share/openbuildnet/releases/<UTC>-<commit>/`，`releases/current` 指向目前版本；穩定路徑的 `.py` 與 `schemas` 是指向 `current` 的符號連結，SSH 強制命令與 monitor 服務不需要跟著改。
- 第一次部署會把原本的扁平檔案移到 `releases/legacy-<id>/`；`private/` 與 `contracts-venv/` 留在原處。
- scripts／schemas 有未提交變更時預設拒絕。
- monitor 服務若已啟用會自動重啟；重啟失敗只警告，不影響已完成切換的接收端。

### 批次狀態與部署

```powershell
python -B scripts/openbuildnet_peer.py status --all
python -B scripts/deploy_worker.py deploy --all
python -B scripts/deploy_worker.py rollback --all
```

- 節點清單讀 `config/dashboard.toml`；`--config` 可指定其他 TOML。
- `status --all` 優先比對 `content_sha256`，其次才是 release／commit／`protocol_version`；worker 未回報內容雜湊時仍明確檢查 commit 與協定，不會靜默當成正常。
- `deploy --all` 只封裝一次，逐節點部署；`content_sha256` 相同（或舊 worker 的 `release_id` 相同）的節點略過，其他節點照常處理。
- 單一節點失敗不中止其他節點；批次結束以退出碼 1 表示有節點失敗，並列出每個節點的結果。
- `--force` 可對全部節點重裝；`--allow-dirty` 只在明確要部署未提交內容時使用。

## Arch 常駐資源監看

先依上一節更新接收程式，再從 Arch 的專案版本目錄安裝使用者服務。

```bash
mkdir -p ~/.config/systemd/user
install -m 600 scripts/openbuildnet-monitor.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now openbuildnet-monitor.service
systemctl --user status openbuildnet-monitor.service --no-pager
```

服務在空閒時等待 PSI 事件並依設定定期核對，診斷命令的 `worker_monitor` 會顯示最近報告。排程與降級欄位見 [Worker 資源規格](WorkerResources.md#取樣排程與設定)。更新程式後執行 `systemctl --user restart openbuildnet-monitor.service`。排查服務錯誤可用 `journalctl --user -u openbuildnet-monitor.service -n 40 --no-pager`。

使用者服務跟隨使用者管理程序的生命週期。若要開機後、尚未登入或已登出時仍維持服務，在 Arch 執行 `sudo loginctl enable-linger "$USER"`，再用 `loginctl show-user "$USER" -p Linger` 確認。這台筆電目前實測服務啟動成功，開機未登入情境仍待驗收。要停止此服務可用 `systemctl --user disable --now openbuildnet-monitor.service`。

## 受限金鑰與根請求授權

新入口使用獨立 SSH 金鑰，在 authorized_keys 的強制命令中綁定 caller_id，並引用接收端私有政策檔。先從 Arch 的專案版本目錄安裝授權程式及 Schema。

```bash
install -m 600 scripts/authorized_receiver.py scripts/build_authorization.py scripts/contract_validation.py scripts/version_info.py ~/.local/share/openbuildnet/
mkdir -p ~/.local/share/openbuildnet/schemas
install -m 600 schemas/*.schema.json ~/.local/share/openbuildnet/schemas/
python -m venv ~/.local/share/openbuildnet/contracts-venv
~/.local/share/openbuildnet/contracts-venv/bin/python -m pip install -r requirements-contracts.txt
```

基礎接收程式也要依前面的 install 步驟更新。新的開發快照已包含 schemas 與 requirements-contracts.txt。依[政策範例](../examples/policies/build-receiver.json)設定本機節點、服務、已登記的呼叫者、有效期限及允許操作，並將政策檔保存在只有節點管理帳號能修改的位置。

專用公鑰在 authorized_keys 中使用 restrict、來源 IP 限制，以及下列形式的強制命令。實際命令需使用完整路徑，將身分與政策替換為管理員核准的值。

```text
/home/archuser/.local/share/openbuildnet/contracts-venv/bin/python -B /home/archuser/.local/share/openbuildnet/openbuildnet_peer.py receive --caller-id node:approved-submitter --policy /home/archuser/.local/share/openbuildnet/private/build-policy.json --schema-directory /home/archuser/.local/share/openbuildnet/schemas
```

從 Windows 使用受限別名與新格式請求提交。

```powershell
python scripts/openbuildnet_peer.py invoke build-arch-authorized <請求JSON路徑> --output <既有目錄>
```

請求中的時間、caller_id、目標服務、政策與授權修訂須符合實際配置，內嵌輸入的根請求使用空 input_refs。詳細欄位見[請求契約](RequestContract.md#已接入的根建構請求)。

本次實測建立 Windows 的 build-arch-authorized 別名與專用無密碼片語金鑰 openbuildnet_arch_worker，Arch 端由來源 IP、強制命令及本地政策限制用途。開發授權有效 24 小時，到期後需由節點管理員核准更新。管理員可在私有政策中將該授權的 revoked 設為 true，後續操作及結果重送即會拒絕。執行中即時撤銷尚待實作。
