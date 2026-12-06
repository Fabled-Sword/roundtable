import { api } from "./client";

// One signed-in device, as GET /api/auth/sessions lists it.
export interface DeviceSession {
  id: string;
  device: string; // a short name the server derives from the User-Agent
  created_at: string;
  last_seen_at: string; // moved forward every few minutes, not every request
  current: boolean;
}

export const sessionsApi = {
  list: () => api.get<{ sessions: DeviceSession[] }>("/api/auth/sessions"),
  end: (id: string) => api.delete<{ status: string; signed_out: boolean }>(`/api/auth/sessions/${id}`),
  endOthers: () => api.post<{ ended: number }>("/api/auth/sessions/end-others"),
};
