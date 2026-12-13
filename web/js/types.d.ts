/** 前端模組使用的資料形狀；只供 TypeDoc 與 JSDoc，不會進入瀏覽器執行。 */

/** worker 回報的程式版本。 */
export interface WorkerVersion {
  /** 完整 git commit。 */
  commit: string | null;
  /** scripts／schemas 是否含未提交變更。 */
  dirty: boolean | null;
  /** 打包時間。 */
  built_at: string | null;
  /** bundle、git 或 unknown。 */
  source: string;
  /** manifest 的不可變 release 識別。 */
  release_id: string | null;
  /** worker payload 的內容 SHA-256。 */
  content_sha256: string | null;
  /** worker 協定版本。 */
  protocol_version: number | null;
  /** 此版本支援的能力。 */
  features: string[];
}

/** 任務列表使用的摘要。 */
export interface TaskSummary {
  /** 任務 ID。 */
  id: string;
  /** 任務種類，例如 qa.frame。 */
  kind: string;
  /** 案例名稱。 */
  case?: string | null;
  /** 執行節點或紀錄中的節點標籤。 */
  node: string;
  /** succeeded、failed、timed_out 或 running。 */
  status: string;
  /** 執行秒數。 */
  duration?: number | null;
  /** 輸入快照 bytes；未知時為 null。 */
  input_bytes?: number | null;
  /** 產物 bytes；無法讀取時為 null。 */
  artifact_bytes?: number | null;
  /** 日誌 bytes；無法讀取時為 null。 */
  log_bytes?: number | null;
  /** 紀錄寫入時間。 */
  recorded_at?: string | null;
  /** 紀錄來源。 */
  source?: string;
}

/** 任務詳情；files 的鍵對應影片、日誌、報告等產物。 */
export interface TaskDetail extends TaskSummary {
  /** 程序退出碼。 */
  exit_code?: number | null;
  /** 驗收紀錄狀態。 */
  acceptance?: string;
  /** 可下載或預覽的產物路徑。 */
  files: Record<string, string>;
  /** 成片或品質報告。 */
  report?: Record<string, unknown>;
  /** 品質檢查結果。 */
  qa?: unknown;
  /** 日誌文字；null 表示不存在。 */
  log?: string | null;
  /** 日誌範圍說明。 */
  log_note?: string;
  /** 原始結果。 */
  raw?: unknown;
  /** 紀錄根目錄。 */
  root?: string;
  /** 紀錄來源。 */
  source?: string;
  /** 合併的副本數。 */
  copies?: number;
  /** 執行錯誤。 */
  error?: string | null;
  /** 清理錯誤。 */
  cleanup_error?: string | null;
}

/** worker 接單判定。 */
export interface Admission {
  /** 目前是否接受新任務。 */
  accepting: boolean;
  /** 拒絕或暫停原因。 */
  reason?: string | null;
}

/** 目前保留的建構任務。 */
export interface ActiveTask {
  /** 任務 ID。 */
  task_id: string;
  /** 清理失敗原因。 */
  cleanup_error?: string | null;
}

/** 診斷 process 的執行環境。 */
export interface RuntimeInfo {
  /** 是否在容器內。 */
  containerized?: boolean;
  /** Python 版本。 */
  python: string;
  /** 主機名稱。 */
  hostname: string;
  /** CPU 架構。 */
  machine: string;
  /** 本次診斷 process 的 PID。 */
  pid: number;
}

/** worker 監看服務狀態。 */
export interface MonitorService {
  /** systemd 狀態。 */
  state: string;
  /** 長駐監看服務 PID。 */
  pid?: number | null;
  /** 服務啟動時間。 */
  since?: string | null;
}

/** worker 診斷回覆中與前端相關的部分。 */
export interface PeerData {
  /** 可用執行名額。 */
  available: number;
  /** 接單判定。 */
  admission: Admission;
  /** 目前保留的任務。 */
  active_task?: ActiveTask | null;
  /** worker 版本。 */
  worker_version?: WorkerVersion;
  /** 診斷 process 環境。 */
  runtime?: RuntimeInfo;
  /** 監看服務狀態。 */
  monitor_service?: MonitorService;
  /** 各容量來源讀值。 */
  resources?: Record<string, unknown> | null;
  /** 容量池彙整。 */
  resource_pools?: Record<string, unknown> | null;
}

/** 單筆 worker 派工歷史。 */
export interface WorkerHistoryItem {
  /** 任務 ID。 */
  task_id: string;
  /** succeeded、failed、timed_out 或 unknown。 */
  status: string;
  /** 開始時間。 */
  started_at?: string | null;
  /** 結束時間。 */
  ended_at?: string | null;
  /** 精確耗時；legacy 可能缺少。 */
  duration_seconds?: number | null;
  /** 輸入 bytes；legacy 可能缺少。 */
  input_bytes?: number | null;
  /** 產物 bytes。 */
  artifact_bytes?: number | null;
  /** 日誌 bytes。 */
  log_bytes?: number | null;
  /** 失敗原因。 */
  error?: string | null;
  /** 清理失敗原因。 */
  cleanup_error?: string | null;
  /** 寫入歷史時間。 */
  recorded_at: string;
  /** 是否由舊 result.json 回填。 */
  legacy: boolean;
}

/** worker 派工歷史的摘要與最近紀錄。 */
export interface WorkerHistoryReply {
  /** 固定 schema。 */
  schema: string;
  /** 產生時間。 */
  generated_at: string;
  /** 保留任務總數。 */
  total: number;
  /** 成功數。 */
  succeeded: number;
  /** 失敗數。 */
  failed: number;
  /** 逾時數。 */
  timed_out: number;
  /** 舊資料回填數。 */
  legacy: number;
  /** 最近 24 小時完成數。 */
  last_24h: number;
  /** 最近 7 天完成數。 */
  last_7d: number;
  /** p50 耗時秒數。 */
  duration_p50_seconds?: number | null;
  /** p95 耗時秒數。 */
  duration_p95_seconds?: number | null;
  /** 已知輸入 bytes 總和。 */
  input_bytes: number;
  /** 已知產物 bytes 總和。 */
  artifact_bytes: number;
  /** 已知日誌 bytes 總和。 */
  log_bytes: number;
  /** 最舊保留時間。 */
  oldest_retained_at?: string | null;
  /** 最新任務時間。 */
  last_task_at?: string | null;
  /** 是否已截斷。 */
  truncated: boolean;
  /** 最近任務。 */
  items: WorkerHistoryItem[];
  /** 目前執行中的任務。 */
  active_task?: ActiveTask | null;
}

/** 單一 peer 的取樣與診斷狀態。 */
export interface PeerStatus {
  /** 本次取樣時間。 */
  checked_at?: string | null;
  /** online、unknown、pending 或 maintenance。 */
  state?: string;
  /** 最後成功時間。 */
  last_success?: string | null;
  /** 下次取樣或退避重試時間。 */
  next_check_at?: string | null;
  /** 是否正在取樣。 */
  checking?: boolean;
  /** 連續失敗次數。 */
  failures?: number;
  /** 維護到期時間；null 表示目前不在維護。 */
  maintenance_until?: string | null;
  /** 查詢錯誤訊息。 */
  error?: string | null;
  /** 最後有效的診斷資料。 */
  data?: PeerData | null;
}

/** 本機取樣。 */
export interface LocalSample {
  /** 主機名稱。 */
  name?: string;
  /** 取樣時間。 */
  measured_at: string;
  /** CPU 使用率。 */
  cpu_percent: number;
  /** 可用記憶體位元組。 */
  memory_available: number;
  /** 總記憶體位元組。 */
  memory_total: number;
  /** 磁碟剩餘位元組。 */
  disk_free: number;
  /** 磁碟總量位元組。 */
  disk_total: number;
  /** 取樣來源說明。 */
  source: string;
  /** CPU 取樣間隔。 */
  interval_seconds: number;
}

/** 最近登入事件；已授權來源可見。 */
export interface RecentLogin {
  /** 事件時間（UTC ISO 8601）。 */
  ts: string;
  /** success 或 failure。 */
  outcome: string;
  /** 直接連線來源位址。 */
  source_ip: string;
}

/** dashboard process 與磁碟版本的資訊。 */
export interface ServerInfo {
  /** dashboard process PID。 */
  pid: number;
  /** 啟動時間。 */
  started_at: string;
  /** 監聽埠。 */
  port: number;
  /** 實際綁定位址。 */
  host: string;
  /** 是否為 LAN 模式。 */
  lan: boolean;
  /** dashboard 支援的協定。 */
  protocol_version: number;
  /** dashboard 支援的功能。 */
  features: string[];
  /** LAN 首次連線網址；只回給 loopback。 */
  lan_url?: string | null;
  /** token 是否由檔案管理。 */
  token_managed?: boolean;
  /** 最近 5 次登入；已授權來源可見。 */
  recent_logins?: RecentLogin[] | null;
  /** Python 版本。 */
  python: string;
  /** 啟動的程式路徑。 */
  script: string;
  /** 啟動時的版本。 */
  version_at_start: WorkerVersion;
  /** 目前磁碟上的版本。 */
  version_on_disk: WorkerVersion;
}

/** /api/status 的完整快照。 */
export interface StatusSnapshot {
  /** worker 取樣週期秒數。 */
  sample_seconds?: number;
  /** 本機目前版本。 */
  local_version?: WorkerVersion | null;
  /** 本機取樣。 */
  local?: LocalSample | null;
  /** dashboard process 資訊。 */
  server?: ServerInfo | null;
  /** 以 SSH 別名為鍵的 peer 狀態。 */
  peers: Record<string, PeerStatus>;
}

/** 瀏覽器端共享狀態。 */
export interface AppState {
  /** 已索引任務。 */
  tasks: TaskSummary[];
  /** 目前選取的任務 ID。 */
  selected: string | null;
  /** 目前載入的詳情。 */
  detail: TaskDetail | null;
  /** 是否正在刷新。 */
  busy: boolean;
  /** LAN token 面板提示。 */
  lanNotice: string;
  /** 最近一次設備快照。 */
  snapshot: StatusSnapshot | null;
}
