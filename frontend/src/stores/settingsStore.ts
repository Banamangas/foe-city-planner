// App settings kept by the server (webapp/settings.py): today only whether building
// pictures are downloaded and shown. `pictures` stays false until the server answers,
// so nothing is requested before the player's choice is known.
import { create } from "zustand";

export type PictureUsage = { count: number; bytes: number };

type SettingsState = {
  loaded: boolean;
  pictures: boolean;
  usage: PictureUsage | null;
  /** The app's version ("1.0.4", or "dev" from the source tree); "" until the server answers. */
  version: string;
  load: () => Promise<void>;
  setPictures: (on: boolean) => Promise<void>;
  clearPictures: () => Promise<void>;
};

async function call(method: string, path: string, body?: unknown): Promise<any> {
  const r = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${path} failed (${r.status})`);
  return r.json();
}

export const useSettingsStore = create<SettingsState>((set) => ({
  loaded: false,
  pictures: false,
  usage: null,
  version: "",
  load: async () => {
    try {
      const d = await call("GET", "/api/settings");
      set({ loaded: true, pictures: d.pictures === true, usage: d.pictures_cached ?? null,
            version: typeof d.version === "string" ? d.version : "" });
    } catch {
      set({ loaded: true, pictures: false });
    }
  },
  setPictures: async (on) => {
    const d = await call("PUT", "/api/settings", { pictures: on });
    set({ pictures: d.pictures === true, usage: d.pictures_cached ?? null });
  },
  clearPictures: async () => {
    const d = await call("DELETE", "/api/pictures");
    set({ usage: d.pictures_cached ?? null });
  },
}));

export const pictureUrl = (cityentityId: string) => `/api/picture/${encodeURIComponent(cityentityId)}`;
