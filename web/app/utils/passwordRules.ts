// The same password rules the gateway enforces, so the "meets the rules" tick agrees with the server.
// The gateway still checks everything itself; this only helps the player while typing.
import commonList from '../../../gateway/app/rules/common_passwords.txt?raw'

const COMMON = new Set(
  commonList
    .split(/\r?\n/)
    .map((line) => line.trim().toLowerCase())
    .filter((line) => line && !line.startsWith('#')),
)

export interface RuleResult {
  id: string
  text: string
  ok: boolean
}

export function checkPassword(password: string, email: string, username: string): RuleResult[] {
  const lowered = password.trim().toLowerCase()
  return [
    { id: 'length', text: '10 to 256 characters', ok: password.length >= 10 && password.length <= 256 },
    { id: 'not_email', text: 'Not the same as your email', ok: !email || lowered !== email.trim().toLowerCase() },
    { id: 'not_username', text: 'Not the same as your username', ok: !username || lowered !== username.trim().toLowerCase() },
    { id: 'not_common', text: 'Not a common password', ok: password.length > 0 && !COMMON.has(lowered) },
  ]
}
