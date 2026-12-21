import { create } from "zustand";

/** Whether the ChordCraft server (the owner's PC) is reachable. Set by the API client when the
 *  proxy answers `server_offline`, cleared by any successful answer. */
interface ServerState {
  offline: boolean;
  setOffline: (offline: boolean) => void;
}

export const useServer = create<ServerState>((set, get) => ({
  offline: false,
  setOffline: (offline) => {
    if (get().offline !== offline) set({ offline });
  },
}));
