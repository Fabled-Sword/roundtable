import { api } from "./client";

// Filed from a real session: a suspended member signs in and is confined to
// their own profile, so the cookie proves who is asking. No password is asked
// for, because an SSO-only member has none and must be able to appeal too.
export const appealApi = {
  submit: (message: string) => api.post<{ status: string }>("/api/appeal", { message }),
};
