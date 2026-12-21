import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv, type ProxyOptions } from 'vite'

const DEFAULT_SHOP_API_URL = 'http://localhost:8000'
const DEFAULT_PAYMOCK_API_URL = 'http://localhost:8001'
// Same dev values as docker-compose.yml; never real keys.
const DEFAULT_SHOP_PANEL_KEY = 'pk_payrecon_dev_panel_key'
const DEFAULT_PAYMOCK_MERCHANT_API_KEY = 'sk_test_payrecon_dev'

// Panel endpoints the proxy opens under /panel/api (D-0040), matched against the raw URL with its query.
// Path segments are [\w-] only: no dot-segments or escapes slip another endpoint past the allow-list.
// nginx/default.conf.template carries the same list.
const PANEL_SHOP_PATHS = String.raw`^/panel/api/shop/v1/reconciliation/runs(/[\w-]+(/items)?)?(\?|$)`
const PANEL_PAYMOCK_PATHS = String.raw`^/panel/api/paymock/v1/(fault-rules(/[\w-]+)?|webhook-deliveries|events/[\w-]+/redeliver)(\?|$)`
const PANEL_PREFIX = /^\/panel/

// A panel route: drops the /panel prefix and replaces whatever Authorization the browser sent with the server key.
function panelProxy(target: string, key: string): ProxyOptions {
  return {
    target,
    changeOrigin: true,
    rewrite: (path) => path.replace(PANEL_PREFIX, ''),
    configure: (proxyServer) => {
      proxyServer.on('proxyReq', (proxyReq) => {
        proxyReq.setHeader('Authorization', `Bearer ${key}`)
      })
    },
  }
}

// The browser talks to one origin: both APIs are proxied, CORS stays off on the backend.
// Env comes from frontend/.env* and the process environment; nothing here has the VITE_ prefix,
// so none of it, the panel keys included, reaches the client bundle. `vite preview` inherits server.proxy.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, import.meta.dirname, '')
  const shopTarget = env.SHOP_API_URL || DEFAULT_SHOP_API_URL
  const paymockTarget = env.PAYMOCK_API_URL || DEFAULT_PAYMOCK_API_URL
  const shopPanelKey = env.SHOP_PANEL_KEY || DEFAULT_SHOP_PANEL_KEY
  const merchantKey = env.PAYMOCK_MERCHANT_API_KEY || DEFAULT_PAYMOCK_MERCHANT_API_KEY

  const proxy: Record<string, ProxyOptions> = {
    '/api/shop': { target: shopTarget, changeOrigin: true },
    '/api/paymock': { target: paymockTarget, changeOrigin: true },
    [PANEL_SHOP_PATHS]: panelProxy(shopTarget, shopPanelKey),
    [PANEL_PAYMOCK_PATHS]: panelProxy(paymockTarget, merchantKey),
  }

  return {
    plugins: [react()],
    server: { proxy },
  }
})
