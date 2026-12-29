import { frontendVersion } from './version'

/** Writes one line of JSON, with the frontend's version, to the server's log. */
export function log(level: 'info' | 'error', message: string, details: Record<string, unknown> = {}): void {
  console.log(JSON.stringify({ time: new Date(), level, version: frontendVersion(), message, ...details }))
}
