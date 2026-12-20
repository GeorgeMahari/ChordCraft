/** One playback interface for both sources: the YouTube player and a local audio file. */
import { useCallback, useEffect, useState } from "react";
import type { PlayerStatus } from "./youtube";

export interface Playback {
  status: PlayerStatus;
  time: number;
  duration: number;
  error: string | null;
  play: () => void;
  pause: () => void;
  seek: (seconds: number) => void;
  currentTime: () => number;
}

/** Plays a file straight from the user's device; nothing is uploaded. */
export function useLocalAudio(file: File | null): Playback {
  const [audio, setAudio] = useState<HTMLAudioElement | null>(null);
  const [status, setStatus] = useState<PlayerStatus>("loading");
  const [time, setTime] = useState(0);
  const [duration, setDuration] = useState(0);

  useEffect(() => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    const element = new Audio(url);
    element.preload = "auto";
    setStatus("loading");
    setTime(0);
    setDuration(0);
    element.onloadedmetadata = () => {
      setStatus("ready");
      setDuration(Number.isFinite(element.duration) ? element.duration : 0);
    };
    element.ondurationchange = () => setDuration(Number.isFinite(element.duration) ? element.duration : 0);
    element.onplay = () => setStatus("playing");
    element.onpause = () => setStatus(element.ended ? "ended" : "paused");
    element.onended = () => setStatus("ended");
    element.onseeked = () => setTime(element.currentTime);
    element.onerror = () => setStatus("error");
    setAudio(element);
    return () => {
      element.onerror = element.onpause = null;
      element.pause();
      element.removeAttribute("src");
      element.load();
      URL.revokeObjectURL(url);
      setAudio(null);
    };
  }, [file]);

  useEffect(() => {
    if (!audio || status !== "playing") return;
    const interval = window.setInterval(() => setTime(audio.currentTime), 80);
    return () => window.clearInterval(interval);
  }, [audio, status]);

  const play = useCallback(() => void audio?.play().catch(() => setStatus("error")), [audio]);
  const pause = useCallback(() => audio?.pause(), [audio]);
  const seek = useCallback(
    (seconds: number) => {
      if (!audio) return;
      audio.currentTime = Math.max(0, seconds);
      setTime(Math.max(0, seconds));
    },
    [audio],
  );
  const currentTime = useCallback(() => audio?.currentTime ?? 0, [audio]);
  return { status, time, duration, error: status === "error" ? "audio" : null, play, pause, seek, currentTime };
}

/**
 * Shift a playback clock. A video often starts later or earlier than the analysed recording;
 * with `offset` = video time minus recording time, the result runs on the recording's clock.
 */
export function withOffset(playback: Playback, offset: number): Playback {
  if (offset === 0) return playback;
  return {
    ...playback,
    time: playback.time - offset,
    duration: Math.max(0, playback.duration - offset),
    seek: (seconds) => playback.seek(seconds + offset),
    currentTime: () => playback.currentTime() - offset,
  };
}
