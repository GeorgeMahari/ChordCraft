import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";
import type { ArrangementDetail, Favorite } from "./types";
import { useSettings } from "../stores/settings";
import { useAuth } from "../stores/auth";

/** Arrangement with a server-computed transposed view (original data is never modified). */
export function useArrangement(id: number | null, semitones = 0, countView = false) {
  const { spelling, naming } = useSettings();
  return useQuery({
    queryKey: ["arrangement", id, semitones, spelling, naming],
    queryFn: () =>
      api<ArrangementDetail>(`/api/arrangements/${id}`, {
        query: { semitones, spelling, naming, count_view: countView && semitones === 0 ? true : undefined },
      }),
    enabled: id !== null && !Number.isNaN(id),
    placeholderData: keepPreviousData,
  });
}

export function useFavorites() {
  const user = useAuth((s) => s.user);
  return useQuery({ queryKey: ["favorites", user?.id], queryFn: () => api<Favorite[]>("/api/favorites"), enabled: !!user });
}

export function useToggleFavorite() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ favoriteId, target }: { favoriteId?: number; target: { song_id?: number; arrangement_id?: number } }) => {
      if (favoriteId) await api(`/api/favorites/${favoriteId}`, { method: "DELETE" });
      else await api("/api/favorites", { body: target });
    },
    onSettled: () => client.invalidateQueries({ queryKey: ["favorites"] }),
  });
}

/** Invalidate every cached view of an arrangement after a mutation. */
export function useInvalidateArrangement() {
  const client = useQueryClient();
  return (id: number) => {
    void client.invalidateQueries({ queryKey: ["arrangement", id] });
    void client.invalidateQueries({ queryKey: ["revisions", id] });
    void client.invalidateQueries({ queryKey: ["proposals", id] });
    void client.invalidateQueries({ queryKey: ["corrections", id] });
    void client.invalidateQueries({ queryKey: ["song"] });
  };
}
