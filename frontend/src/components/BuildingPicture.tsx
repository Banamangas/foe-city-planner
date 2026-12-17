import { useEffect, useState } from "react";
import { pictureUrl, useSettingsStore } from "../stores/settingsStore";

/** The building's game picture, when pictures are on and the building has one; else nothing. */
export function BuildingPicture({ cityentityId, size = 48 }: { cityentityId?: string | null; size?: number }) {
  const on = useSettingsStore((s) => s.pictures);
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [cityentityId]);
  if (!on || !cityentityId || failed) return null;
  return (
    <img
      className="building-picture" src={pictureUrl(cityentityId)} alt="" loading="lazy"
      style={{ maxWidth: size, maxHeight: size }} onError={() => setFailed(true)}
    />
  );
}
