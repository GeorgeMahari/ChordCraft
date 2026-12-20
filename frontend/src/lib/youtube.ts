/**
 * Official YouTube IFrame Player API integration.
 * Only playback state and the current time are read — no audio is accessed or extracted.
 */
import { useCallback, useEffect, useRef, useState } from "react";

interface YTPlayer {
  playVideo(): void;
  pauseVideo(): void;
  seekTo(seconds: number, allowSeekAhead: boolean): void;
  getCurrentTime(): number;
  getDuration(): number;
  getPlayerState(): number;
  loadVideoById(id: string): void;
  destroy(): void;
}

interface YTNamespace {
  Player: new (
    element: HTMLElement,
    options: {
      videoId: string;
      playerVars?: Record<string, number | string>;
      events?: {
        onReady?: () => void;
        onStateChange?: (event: { data: number }) => void;
        onError?: (event: { data: number }) => void;
      };
    },
  ) => YTPlayer;
  PlayerState: { PLAYING: number; PAUSED: number; ENDED: number; BUFFERING: number };
}

declare global {
  interface Window {
    YT?: YTNamespace;
    onYouTubeIframeAPIReady?: () => void;
  }
}

let apiPromise: Promise<YTNamespace> | null = null;

function loadApi(): Promise<YTNamespace> {
  if (window.YT?.Player) return Promise.resolve(window.YT);
  if (!apiPromise) {
    apiPromise = new Promise((resolve, reject) => {
      const previous = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => {
        previous?.();
        resolve(window.YT!);
      };
      const script = document.createElement("script");
      script.src = "https://www.youtube.com/iframe_api";
      script.async = true;
      script.onerror = () => {
        apiPromise = null;
        reject(new Error("YouTube IFrame API nu a putut fi încărcat (verifică conexiunea la internet)."));
      };
      document.head.appendChild(script);
    });
  }
  return apiPromise;
}

export type PlayerStatus = "loading" | "ready" | "playing" | "paused" | "ended" | "error";

/** Mounts a YouTube player into `containerRef` and reports status + current time. */
export function useYouTubePlayer(videoId: string | null) {
  const containerRef = useRef<HTMLDivElement>(null);
  const playerRef = useRef<YTPlayer | null>(null);
  const [status, setStatus] = useState<PlayerStatus>("loading");
  const [time, setTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!videoId || !containerRef.current) return;
    let cancelled = false;
    setStatus("loading");
    setError(null);
    setTime(0);
    const mount = document.createElement("div");
    containerRef.current.replaceChildren(mount);
    loadApi()
      .then((YT) => {
        if (cancelled) return;
        playerRef.current = new YT.Player(mount, {
          videoId,
          playerVars: { rel: 0, modestbranding: 1, playsinline: 1 },
          events: {
            onReady: () => {
              setStatus("ready");
              setDuration(playerRef.current?.getDuration() ?? 0);
            },
            onStateChange: ({ data }) => {
              if (data === YT.PlayerState.PLAYING) setStatus("playing");
              else if (data === YT.PlayerState.PAUSED) setStatus("paused");
              else if (data === YT.PlayerState.ENDED) setStatus("ended");
              setTime(playerRef.current?.getCurrentTime() ?? 0);
              setDuration(playerRef.current?.getDuration() ?? 0);
            },
            onError: () => {
              setStatus("error");
              setError("player");
            },
          },
        });
      })
      .catch((err: Error) => {
        if (!cancelled) {
          setStatus("error");
          setError(err.message);
        }
      });
    return () => {
      cancelled = true;
      playerRef.current?.destroy();
      playerRef.current = null;
    };
  }, [videoId]);

  // Poll the playback position: fast while playing, slowly otherwise (to catch seeks while paused).
  useEffect(() => {
    if (status === "loading" || status === "error") return;
    const interval = window.setInterval(() => {
      const current = playerRef.current?.getCurrentTime();
      if (typeof current === "number") setTime(current);
    }, status === "playing" ? 100 : 400);
    return () => window.clearInterval(interval);
  }, [status]);

  const play = useCallback(() => playerRef.current?.playVideo(), []);
  const pause = useCallback(() => playerRef.current?.pauseVideo(), []);
  const seek = useCallback((seconds: number) => {
    playerRef.current?.seekTo(Math.max(0, seconds), true);
    setTime(Math.max(0, seconds));
  }, []);
  const currentTime = useCallback(() => playerRef.current?.getCurrentTime() ?? time, [time]);

  return { containerRef, status, time, duration, error, play, pause, seek, currentTime };
}

/** Index of the chord event active at `time` (latest start ≤ time), or -1. Untimed events are ignored. */
export function activeEventIndex(starts: (number | null)[], time: number): number {
  let active = -1;
  let best = -Infinity;
  starts.forEach((start, i) => {
    if (start === null || start === undefined) return;
    if (start <= time + 0.05 && start >= best) {
      best = start;
      active = i;
    }
  });
  return active;
}
