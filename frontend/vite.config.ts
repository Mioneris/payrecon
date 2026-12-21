import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv, type ProxyOptions } from 'vite'

const DEFAULT_SHOP_API_URL = 'http://localhost:8000'
const DEFAULT_PAYMOCK_API_URL = 'http://localhost:8001'
// Same dev value as docker-compose.yml; never a real key.
const DEFAULT_PAYMOCK_MERCHANT_API_KEY = 'sk_test_payrecon_dev'

// The browser talks to one origin: both APIs are proxied, CORS stays off on the backend.
// Env comes from frontend/.env* and the process environment; nothing here has the VITE_ prefix,
// so none of it reaches the client bundle.
export default defineConfig(({ mode, isPreview }) => {
  const env = loadEnv(mode, import.meta.dirname, '')
  const shopTarget = env.SHOP_API_URL || DEFAULT_SHOP_API_URL
  const paymockTarget = env.PAYMOCK_API_URL || DEFAULT_PAYMOCK_API_URL
  const merchantKey = env.PAYMOCK_MERCHANT_API_KEY || DEFAULT_PAYMOCK_MERCHANT_API_KEY

  const proxy: Record<string, ProxyOptions> = {
    '/api/shop': { target: shopTarget, changeOrigin: true },
    '/api/paymock': { target: paymockTarget, changeOrigin: true },
  }

  // Dev-only stand-in for the shop's server-side payment creation (until 4.1/5.3):
  // the proxy adds the merchant key, the browser never sees it. Not served by `vite preview`.
  if (!isPreview) {
    proxy['/dev/paymock/payments'] = {
      target: paymockTarget,
      changeOrigin: true,
      rewrite: () => '/api/paymock/v1/payments',
      configure: (proxyServer) => {
        proxyServer.on('proxyReq', (proxyReq) => {
          proxyReq.setHeader('Authorization', `Bearer ${merchantKey}`)
        })
      },
    }
  }

  return {
    plugins: [react()],
    server: { proxy },
  }
})
