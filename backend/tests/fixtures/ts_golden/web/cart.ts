import { create } from "zustand";
import axios from "axios";

export const useCart = create((set, get) => ({
  lines: [],
  add: (line) => set((s) => ({ lines: [...s.lines, line] })),
  checkout: async () => {
    await axios.post("/api/orders", { lines: get().lines });
  },
}));
