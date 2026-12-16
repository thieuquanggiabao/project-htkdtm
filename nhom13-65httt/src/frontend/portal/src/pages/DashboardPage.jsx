import React, { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Database,
  ExternalLink,
  PiggyBank,
  RefreshCw,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react'
import api from '../api/client'
import { useAuth } from '../context/AuthContext'
import BrokenLine from '../components/brand/BrokenLine'
import SupersetEmbeddedView from '../components/SupersetEmbeddedView'

const SUPERSET_BASE = 'http://localhost:8088'
const SUPERSET_TABS = [
  { id: 'cashflow-overview', label: '01. Tổng quan Dòng tiền (Cashflow)' },
  { id: 'spending-behavior', label: '02. Hành vi Chi tiêu (Heatmap & Donut)' },
  { id: 'ai-forecast-anomalies', label: '03. Dự báo 30 ngày & Bất thường AI' },
]

function formatVnd(val) {
  if (val === null || val === undefined) return '0 đ'
  return Number(val).toLocaleString('vi-VN') + ' đ'
}

export default function DashboardPage() {
  const { user } = useAuth()
  const [kpi, setKpi] = useState(null)
  const [loading, setLoading] = useState(true)
  const [activeTab, setActiveTab] = useState('cashflow-overview')

  const fetchKpi = async () => {
    setLoading(true)
    try {
      const res = await api.get('/analytics/kpi-summary')
      setKpi(res.data)
    } catch (err) {
      console.error(err)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchKpi()
  }, [])

  const q4 = kpi?.q4_projected_end_of_month_balance || {}
  const hasNoData =
    !loading &&
    kpi &&
    (kpi.q1_monthly_net_savings?.length || 0) === 0 &&
    Number(q4.mtd_income || 0) === 0 &&
    Number(q4.mtd_expense || 0) === 0

  const alertColor =
    q4.alert_level === 'DANGER'
      ? 'bg-rose-50 border-rose-200 text-rose-800'
      : q4.alert_level === 'WARNING'
      ? 'bg-estonia-haapsalu border-[#E5CFA0] text-boulder-mustkivi'
      : 'bg-emerald-50 border-emerald-200 text-emerald-900'

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="text-left">
          <p className="text-xs font-semibold uppercase tracking-widest text-estonia-blue mb-1">
            Tổng quan tài chính cá nhân • Cô lập dữ liệu riêng
          </p>
          <h2 className="font-display font-bold text-2xl sm:text-3xl tracking-tight text-boulder-mustkivi">
            Dòng tiền & BI Dashboard
          </h2>
          <div className="mt-2 mb-2">
            <BrokenLine color="#0030DE" className="w-32 h-2.5" strokeWidth={2.5} />
          </div>
          <p className="text-xs text-boulder-kabelikivi flex flex-wrap items-center gap-2">
            <span>
              Kỳ phân tích gần nhất:{' '}
              <span className="font-mono font-semibold text-boulder-mustkivi">{kpi?.target_period || '—'}</span>
            </span>
            <span className="text-boulder-hellamaa">•</span>
            <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
              <ShieldCheck className="w-3.5 h-3.5" />
              Superset RLS đang lọc riêng cho {user?.email || 'tài khoản của bạn'}
            </span>
          </p>
        </div>
        <button
          onClick={fetchKpi}
          className="inline-flex items-center gap-2 px-4 py-2.5 rounded-full bg-boulder-ehakivi border border-boulder-hellamaa hover:border-estonia-blue hover:text-estonia-blue text-xs font-semibold text-boulder-mustkivi transition-colors"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Làm mới số liệu
        </button>
      </div>

      {/* Gợi ý thân thiện cho tài khoản mới chưa có giao dịch */}
      {hasNoData && (
        <div className="p-5 rounded-limestone bg-estonia-haapsalu border border-[#E5CFA0] flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-start gap-3 max-w-2xl">
            <Database className="w-5 h-5 text-estonia-blue shrink-0 mt-0.5" />
            <div>
              <h3 className="font-display font-bold text-sm text-boulder-mustkivi">
                Tài khoản của bạn chưa có giao dịch nào
              </h3>
              <p className="text-xs text-boulder-majakivi mt-1 leading-relaxed">
                Dữ liệu của bạn được tách biệt hoàn toàn với các tài khoản khác. Hãy tải lên file sao kê ngân hàng
                (Excel/CSV/PDF) hoặc quét ảnh biên lai để 3 Dashboard BI và Trợ lý Gemini tự động hiển thị số liệu của riêng bạn.
              </p>
            </div>
          </div>
          <Link
            to="/data-sources"
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-estonia-blue hover:bg-estonia-paldiski text-white text-xs font-semibold transition-colors"
          >
            Nạp dữ liệu ngân hàng ngay
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
      )}

      {/* 4 KPI Limestone Cards cô lập theo user_id */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-boulder-ehakivi p-5 rounded-limestone border border-boulder-hellamaa">
          <div className="flex items-center justify-between text-xs font-semibold text-boulder-kabelikivi mb-2.5">
            <span>THU NHẬP THÁNG</span>
            <ArrowUpRight className="w-4 h-4 text-emerald-600" />
          </div>
          <div className="font-display text-2xl font-bold text-boulder-mustkivi tabular-nums-vnd">
            {formatVnd(q4.mtd_income)}
          </div>
          <p className="text-xs text-boulder-kabelikivi mt-1.5">Đã loại trừ chuyển tiền nội bộ</p>
        </div>

        <div className="bg-boulder-ehakivi p-5 rounded-limestone border border-boulder-hellamaa">
          <div className="flex items-center justify-between text-xs font-semibold text-boulder-kabelikivi mb-2.5">
            <span>CHI TIÊU LŨY KẾ</span>
            <ArrowDownRight className="w-4 h-4 text-rose-600" />
          </div>
          <div className="font-display text-2xl font-bold text-boulder-mustkivi tabular-nums-vnd">
            {formatVnd(q4.mtd_expense)}
          </div>
          <p className="text-xs text-boulder-kabelikivi mt-1.5 tabular-nums-vnd">
            Burn-rate: {formatVnd(q4.daily_burn_rate)}/ngày
          </p>
        </div>

        <div className="bg-boulder-ehakivi p-5 rounded-limestone border border-boulder-hellamaa">
          <div className="flex items-center justify-between text-xs font-semibold text-boulder-kabelikivi mb-2.5">
            <span>TIẾT KIỆM RÒNG DỰ KIẾN</span>
            <PiggyBank className="w-4 h-4 text-estonia-blue" />
          </div>
          <div className="font-display text-2xl font-bold text-estonia-blue tabular-nums-vnd">
            {q4.projected_savings_rate_pct !== undefined ? `${q4.projected_savings_rate_pct}%` : '0%'}
          </div>
          <p className="text-xs text-boulder-kabelikivi mt-1.5 tabular-nums-vnd">
            Dùng {q4.budget_utilization_pct || 0}% hạn mức ngân sách
          </p>
        </div>

        <div className="bg-boulder-ehakivi p-5 rounded-limestone border border-boulder-hellamaa">
          <div className="flex items-center justify-between text-xs font-semibold text-boulder-kabelikivi mb-2.5">
            <span>SỐ DƯ CUỐI THÁNG DỰ KIẾN</span>
            <TrendingUp className="w-4 h-4 text-estonia-paldiski" />
          </div>
          <div className="font-display text-2xl font-bold text-boulder-mustkivi tabular-nums-vnd">
            {formatVnd(q4.projected_eom_balance)}
          </div>
          <p className="text-xs text-boulder-kabelikivi mt-1.5">
            {kpi?.q5_recent_anomalies?.length || 0} giao dịch bất thường AI đánh dấu
          </p>
        </div>
      </div>

      {/* Khuyến nghị thông minh */}
      {q4.advice && !hasNoData && (
        <div className={`px-4 py-3.5 rounded-limestone border text-sm flex items-start gap-3 ${alertColor}`}>
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{q4.advice}</span>
        </div>
      )}

      {/* Nhúng 3 Dashboard Apache Superset qua Embedded SDK + Guest Token + RLS */}
      <div className="bg-boulder-ehakivi rounded-limestone border border-boulder-hellamaa overflow-hidden">
        <div className="px-4 py-3.5 border-b border-boulder-hellamaa flex flex-wrap items-center justify-between gap-3 bg-boulder-pahkla">
          <div className="flex flex-wrap gap-2">
            {SUPERSET_TABS.map((tab) => (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`px-4 py-2 rounded-full text-xs font-semibold transition-colors ${
                  activeTab === tab.id
                    ? 'bg-estonia-blue text-white'
                    : 'bg-boulder-ehakivi text-boulder-majakivi border border-boulder-hellamaa hover:border-estonia-blue hover:text-estonia-blue'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <a
            href={`${SUPERSET_BASE}/superset/dashboard/${activeTab}/`}
            target="_blank"
            rel="noreferrer"
            title="Chỉ dành cho quản trị viên Superset (:8088)"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-boulder-kabelikivi hover:text-estonia-blue transition-colors"
          >
            Superset Admin (:8088)
            <ExternalLink className="w-3.5 h-3.5" />
          </a>
        </div>

        <SupersetEmbeddedView key={`${user?.user_id || 'anon'}-${activeTab}`} slug={activeTab} />
      </div>
    </div>
  )
}
