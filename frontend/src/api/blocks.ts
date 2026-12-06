/**
 * Members this account has chosen not to hear from.
 *
 * Private to its owner — there is no admin view of somebody else's block list,
 * and the blocked member is never told (server: models/block.py). The block is
 * one-way: it changes what YOU see, and nothing about what they see.
 */
import { api } from "./client";
import type { Author } from "./posts";

export interface BlockedMember extends Author {
  blocked_at: string;
}

export const blocksApi = {
  list: () => api.get<{ items: BlockedMember[] }>("/api/blocks"),
  block: (userId: string) => api.put(`/api/blocks/${userId}`),
  unblock: (userId: string) => api.delete(`/api/blocks/${userId}`),
};
