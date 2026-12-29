"""Deterministic Root-Cause Isolation for SCC Outbound Anomalies & Incidents.

Synthesizes canonical PostgreSQL window telemetry (carriers, SIP errors,
campaigns, agents/employees, short-call ratio, and sample CDRs) into a
structured root-cause attribution object used by both the React UI drawers
and the Read-Only GraphRAG AI Assistant.
"""
from __future__ import annotations

from typing import Any, Mapping


SIP_ERROR_PREFIXES = ("408_", "429_", "500_", "503_", "504_")


def _is_sip_code(code: Any) -> bool:
    s = str(code or "").upper()
    return any(s.startswith(p) for p in SIP_ERROR_PREFIXES)


def build_root_cause_analysis(
    anomaly: Mapping[str, Any],
    window_summary: Mapping[str, Any],
) -> dict[str, Any]:
    """Classify the primary root-cause layer and compute exact attribution shares."""
    error_code = str(anomaly.get("error_code") or "")
    severity = str(anomaly.get("severity") or "P2")
    calls_total = int(window_summary.get("calls_total") or 0)
    tech_fail = int(window_summary.get("technical_failures") or 0)
    fail_pct = float(window_summary.get("failure_rate_pct") or 0.0)
    asr_pct = float(window_summary.get("asr_pct") or 0.0)
    conn_pct = float(window_summary.get("connection_rate_pct") or 0.0)
    avg_dur = float(window_summary.get("avg_duration_s") or 0.0)
    short_pct = float(window_summary.get("short_call_ratio_pct") or 0.0)

    carriers = list(window_summary.get("carriers") or [])
    sip_errors = list(window_summary.get("sip_errors") or [])
    campaigns = list(window_summary.get("campaigns") or [])
    employees = list(window_summary.get("employees") or [])

    top_carrier_err = max(carriers, key=lambda c: int(c.get("technical_failures") or 0), default=None)
    top_sip = sip_errors[0] if sip_errors else None
    top_camp = campaigns[0] if campaigns else None
    top_emp = employees[0] if employees else None

    camp_label = (
        f"#{top_camp['campaign_id']} {top_camp['campaign_name']}"
        if top_camp
        else "Chưa gắn chiến dịch"
    )
    camp_share = (
        round(100.0 * int(top_camp["calls_total"]) / calls_total, 1)
        if top_camp and calls_total > 0
        else 0.0
    )

    primary_layer = "MIXED_SYSTEM"
    primary_entity = f"{anomaly.get('entity_type', 'SYSTEM')}: {anomaly.get('entity_id', 'UNKNOWN')}"
    dominant_share_pct = 0.0
    confidence = "MEDIUM"
    summary = str(anomaly.get("top_reason") or "Cần kiểm tra chi tiết CDR trong khung thời gian này.")
    recommended_action = "Kiểm tra các bản ghi CDR mẫu trong 06. Logs & Traces."

    # 1. Technical SIP Failure Dominance (P1 SIP or severe SIP spike)
    if tech_fail >= 10 and (fail_pct >= 8.0 or _is_sip_code(error_code)) and top_sip and top_carrier_err:
        carrier_err_cnt = int(top_carrier_err.get("technical_failures") or 0)
        carrier_share = round(100.0 * carrier_err_cnt / tech_fail, 1) if tech_fail > 0 else 0.0
        sip_share = round(100.0 * int(top_sip.get("count") or 0) / tech_fail, 1) if tech_fail > 0 else 0.0

        if carrier_share >= 65.0:
            primary_layer = "CARRIER_TRUNK"
            primary_entity = f"{top_sip['carrier']} · {top_sip['error_code']}"
            dominant_share_pct = carrier_share
            confidence = "HIGH"
            summary = (
                f"Nguyên nhân gốc tại trunk nhà mạng {top_sip['carrier']}: mã lỗi {top_sip['error_code']} "
                f"chiếm {top_sip['count']}/{tech_fail} lỗi ({sip_share}%, tổng lỗi {top_sip['carrier']} = {carrier_share}%), "
                f"tỷ lệ lỗi {top_carrier_err.get('failure_rate_pct', fail_pct)}% trên {top_carrier_err.get('calls_total', 0)} cuộc; "
                f"ảnh hưởng trực tiếp Chiến dịch {camp_label}."
            )
            recommended_action = (
                f"Chuyển tải outbound (failover) khỏi trunk {top_sip['carrier']} sang nhà mạng khỏe mạnh còn lại "
                f"và gửi các call_id lỗi mẫu cho NOC {top_sip['carrier']}."
            )
        else:
            primary_layer = "PBX_OR_SBC_UPSTREAM"
            primary_entity = f"Multi-Carrier · {top_sip['error_code']}"
            dominant_share_pct = sip_share
            confidence = "HIGH"
            summary = (
                f"Lỗi SIP ({top_sip['error_code']} chiếm {sip_share}%) phân tán trên nhiều nhà mạng cùng lúc "
                f"({tech_fail}/{calls_total} = {fail_pct}%) -> nghi vấn lỗi SBC/PBX nội bộ hoặc đường truyền outbound chung."
            )
            recommended_action = "Kiểm tra SBC/PBX nội bộ, băng thông mạng và kết nối firewall trước khi mở ticket nhà mạng."

    # 2. Silent Traffic Drop (PBX / Dialer / Ingestion stall)
    elif error_code == "DROP_TRAFFIC" or (severity == "P1" and calls_total <= 15):
        primary_layer = "PBX_OR_PIPELINE"
        primary_entity = "PBX / Auto-Dialer / Stream Ingest"
        dominant_share_pct = 100.0
        confidence = "HIGH"
        summary = (
            f"Lưu lượng tụt đột ngột xuống {calls_total} cuộc trong khung nhưng lỗi SIP = {tech_fail} ({fail_pct}%) "
            f"và ASR vẫn {asr_pct}% -> nguyên nhân nằm ở tầng phát sinh/đẩy cuộc gọi (PBX, Auto-Dialer hoặc Redis/Worker lag), "
            f"không phải lỗi nghẽn nhà mạng."
        )
        recommended_action = "Kiểm tra 10. System Health (Producer, Redis Stream, Worker, PostgreSQL) và trạng thái chiến dịch tại 04. Campaigns."

    # 3. Call Quality / Short-Call / Stuck Bot Degradation
    elif error_code in {"QUALITY_DEGRADATION", "MULTIVARIATE_ANOMALY"} or (calls_total >= 50 and (avg_dur <= 8.0 or short_pct >= 45.0)):
        # Check if isolated to 1 employee (>=70% of calls)
        if top_emp and len(employees) > 1 and calls_total > 0 and (int(top_emp["calls_total"]) / calls_total) >= 0.70:
            emp_share = round(100.0 * int(top_emp["calls_total"]) / calls_total, 1)
            primary_layer = "AGENT_SCOPED"
            primary_entity = f"{top_emp['full_name']} ({top_emp['employee_code']})"
            dominant_share_pct = emp_share
            confidence = "HIGH"
            summary = (
                f"Bất thường chất lượng tập trung ở nhân viên/tài khoản {top_emp['full_name']} ({emp_share}% lưu lượng, "
                f"ACD {top_emp['avg_duration_s']}s) -> kiểm tra thiết bị/tai nghe/kịch bản của tài khoản này."
            )
            recommended_action = f"Kiểm tra mềm/line gọi của {top_emp['full_name']} và nghe lại mẫu CDR ≤ 10s."
        else:
            primary_layer = "BOT_OR_AUDIO_QUALITY"
            primary_entity = f"Auto-Dialer / Bot Quality ({len(carriers)} carriers affected)"
            dominant_share_pct = short_pct
            confidence = "HIGH"
            summary = (
                f"Chất lượng cuộc gọi tụt đồng loạt trên cả {len(carriers)} nhà mạng (ACD {avg_dur}s, {short_pct}% cuộc ≤ 10s, "
                f"ASR {asr_pct}%) trong khi lỗi SIP = {tech_fail} ({fail_pct}%) -> dấu hiệu kẹt Auto-Dialer/Bot hoặc lỗi audio 1 chiều "
                f"tại Chiến dịch {camp_label}."
            )
            recommended_action = f"Tạm dừng kiểm tra kịch bản Auto-Dialer / audio của Chiến dịch {camp_label} và đối chiếu các call_id ≤ 10s."

    # 4. Traffic Surge (P2 TRAFFIC_SPIKE)
    elif error_code == "TRAFFIC_SPIKE":
        if fail_pct < 5.0 and asr_pct >= 45.0:
            primary_layer = "CAMPAIGN_BURST"
            primary_entity = f"Campaign {camp_label}"
            dominant_share_pct = camp_share
            confidence = "HIGH"
            summary = (
                f"Đột biến tải ({calls_total} cuộc) tập trung tại Chiến dịch {camp_label} ({camp_share}% lưu lượng), "
                f"nhưng chất lượng vẫn khỏe (ASR {asr_pct}%, lỗi SIP {fail_pct}%, ACD {avg_dur}s) -> "
                f"nhiều khả năng là chiến dịch quay số hợp lệ theo kế hoạch."
            )
            recommended_action = (
                "Nếu đúng lịch chạy chiến dịch, đánh dấu 'Not an Issue' để Learning Controller cập nhật baseline khung giờ này; "
                "nếu ngoài kế hoạch, kiểm tra pacing tại 04. Campaigns."
            )
        else:
            primary_layer = "DIALER_PACING_OVERLOAD"
            primary_entity = f"Campaign {camp_label}" + (f" → {top_sip['carrier']}" if top_sip else "")
            dominant_share_pct = camp_share
            confidence = "HIGH"
            summary = (
                f"Chiến dịch {camp_label} đẩy tải tăng mạnh ({calls_total} cuộc, {camp_share}%) kèm tỷ lệ lỗi SIP cao "
                f"({tech_fail} lỗi = {fail_pct}%, chủ đạo {top_sip['error_code'] if top_sip else 'SIP'}) -> quá tải pacing/CPS."
            )
            recommended_action = "Giảm tốc độ quay số (CPS pacing) hoặc phân bổ bớt tải sang nhà mạng dự phòng."

    # Build concise multi-layer trace chain
    carrier_line = (
        ", ".join(f"{c['carrier']}: {c['calls_total']} calls ({c['technical_failures']} err / {c['failure_rate_pct']}%)" for c in carriers[:3])
        if carriers
        else "Không có dữ liệu nhà mạng trong khung"
    )
    emp_line = (
        ", ".join(f"{e['full_name']}: {e['calls_total']} calls (ACD {e['avg_duration_s']}s, {e['technical_failures']} err)" for e in employees[:3])
        if employees
        else "Không có dữ liệu agent"
    )
    trace_chain = [
        f"Lưu lượng khung: {calls_total} calls · ASR {asr_pct}% · Conn {conn_pct}% · SIP err {tech_fail} ({fail_pct}%) · Short ≤10s: {short_pct}% · ACD {avg_dur}s",
        f"Phân bổ nhà mạng: {carrier_line}",
        f"Chiến dịch chủ đạo: {camp_label} ({camp_share}%) · Top agents: {emp_line}",
    ]

    return {
        "primary_layer": primary_layer,
        "primary_entity": primary_entity,
        "dominant_share_pct": dominant_share_pct,
        "confidence": confidence,
        "summary": summary,
        "recommended_action": recommended_action,
        "trace_chain": trace_chain,
    }
