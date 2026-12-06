// Optional active window sent when pinning a message or thread. Omitted/null
// fields mean "active now" (start) and "never expires" (expiry). ISO strings.
export interface PinWindow {
  starts_at?: string | null;
  expires_at?: string | null;
}
