export default defineNuxtConfig({
  compatibilityDate: '2026-12-27',
  telemetry: false,
  app: {
    head: {
      // Without an icon, the browser asks for /favicon.ico. Nuxt answers that with the page, so each failure would be recorded twice.
      link: [{ rel: 'icon', href: 'data:,' }],
    },
  },
  // Private: only the Nuxt server sees these. The NUXT_* environment variables set them; see README.md.
  // The frontend's version is not here: Nuxt would turn "1.10" into 1.1. See shared/version.ts.
  runtimeConfig: {
    backendUrl: '',
    grafanaLogsUrl: '',
    grafanaInstanceId: '',
    grafanaToken: '',
  },
})
