// Makes a stopping server wait for the work that was passed to event.waitUntil, such as sending a failure record.
export default defineNitroPlugin((nitroApp) => {
  const unfinished = new Set<Promise<unknown>>()

  nitroApp.hooks.hook('request', (event) => {
    // Nitro's event.waitUntil passes the work on to this function.
    event.context.waitUntil = (work: Promise<unknown>) => {
      const finished = work.catch(() => {}).finally(() => unfinished.delete(finished))
      unfinished.add(finished)
    }
  })

  // Nitro calls this after the last request has finished, and waits for it.
  nitroApp.hooks.hook('close', async () => {
    await Promise.all(unfinished)
  })
})
