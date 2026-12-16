import React, { useEffect, useRef, useState } from 'react'
import { embedDashboard } from '@superset-ui/embedded-sdk'
import { AlertCircle, Loader2, RefreshCw } from 'lucide-react'
import api from '../api/client'

/**
 * Nhúng Dashboard Apache Superset bằng @superset-ui/embedded-sdk + Guest Token.
 * Mỗi Guest Token do FastAPI cấp từ JWT của người dùng và khóa cứng RLS `user_id = <uid>`.
 * Không cần đăng nhập lại tài khoản admin Superset.
 */
export default function SupersetEmbeddedView({ slug }) {
  const containerRef = useRef(null)
  const [status, setStatus] = useState('loading') // 'loading' | 'ready' | 'error'
  const [errorMsg, setErrorMsg] = useState('')
  const [reloadNonce, setReloadNonce] = useState(0)

  useEffect(() => {
    let cancelled = false
    let embeddedInstance = null
    const mountEl = containerRef.current

    const mountDashboard = async () => {
      if (!mountEl) return
      setStatus('loading')
      setErrorMsg('')
      mountEl.innerHTML = ''

      try {
        // Lấy thông tin dashboard_uuid, superset_domain & guest token ban đầu
        const initialResp = await api.post('/analytics/superset-guest-token', {
          dashboard_slug: slug,
        })
        if (cancelled) return

        const { token: initialToken, dashboard_uuid: dashboardUuid, superset_domain: supersetDomain } =
          initialResp.data

        let consumedInitial = false
        const fetchGuestToken = async () => {
          if (!consumedInitial && initialToken) {
            consumedInitial = true
            return initialToken
          }
          const refreshResp = await api.post('/analytics/superset-guest-token', {
            dashboard_slug: slug,
          })
          return refreshResp.data.token
        }

        embeddedInstance = await embedDashboard({
          id: dashboardUuid,
          supersetDomain,
          mountPoint: mountEl,
          fetchGuestToken,
          dashboardUiConfig: {
            hideTitle: true,
            hideTab: false,
            hideChartControls: false,
            filters: {
              visible: true,
              expanded: false,
            },
          },
        })

        if (!cancelled) {
          setStatus('ready')
        }
      } catch (err) {
        if (!cancelled) {
          setStatus('error')
          setErrorMsg(
            err.response?.data?.detail ||
              err.message ||
              'Không thể khởi tạo phiên Superset Embedded. Vui lòng thử tải lại.'
          )
        }
      }
    }

    mountDashboard()

    return () => {
      cancelled = true
      if (embeddedInstance && typeof embeddedInstance.unmount === 'function') {
        try {
          embeddedInstance.unmount()
        } catch {
          // ignore unmount cleanup errors
        }
      }
      if (mountEl) {
        mountEl.innerHTML = ''
      }
    }
  }, [slug, reloadNonce])

  return (
    <div className="relative w-full min-h-[780px] bg-boulder-ehakivi">
      {status === 'loading' && (
        <div className="absolute inset-0 z-10 flex flex-col items-center justify-center gap-3 bg-boulder-ehakivi/95 text-boulder-majakivi">
          <Loader2 className="w-7 h-7 animate-spin text-estonia-blue" />
          <p className="text-sm font-semibold">Đang cấp Guest Token & tải biểu đồ riêng theo tài khoản của bạn...</p>
          <p className="text-xs text-boulder-kabelikivi font-mono">Superset Embedded SDK • Row-Level Security</p>
        </div>
      )}

      {status === 'error' && (
        <div className="absolute inset-0 z-10 flex flex-col items-center justify-center gap-4 p-8 text-center bg-boulder-ehakivi">
          <div className="w-12 h-12 rounded-2xl bg-rose-50 text-rose-600 flex items-center justify-center">
            <AlertCircle className="w-6 h-6" />
          </div>
          <div className="max-w-md space-y-1.5">
            <h3 className="font-display font-bold text-base text-boulder-mustkivi">
              Không thể tải Dashboard Superset nhúng
            </h3>
            <p className="text-xs text-boulder-kabelikivi leading-relaxed">{errorMsg}</p>
          </div>
          <button
            type="button"
            onClick={() => setReloadNonce((n) => n + 1)}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-estonia-blue hover:bg-estonia-paldiski text-white text-xs font-semibold transition-colors"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Thử kết nối lại
          </button>
        </div>
      )}

      <div ref={containerRef} className="superset-embed-container w-full min-h-[780px]" />
    </div>
  )
}
