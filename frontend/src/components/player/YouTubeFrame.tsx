import type { RefObject } from "react";
import { useT } from "../../i18n";
import type { PlayerStatus } from "../../lib/youtube";

interface Props {
  player: { containerRef: RefObject<HTMLDivElement>; status: PlayerStatus; error: string | null };
}

/** The official YouTube player. Keep it mounted: unmounting stops the video. */
export function YouTubeFrame({ player }: Props) {
  const t = useT();
  return (
    <div className="relative aspect-video w-full bg-black">
      <div ref={player.containerRef} className="absolute inset-0 [&>iframe]:h-full [&>iframe]:w-full" />
      {player.status === "loading" && <div className="absolute inset-0 flex items-center justify-center text-sm text-white/70">{t.player.ytLoading}</div>}
      {player.status === "error" && (
        <div className="absolute inset-0 flex items-center justify-center p-6 text-center text-sm text-white/80">
          {player.error === "player" ? t.player.ytError : player.error}
        </div>
      )}
    </div>
  );
}
