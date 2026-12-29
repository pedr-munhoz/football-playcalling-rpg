import { askBackend } from '../backend'
import { recordFailure } from '../failure-record'
import { frontendVersion } from '../../shared/version'

// Runs on the Nuxt server only, each time it renders the page.
export default defineNuxtPlugin(async () => {
  const config = useRuntimeConfig()
  const event = useRequestEvent()!
  const message = useState<string>('message')

  const answer = await askBackend(config.backendUrl)
  message.value = answer.message

  if (answer.failure) {
    // Not awaited: sending must not delay the page. waitUntil makes a stopping server wait for it.
    event.waitUntil(recordFailure({ time: new Date(), frontendVersion: frontendVersion(), ...answer.failure }, {
      logsUrl: config.grafanaLogsUrl,
      instanceId: config.grafanaInstanceId,
      token: config.grafanaToken,
    }))
  }
})
