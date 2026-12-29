import { inspect } from 'node:util'
import { log } from '../../shared/log'

export default defineNitroPlugin((nitroApp) => {
  log('info', 'Frontend starting')

  nitroApp.hooks.hook('error', (error) => {
    // Nitro reports expected errors here too, such as a 404.
    if (isError(error) && !error.unhandled && !error.fatal) return
    log('error', 'Unhandled error', { error: inspect(error) })
  })
})
