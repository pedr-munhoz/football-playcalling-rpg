import { askBackend } from '../backend'
import { recordFailure } from '../failure-record'

// Runs on the Nuxt server only, each time it renders the page.
export default defineNuxtPlugin(async () => {
  const config = useRuntimeConfig()
  const message = useState<string>('message')

  const answer = await askBackend(config.backendUrl)
  message.value = answer.message

  if (answer.failure) {
    // Not awaited: sending must not delay the page.
    void recordFailure({ time: new Date(), frontendVersion: config.frontendVersion, ...answer.failure }, {
      logsUrl: config.grafanaLogsUrl,
      instanceId: config.grafanaInstanceId,
      token: config.grafanaToken,
    })
  }
})
