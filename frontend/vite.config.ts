import { defineConfig } from 'vite'

// During `npm run dev` the page calls the API through this proxy, so it works
// on one address without CORS. `./start.sh` serves the built page from the API itself.
const API = process.env.VITE_PROXY_TARGET ?? 'http://127.0.0.1:8000'

export default defineConfig({
  server: {
    proxy: {
      '/tasks': API,
      '/transcribe': API,
      '/instruction': API,
      '/health': API,
    },
  },
})
