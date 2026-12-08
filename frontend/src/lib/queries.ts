import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "./api";
import type { Channel, Me, PeopleResponse, PersonDetail, PublicConfig, StatusInfo, Today } from "./types";

export const keys = {
  me: ["me"] as const,
  config: ["config"] as const,
  today: ["today"] as const,
  people: ["people"] as const,
  person: (id: string) => ["person", id] as const,
  channels: ["channels"] as const,
  status: ["status"] as const,
  passkeys: ["passkeys"] as const,
  blocks: ["blocks"] as const,
  statusHistory: ["status-history"] as const,
};

export function useMe() {
  return useQuery({
    queryKey: keys.me,
    queryFn: async () => {
      try {
        return await api.get<Me>("/api/me");
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null; // signed out
        throw error;
      }
    },
    staleTime: 30_000,
  });
}

export function useConfig() {
  return useQuery({ queryKey: keys.config, queryFn: () => api.get<PublicConfig>("/api/config"), staleTime: Infinity });
}

export function useToday() {
  return useQuery({ queryKey: keys.today, queryFn: () => api.get<Today>("/api/today") });
}

export function usePeople() {
  return useQuery({ queryKey: keys.people, queryFn: () => api.get<PeopleResponse>("/api/people") });
}

export function usePerson(id: string) {
  return useQuery({ queryKey: keys.person(id), queryFn: () => api.get<PersonDetail>(`/api/people/${id}`) });
}

export function useChannels() {
  return useQuery({
    queryKey: keys.channels,
    queryFn: async () => (await api.get<{ channels: Channel[] }>("/api/channels")).channels,
  });
}

export function useStatus() {
  return useQuery({ queryKey: keys.status, queryFn: () => api.get<StatusInfo>("/api/me/status") });
}

/** Most mutations change what Today, People and the open person show; refresh them together. */
export function useRefresh() {
  const client = useQueryClient();
  return (...extra: readonly (readonly unknown[])[]) =>
    Promise.all(
      [keys.today, keys.people, ["person"], keys.me, ...extra].map((queryKey) =>
        client.invalidateQueries({ queryKey: [...queryKey] }),
      ),
    );
}
