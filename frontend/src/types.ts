export type NavPage =
  | 'overview'
  | 'carriers'
  | 'analytics'
  | 'campaigns'
  | 'anomalies'
  | 'logs'
  | 'incidents'
  | 'ml-drift'
  | 'data-quality'
  | 'system-health'
  | 'settings'

export type TimeRangePreset = '15m' | '1h' | '6h' | '24h' | '7d' | '30d' | 'all' | 'custom'
export type ThemeMode = 'dark' | 'light'
export type TimezonePref = 'UTC' | 'Asia/Ho_Chi_Minh'

export interface GlobalFilterState {
  range: TimeRangePreset
  customStart: string // YYYY-MM-DDTHH:mm (UTC)
  customEnd: string   // YYYY-MM-DDTHH:mm (UTC)
  carrier: string
  errorCode: string
  detectionStatus: string
  detector: string
  dataQuality: string
  processingStatus: string
  logQuery: string
}

export interface SavedView {
  id: string
  name: string
  page: NavPage
  filters: GlobalFilterState
  createdAt: string
}

export interface HealthData {
  service: string
  status: string
  env?: 'staging' | 'production'
  simulation_enabled?: boolean
  auth_required?: boolean
  os: string
  storage_backend: string
  ml_inference_ready: boolean
  active_baseline_version: string
  counts: {
    calls_stream: number
    call_timeseries: number
    detection_incidents: number
    unreviewed_incidents?: number
    unreviewed_anomalies?: number
    open_incidents?: number
    total_episodes?: number
  }
  reconciliation: {
    status: string
    raw_buckets: number
    agg_buckets: number
    mismatch_count: number
    closed_mismatch_count?: number
    syncing_count?: number
  }
}

export interface SummaryData {
  range: { key: string; start: string; end: string }
  calls_total: number
  calls_answered: number
  calls_connected: number
  technical_failures: number
  asr_pct: number
  connection_rate_pct: number
  failure_rate_pct: number
  avg_duration: number
  latest_event_time: string | null
  latest_aggregate_time: string | null
  freshness_lag_seconds: number | null
  buckets: number
  incidents: { P1: number; P2: number; ML_RISK: number }
  active_baseline_version: string
}

export interface BucketRow {
  bucket_time: string
  hour: number
  calls_total: number
  calls_answered: number
  calls_connected: number
  calls_failed: number
  failure_rate_pct: number
  avg_duration: number
  failed_carrier: string
  specific_error: string
  is_imputed: boolean
  baseline_mean: number
  baseline_upper: number
  severities: string[]
}

export interface CarrierRow {
  carrier: string
  calls_total: number
  calls_answered: number
  calls_connected: number
  technical_failures: number
  asr_pct: number
  connection_rate_pct: number
  failure_rate: number
  avg_duration: number
}

export interface CarrierDetailData {
  carrier: string
  summary: CarrierRow | null
  timeseries: BucketRow[]
  errors: ErrorRow[]
  anomalies: AnomalyRow[]
}

export interface ErrorRow {
  error_code: string
  carrier: string
  calls_failed: number
  affected_buckets: number
}

export interface AnomalyRow {
  incident_id: number
  episode_key?: string
  incident_key: string
  bucket_time: string
  start_time?: string
  end_time?: string
  bucket_end?: string
  duration_minutes?: number
  affected_buckets?: number
  member_incident_ids?: number[]
  severity: 'P1' | 'P2' | 'ML_RISK'
  detector_name: string
  classification?: 'OFFICIAL_BASELINE' | 'SHADOW_ML' | 'UNCERTAIN'
  entity_type: string
  entity_id: string
  error_code: string | null
  calls_total: number
  calls_failed: number
  error_rate: number
  peak_error_rate?: number
  avg_duration: number
  anomaly_score: number | null
  top_reason: string
  review_label: 'UNREVIEWED' | 'CONFIRMED' | 'FALSE_POSITIVE' | 'INCONCLUSIVE'
  lifecycle_status?: 'OPEN' | 'ACKNOWLEDGED' | 'RESOLVED'
  assigned_to?: string | null
  acknowledged_at?: string | null
  resolved_at?: string | null
  created_at: string
  updated_at: string
  evidence?: {
    bucket_time: string
    bucket_end: string
    calls_total: number
    calls_failed: number
    error_rate_pct: number
    avg_duration_s: number
    anomaly_score: number | null
  }
}

export interface RootCauseAnalysis {
  primary_layer:
    | 'CARRIER_TRUNK'
    | 'PBX_OR_SBC_UPSTREAM'
    | 'PBX_OR_PIPELINE'
    | 'BOT_OR_AUDIO_QUALITY'
    | 'AGENT_SCOPED'
    | 'CAMPAIGN_BURST'
    | 'DIALER_PACING_OVERLOAD'
    | 'MIXED_SYSTEM'
  primary_entity: string
  dominant_share_pct: number
  confidence: 'HIGH' | 'MEDIUM' | 'LOW'
  summary: string
  recommended_action: string
  trace_chain: string[]
}

export interface WindowForensicSummary {
  window_start: string
  window_end: string
  calls_total: number
  calls_answered: number
  calls_connected: number
  technical_failures: number
  business_failures: number
  short_calls_le_10s?: number
  short_call_ratio_pct?: number
  asr_pct: number
  connection_rate_pct: number
  failure_rate_pct: number
  avg_duration_s: number
  active_agents: number
  carriers: Array<{
    carrier: string
    calls_total: number
    calls_answered: number
    technical_failures: number
    asr_pct: number
    failure_rate_pct: number
  }>
  sip_errors: Array<{ error_code: string; carrier: string; count: number }>
  campaigns: Array<{
    campaign_id: number
    campaign_name: string
    calls_total: number
    technical_failures: number
    asr_pct: number
  }>
  employees?: Array<{
    employee_id: number
    employee_code: string
    full_name: string
    calls_total: number
    technical_failures: number
    asr_pct: number
    avg_duration_s: number
    short_call_ratio_pct: number
  }>
  sample_cdrs?: Array<{
    call_id: number
    start_time: string
    carrier: string
    result_code: string
    duration: number
    employee_id: number | null
    campaign_id: number | null
  }>
  shadow_signals: Array<{
    candidate_id: string
    entity_type: string
    entity_id: string
    metric: string
    error_signature: string
    state: string
    first_detected_at: string
    last_observed_at: string
  }>
}

export interface AnomalyWindowContextData extends AnomalyRow {
  window_summary: WindowForensicSummary
  root_cause?: RootCauseAnalysis
  reviews: Array<{
    review_id: number
    incident_id: number
    review_label: string
    reviewer: string
    rationale: string
    submitted_at: string
  }>
  parent_episode: {
    incident_id: number
    episode_key: string
    lifecycle_status: string
    affected_buckets: number
    duration_minutes: number
    reviewed_buckets: number
    member_incident_ids: number[]
  } | null
}

export interface IncidentDetailData extends AnomalyRow {
  bucket_end: string
  related_cdr_count: number
  window_summary?: WindowForensicSummary
  root_cause?: RootCauseAnalysis
  member_anomalies?: AnomalyRow[]
  reviews: Array<{
    review_id: number
    incident_id: number
    review_label: string
    reviewer: string
    rationale: string
    submitted_at: string
  }>
  timeline: Array<{ timestamp: string; event: string; detail: string }>
}

export interface LogItem {
  event_id: string
  call_id: number
  timestamp: string
  end_time: string
  duration: number
  carrier: string
  result_code: string
  error_code: string | null
  event_status: 'ERROR' | 'CONNECTED' | 'BUSINESS_NON_CONNECT'
  processing_status: string
  data_quality: string
  source: string
  provenance: string
  employee_id: number
  campaign_id: number | null
  customer_id: number | null
  ingested_at: string
}

export interface LogsResponse {
  total: number
  limit: number
  offset: number
  range: { start: string; end: string }
  histogram: Array<{ bucket: string; total: number; errors: number }>
  items: LogItem[]
}

export interface LogDetailData {
  event_id: string
  raw_cdr: Record<string, unknown>
  event_processing_state: Record<string, unknown>
  provenance: Record<string, unknown>
  processing_timeline: Array<{ stage: string; timestamp: string; detail: string }>
  bucket_aggregate: Record<string, unknown> | null
  related_errors: Array<Record<string, unknown>>
  related_anomalies: AnomalyRow[]
}

export interface HeatmapCompareData {
  heatmap: {
    days: string[]
    hours: string[]
    volume_cells: Array<[number, number, number]>
    error_rate_cells: Array<[number, number, number]>
  }
  comparison: {
    current_period: SummaryData & { start: string; end: string }
    previous_period: SummaryData & { start: string; end: string }
    deltas: {
      calls_total_pct: number | null
      failure_rate_diff_pp: number
      asr_diff_pp: number
      avg_duration_diff_s: number
    }
  }
}

export interface DurationAnalyticsData {
  records: number
  global: {
    duration: { valid: number; missing: number; invalid: number; min: number | null; max: number | null; mean: number | null; median: number | null }
    distribution: Record<string, number>
  }
  hourly: Record<string, { calls_total: number; technical_failures: number; technical_failure_rate: number | null }>
  golden_hour: { top_hours: number[]; method: string; hours: Array<{ hour: number; calls_total: number; technical_failure_rate: number | null }> }
}

export interface GoldenHourSlot {
  hour: number
  label: string
  calls_total: number
  calls_answered: number
  calls_connected: number
  technical_failures: number
  asr_pct: number
  connection_rate_pct: number
  failure_rate_pct: number
  avg_duration_s: number
  short_call_ratio_pct: number
  golden_score: number
  rank: number
  tier: 'GOLDEN' | 'GOOD' | 'STANDARD' | 'AVOID'
}

export interface DispositionRow {
  result_code: string
  description: string
  category: 'CONNECTED' | 'BUSINESS_NON_CONNECT' | 'TECHNICAL_ERROR'
  calls: number
  share_pct: number
  avg_duration_s: number
}

export interface EmployeePerfRow {
  employee_id: number
  employee_code: string
  full_name: string
  position: string
  status: string
  calls_total: number
  calls_answered: number
  asr_pct: number
  connection_rate_pct: number
  technical_failures: number
  failure_rate_pct: number
  short_call_ratio_pct: number
  avg_duration_s: number
}

export interface BusinessWorkbenchData {
  range: { start: string; end: string }
  short_call_summary: {
    total_calls: number
    short_calls_le_10s: number
    short_call_ratio_pct: number
    mean_duration_s: number
    p50_duration_s: number
    p90_duration_s: number
    p95_duration_s: number
  }
  golden_hours_matrix: GoldenHourSlot[]
  disposition_breakdown: DispositionRow[]
  carrier_trend: {
    carriers: string[]
    points: Array<{
      bucket_time: string
      carriers: Record<string, { calls_total: number; asr_pct: number; failure_rate_pct: number }>
    }>
  }
  employee_performance: EmployeePerfRow[]
  campaign_rollup: Array<{
    campaign_id: number
    campaign_name: string
    status: string
    calls_total: number
    asr_pct: number
    connection_rate_pct: number
    failure_rate_pct: number
    avg_duration_s: number
  }>
}

export interface CampaignItem {
  campaign_id: number
  campaign_name: string
  description: string | null
  start_date: string
  end_date: string | null
  status: 'draft' | 'running' | 'paused' | 'completed' | 'canceled'
  manager_id: number
  created_by: number
  created_at: string
  manager_name: string | null
  manager_code: string | null
  created_by_name: string | null
  targets_total: number
  targets_queued: number
  targets_in_progress: number
  targets_done: number
  targets_failed: number
  target_completion_pct: number
  calls_total: number
  calls_answered: number
  calls_connected: number
  technical_failures: number
  business_failures: number
  asr_pct: number
  connection_rate_pct: number
  failure_rate_pct: number
  avg_duration_s: number
  active_agents: number
  latest_call_time: string | null
}

export interface CampaignsListResponse {
  campaigns: CampaignItem[]
  employees: Array<{ employee_id: number; employee_code: string; full_name: string; position: string; status: string }>
  customers_total: number
  call_results: Array<{ result_id: number; result_code: string; description: string; is_system_error: boolean }>
}

export interface CampaignDetailData {
  campaign: CampaignItem
  timeseries: Array<{
    bucket_time: string
    calls_total: number
    calls_answered: number
    calls_connected: number
    technical_failures: number
    business_failures: number
    asr_pct: number
    failure_rate_pct: number
    avg_duration: number
    n_employees: number
  }>
  dispositions: DispositionRow[]
  targets: Array<{
    customer_id: number
    full_name: string
    phone: string
    email: string | null
    status: 'queued' | 'in_progress' | 'done' | 'failed' | 'declined'
    added_at: string
    call_attempts: number
    last_call_time: string | null
    last_result_code: string | null
  }>
  available_customers: Array<{ customer_id: number; full_name: string; phone: string; email: string | null }>
  recent_calls: Array<{
    call_id: number
    start_time: string
    end_time: string | null
    duration: number
    carrier: string
    result_code: string
    is_system_error: boolean
    customer_id: number | null
    customer_name: string | null
    customer_phone: string | null
    employee_id: number
    employee_code: string | null
    employee_name: string | null
  }>
}

export interface DetectorInfo {
  name: string
  role: string
  mode: string
  status: string
  detection_volume: number
  label_source: string
  live_reviewed?: null | {
    confirmed_tp: number
    false_positive_fp: number
    reviewed: number
    live_precision: number | null
  }
  metrics: null | {
    precision: number | null
    recall: number | null
    f1: number | null
    tp?: number
    fp?: number
    fn?: number
    tn?: number
    coverage?: number
  }
}

export interface EarlyShadowOverviewData {
  mode: string
  counts_by_candidate: Record<string, { total: number; open: number }>
  summary: {
    early_1m: { total: number; open: number }
    early_5m: { total: number; open: number }
    early_15m: { total: number; open: number }
    ad2_dynamic: { total: number; open: number }
    hst_shadow: { total: number; open: number }
  }
  latency: {
    sample_count: number
    eval_p50_ms: number
    eval_p95_ms: number
    last_recorded_at: string | null
  }
  states: Array<{
    state_key: string
    entity_type: string
    entity_id: string
    metric: string
    evaluation_version: string
    last_evaluation_id: string
    state: string
    persistence_streak: number
    recovery_streak: number
    bucket_time: string | null
    updated_at?: string
  }>
  alerts: Array<{
    alert_key: string
    entity_type: string
    entity_id: string
    metric: string
    error_signature: string
    candidate_id: string
    state: string
    first_detected_at: string
    last_observed_at: string
    recovered_at: string | null
  }>
}

export interface SlotDecision {
  hour: number
  action: 'RECOMMEND_REVIEW' | 'OBSERVE' | 'SUPPRESS_UPDATE'
  reason: string
  has_drift: boolean
  drift_event_count: number
  sustained_days: number
  min_sustained_days: number
  current_mean_calls: number
  recent_mean_calls: number
  call_outcome_health: {
    healthy: boolean
    mean_technical_failure_rate: number | null
    mean_connection_rate: number | null
    mean_avg_duration_seconds: number | null
    violations: string[]
  }
  noc_feedback: { false_positive_reviews: number; confirmed_anomaly_reviews: number }
}

export interface MLDetectorsData {
  detectors: DetectorInfo[]
  live_review_summary?: {
    total_incidents: number
    reviewed_total: number
    confirmed_tp: number
    false_positive_fp: number
    live_precision: number | null
    fp_rate: number | null
  }
  early_shadow?: EarlyShadowOverviewData
  uncertain_label_ratio: number
  review_distribution: Record<string, number>
  ground_truth_status: string
  evaluation_artifacts: {
    ad5_time_slot_holdout: null | {
      recommendation: string
      untouched_hours_degraded: boolean
      improvement_f1: number
      current: { f1: number; precision: number; recall: number; tp: number; fp: number; fn: number; tn: number; false_alarms_per_day: number }
      candidate: { f1: number; precision: number; recall: number; tp: number; fp: number; fn: number; tn: number; false_alarms_per_day: number }
    }
    ad3_scenario_matrix: Record<string, unknown> | null
    ml_artifact: Record<string, unknown> | null
  }
  governance: {
    active_version: string
    active_hour_profiles?: Record<string, { mean: number; stddev: number }>
    slot_decisions: SlotDecision[]
    shadow_candidate: null | {
      candidate_id: string
      parent_version: string
      adapted_hours: number[]
      hour_profiles: Record<string, { mean: number; stddev: number }>
      evaluation: {
        recommendation: string
        untouched_hours_degraded: boolean
        improvement_f1: number
        current: {
          rows?: number
          tp?: number
          fp?: number
          tn?: number
          fn?: number
          f1: number
          precision: number
          recall: number
          false_positive_rate?: number
          false_alarms_per_day: number
        }
        candidate: {
          rows?: number
          tp?: number
          fp?: number
          tn?: number
          fn?: number
          f1: number
          precision: number
          recall: number
          false_positive_rate?: number
          false_alarms_per_day: number
        }
      }
    }
    versions: Array<{
      version: string
      parent_version: string | null
      status: string
      adapted_hours: number[]
      hour_profiles?: Record<string, { mean: number; stddev: number }>
      evaluation?: Record<string, unknown> | null
      updated_at: string
    }>
    mode: string
  }
}

export interface DataQualityData {
  raw_records: number
  event_records: number
  missing_records: number
  invalid_duration_records: number
  zero_duration_records: number
  null_campaign_records: number
  duplicate_records_blocked: number
  conflict_records_rejected: number
  dlq_quarantined_records?: number
  rebuild_queue?: { completed: number; pending: number; failed: number }
  late_or_future_events: number
  imputed_buckets: number
  total_buckets: number
  provenance_coverage_pct: number
  reconciliation: {
    status: string
    raw_buckets: number
    agg_buckets: number
    mismatch_count: number
    closed_mismatch_count?: number
    syncing_count?: number
    sample_mismatches: unknown[]
  }
  latest_event_time: string | null
  latest_aggregate_time: string | null
  freshness_lag_seconds: number | null
}

export interface SystemHealthData {
  overall: string
  local_mode_active: boolean
  services: Array<{
    name: string
    status: string
    endpoint: string
    latency_ms: number | null
    throughput: string
    cpu: string
    memory: string
    last_heartbeat: string | null
    detail: string
  }>
  reconciliation: {
    status: string
    raw_buckets: number
    agg_buckets: number
    mismatch_count: number
    closed_mismatch_count?: number
    syncing_count?: number
  }
}
