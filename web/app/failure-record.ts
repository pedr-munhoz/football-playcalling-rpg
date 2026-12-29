import { log } from '../shared/log'

// The default timeout of OpenTelemetry's own exporters.
const SEND_TIMEOUT_MS = 10_000

export interface Failure {
  time: Date
  frontendVersion: string
  backendVersion: string
  error: string
}

export interface GrafanaSettings {
  logsUrl: string
  instanceId: string
  token: string
}

/** Sends the failure to Grafana, or writes it to the server's own log when that fails. Never throws. */
export async function recordFailure(failure: Failure, grafana: GrafanaSettings): Promise<void> {
  const problem = await send(failure, grafana)
  if (problem) {
    log('error', `Failure record not sent (${problem})`, { failure })
  }
}

/** Returns why sending failed, without the caught error: its text could hold the address or the token. */
async function send(failure: Failure, { logsUrl, instanceId, token }: GrafanaSettings): Promise<string | undefined> {
  if (!logsUrl) return 'no address configured'
  try {
    const response = await fetch(logsUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Basic ${btoa(`${instanceId}:${token}`)}`,
      },
      body: JSON.stringify(toOtlp(failure)),
      signal: AbortSignal.timeout(SEND_TIMEOUT_MS),
    })
    await response.body?.cancel()
    return response.ok ? undefined : `status ${response.status}`
  }
  catch {
    return 'no answer'
  }
}

// OpenTelemetry's JSON format: https://opentelemetry.io/docs/specs/otlp/#json-protobuf-encoding
function toOtlp(failure: Failure) {
  return {
    resourceLogs: [{
      resource: {
        attributes: [
          attribute('service.name', 'playcalling-web'),
          attribute('service.version', failure.frontendVersion),
        ],
      },
      scopeLogs: [{
        logRecords: [{
          timeUnixNano: `${failure.time.getTime()}000000`,
          severityNumber: 17, // ERROR
          severityText: 'ERROR',
          body: { stringValue: failure.error },
          attributes: [
            attribute('frontend.version', failure.frontendVersion),
            attribute('backend.version', failure.backendVersion),
          ],
        }],
      }],
    }],
  }
}

function attribute(key: string, value: string) {
  return { key, value: { stringValue: value } }
}
