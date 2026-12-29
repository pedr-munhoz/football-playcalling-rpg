/** The frontend's version, exactly as it was set. Nuxt's runtime config would turn "1.10" into 1.1. */
export function frontendVersion(): string {
  return process.env.NUXT_FRONTEND_VERSION ?? ''
}
