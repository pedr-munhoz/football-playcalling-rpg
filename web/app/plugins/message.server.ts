import { askBackend } from '../backend'
import { recordFailure } from '../failure-record'

// Runs on the Nuxt server only, each time it renders the page.
export default defineNuxtPlugin(async () => {
  const config = useRuntimeConfig()
  // Nuxt turns environment variables that look like numbers into numbers: "1.10" would be recorded as 1.1.
  const frontendVersion = process.env.NUXT_FRONTEND_VERSION ?? config.frontendVersion
  const message = useState<string>('message')

  const answer = await askBackend(config.backendUrl)
  message.value = answer.message

  if (answer.failure) {
    // Not awaited: sending must not delay the page.
    void recordFailure({ time: new Date(), frontendVersion, ...answer.failure }, {
      logsUrl: config.grafanaLogsUrl,
      instanceId: config.grafanaInstanceId,
      token: config.grafanaToken,
    })
  }
})
