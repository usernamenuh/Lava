import { QueryClient, queryOptions } from "@tanstack/react-query";
import { api } from "./client";

export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
        refetchIntervalInBackground: false,
        networkMode: "online",
      },
      mutations: { retry: false },
    },
  });
}

const resource = <T>(
  id: string,
  load: (signal: AbortSignal) => Promise<T>,
  period: number,
) =>
  queryOptions({
    queryKey: ["lava", id],
    queryFn: ({ signal }) => load(signal),
    staleTime: period,
    refetchInterval: period,
  });

export const queries = {
  overview: resource("overview", api.overview, 60_000),
  disasters: resource("disasters", api.disaster, 120_000),
  subscribers: resource("subscribers", api.subscribers, 30_000),
  alerts: resource("alerts", api.alerts, 60_000),
  gateway: resource("gateway", api.gateway, 45_000),
  aiProviders: resource("ai-providers", api.aiProviders, 30_000),
  reports: resource("reports", api.reports, 20_000),
  documents: resource("documents", api.documents, 15_000),
  health: resource("health", api.health, 45_000),
};
