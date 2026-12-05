// Forwards the page's API calls to the gateway. Only allow-listed paths pass; the session cookie stays HttpOnly
// and travels in headers between this server and the gateway; streamed replies (text/event-stream) are relayed.
import { randomBytes } from 'node:crypto'

const ALLOWED = [
  /^health$/,
  /^auth\/(rules|register|login|logout|logout-all|refresh|forgot|reset)$/,
  /^me(\/(password|username|delete))?$/,
  /^games\/(mystery|kitchen|quiz)\/games(\/[A-Za-z0-9_-]{1,64}){0,3}\/?$/,
  /^leaderboard\/(mystery|kitchen|quiz)$/,
]
const PASS_REQUEST = ['content-type', 'accept', 'cookie', 'origin']
const PASS_RESPONSE = ['content-type', 'retry-after', 'cache-control', 'x-request-id']

export default defineEventHandler(async (event) => {
  const path = getRouterParam(event, 'path') ?? ''
  if (!ALLOWED.some((rule) => rule.test(path))) {
    throw createError({ statusCode: 404, statusMessage: 'Not found' })
  }
  const config = useRuntimeConfig(event)
  const incoming = getRequestHeaders(event)
  const headers: Record<string, string> = {}
  for (const name of PASS_REQUEST) {
    if (incoming[name]) headers[name] = incoming[name] as string
  }
  // The gateway trusts X-Forwarded-For only from us. We only pass a client-sent value on when we ourselves sit
  // behind a proxy we run (NUXT_TRUST_PROXY=true, e.g. Caddy); otherwise the socket address is the client.
  const peer = event.node.req.socket.remoteAddress ?? ''
  const forwarded = config.trustProxy && incoming['x-forwarded-for'] ? `${incoming['x-forwarded-for']}, ${peer}` : peer
  headers['x-forwarded-for'] = forwarded
  headers['x-request-id'] = `req_${randomBytes(8).toString('hex')}`

  const method = event.method
  const raw = method === 'GET' || method === 'HEAD' ? undefined : await readRawBody(event, false)
  const body = raw ? new Uint8Array(raw) : undefined
  const query = getRequestURL(event).search
  let reply: Response
  try {
    reply = await fetch(`${config.gatewayUrl}/api/${path}${query}`, { method, headers, body, redirect: 'manual' })
  } catch {
    throw createError({ statusCode: 503, statusMessage: 'The arcade server is not reachable. Try again in a moment.' })
  }

  setResponseStatus(event, reply.status)
  for (const name of PASS_RESPONSE) {
    const value = reply.headers.get(name)
    if (value) setResponseHeader(event, name, value)
  }
  const cookies = reply.headers.getSetCookie()
  if (cookies.length) setResponseHeader(event, 'set-cookie', cookies)
  setResponseHeader(event, 'cache-control', 'no-store')

  if ((reply.headers.get('content-type') ?? '').startsWith('text/event-stream') && reply.body) {
    setResponseHeader(event, 'x-accel-buffering', 'no')
    return sendStream(event, reply.body)
  }
  return Buffer.from(await reply.arrayBuffer())
})
