"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Scene, Shot } from "@/types";
import { cn, getMediaUrl } from "@/lib/utils";
import { findSceneBySceneId, sceneDisplayNumber } from "@/lib/sceneIds";
import {
  Play,
  Pause,
  SkipBack,
  SkipForward,
  RotateCcw,
  Repeat,
  Volume2,
  VolumeX,
  Maximize2,
  Film,
  Video as VideoIcon,
} from "lucide-react";

export interface PreviewClip {
  key: string;
  shotIndex: number;
  label: string;
  url: string;
  poster: string | null;
  duration: number;
  sceneLabel?: string;
  narration?: string | null;
}

export function extractPreviewClips(shots: Shot[], scenes?: Scene[]): PreviewClip[] {
  const sorted = [...shots].sort((a, b) => a.index - b.index);
  const clips: PreviewClip[] = [];

  for (const shot of sorted) {
    const poster = getMediaUrl(
      shot.image_path || shot.then_image_path || shot.now_image_path || null
    ) || null;
    const scene = findSceneBySceneId(scenes, shot.scene_id);
    const sceneLabel = scene && scenes
      ? `Scene ${sceneDisplayNumber(scenes, scene.scene_id)}`
      : undefined;
    const estDuration = shot.duration && shot.duration > 0 ? shot.duration : 5;

    if (shot.video_path) {
      clips.push({
        key: `${shot.id ?? shot.index}-main`,
        shotIndex: shot.index,
        label: `Shot ${shot.index}`,
        url: getMediaUrl(shot.video_path),
        poster,
        duration: estDuration,
        sceneLabel,
        narration: shot.narration,
      });
    }
    if (shot.meeting_video_path) {
      clips.push({
        key: `${shot.id ?? shot.index}-meeting`,
        shotIndex: shot.index,
        label: `Shot ${shot.index} (Meeting)`,
        url: getMediaUrl(shot.meeting_video_path),
        poster,
        duration: estDuration,
        sceneLabel,
        narration: shot.narration,
      });
    }
    if (shot.departure_video_path) {
      clips.push({
        key: `${shot.id ?? shot.index}-departure`,
        shotIndex: shot.index,
        label: `Shot ${shot.index} (Departure)`,
        url: getMediaUrl(shot.departure_video_path),
        poster,
        duration: estDuration,
        sceneLabel,
        narration: shot.narration,
      });
    }
  }

  return clips;
}

interface SceneVideoPreviewModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  shots: Shot[];
  scenes?: Scene[];
}

const SPEED_OPTIONS = [0.5, 1, 1.25, 1.5] as const;

function formatSec(sec: number): string {
  if (!isFinite(sec) || sec < 0) return "0:00";
  const mins = Math.floor(sec / 60);
  const secs = Math.floor(sec % 60);
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}

export function SceneVideoPreviewModal({
  open,
  onClose,
  title,
  subtitle,
  shots,
  scenes,
}: SceneVideoPreviewModalProps) {
  const clips = useMemo(() => extractPreviewClips(shots, scenes), [shots, scenes]);
  const skippedShotsCount = useMemo(() => {
    return shots.filter(
      (s) => !s.video_path && !s.meeting_video_path && !s.departure_video_path
    ).length;
  }, [shots]);

  const [currentIdx, setCurrentIdx] = useState(0);
  const [isPlaying, setIsPlaying] = useState(true);
  const [isMuted, setIsMuted] = useState(false);
  const [loop, setLoop] = useState(false);
  const [playbackRate, setPlaybackRate] = useState<number>(1);
  const [currentTime, setCurrentTime] = useState(0);
  const [loadedDurations, setLoadedDurations] = useState<Record<string, number>>({});
  const [finished, setFinished] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const shouldAutoPlayRef = useRef(true);
  const stripItemRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  // Reset to first clip whenever modal opens or clip list changes identity
  useEffect(() => {
    if (open) {
      setCurrentIdx(0);
      setCurrentTime(0);
      setFinished(false);
      setLoadError(null);
      shouldAutoPlayRef.current = true;
      setIsPlaying(true);
    } else if (videoRef.current) {
      videoRef.current.pause();
    }
  }, [open, title]);

  // Clamp index if clips shrink while open
  useEffect(() => {
    if (clips.length > 0 && currentIdx >= clips.length) {
      setCurrentIdx(0);
    }
  }, [clips.length, currentIdx]);

  const currentClip = clips[currentIdx] ?? null;
  const nextClip =
    clips.length > 1
      ? clips[currentIdx + 1] ?? (loop ? clips[0] : null)
      : null;

  // Apply mute & playbackRate to video element
  useEffect(() => {
    const v = videoRef.current;
    if (!v) return;
    v.muted = isMuted;
    v.playbackRate = playbackRate;
  }, [isMuted, playbackRate, currentClip?.key]);

  // Auto-play on clip switch if playing
  useEffect(() => {
    if (!open || !currentClip) return;
    setCurrentTime(0);
    setLoadError(null);
    const v = videoRef.current;
    if (!v) return;
    v.playbackRate = playbackRate;
    v.muted = isMuted;
    if (shouldAutoPlayRef.current) {
      v.play()
        .then(() => {
          setIsPlaying(true);
          setFinished(false);
        })
        .catch(() => {
          setIsPlaying(false);
        });
    }
  }, [open, currentClip?.key, playbackRate, isMuted]);

  // Scroll active shot pill into view
  useEffect(() => {
    if (!open || !currentClip) return;
    const el = stripItemRefs.current[currentClip.key];
    if (el) {
      el.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" });
    }
  }, [open, currentClip?.key]);

  const clipDurations = useMemo(
    () => clips.map((c) => loadedDurations[c.key] ?? c.duration),
    [clips, loadedDurations]
  );

  const totalDuration = useMemo(
    () => clipDurations.reduce((sum, d) => sum + d, 0),
    [clipDurations]
  );

  const elapsedBeforeCurrent = useMemo(() => {
    let sum = 0;
    for (let i = 0; i < currentIdx && i < clipDurations.length; i++) {
      sum += clipDurations[i];
    }
    return sum;
  }, [clipDurations, currentIdx]);

  const currentClipDuration = clipDurations[currentIdx] ?? 0;
  const totalElapsed = Math.min(totalDuration, elapsedBeforeCurrent + currentTime);

  const jumpToClip = useCallback((idx: number, autoplay = true) => {
    if (idx < 0 || idx >= clips.length) return;
    shouldAutoPlayRef.current = autoplay;
    setFinished(false);
    setLoadError(null);
    if (idx === currentIdx && videoRef.current) {
      videoRef.current.currentTime = 0;
      if (autoplay) {
        videoRef.current.play().then(() => setIsPlaying(true)).catch(() => {});
      }
      return;
    }
    setCurrentIdx(idx);
  }, [clips.length, currentIdx]);

  const togglePlayPause = useCallback(() => {
    const v = videoRef.current;
    if (!v || clips.length === 0) return;
    if (finished) {
      jumpToClip(0, true);
      return;
    }
    if (v.paused) {
      shouldAutoPlayRef.current = true;
      v.play()
        .then(() => setIsPlaying(true))
        .catch(() => setIsPlaying(false));
    } else {
      shouldAutoPlayRef.current = false;
      v.pause();
      setIsPlaying(false);
    }
  }, [clips.length, finished, jumpToClip]);

  const handleEnded = useCallback(() => {
    if (currentIdx + 1 < clips.length) {
      shouldAutoPlayRef.current = true;
      setCurrentIdx((prev) => prev + 1);
    } else if (loop && clips.length > 0) {
      shouldAutoPlayRef.current = true;
      if (clips.length === 1 && videoRef.current) {
        videoRef.current.currentTime = 0;
        videoRef.current.play().catch(() => {});
      } else {
        setCurrentIdx(0);
      }
    } else {
      shouldAutoPlayRef.current = false;
      setIsPlaying(false);
      setFinished(true);
    }
  }, [currentIdx, clips.length, loop]);

  const handleFullscreen = useCallback(() => {
    const v = videoRef.current;
    if (!v) return;
    if (document.fullscreenElement) {
      document.exitFullscreen().catch(() => {});
    } else {
      v.requestFullscreen?.().catch(() => {});
    }
  }, []);

  const cycleSpeed = useCallback(() => {
    setPlaybackRate((prev) => {
      const i = SPEED_OPTIONS.indexOf(prev as (typeof SPEED_OPTIONS)[number]);
      return SPEED_OPTIONS[(i + 1) % SPEED_OPTIONS.length];
    });
  }, []);

  // Keyboard shortcuts while open
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        e.target instanceof HTMLInputElement ||
        e.target instanceof HTMLTextAreaElement
      ) {
        return;
      }
      if (e.code === "Space") {
        e.preventDefault();
        togglePlayPause();
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        if (currentIdx + 1 < clips.length) jumpToClip(currentIdx + 1, isPlaying);
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        if (currentTime > 1.5 && videoRef.current) {
          videoRef.current.currentTime = 0;
        } else if (currentIdx > 0) {
          jumpToClip(currentIdx - 1, isPlaying);
        }
      } else if (e.key.toLowerCase() === "m") {
        setIsMuted((m) => !m);
      } else if (e.key.toLowerCase() === "l") {
        setLoop((l) => !l);
      } else if (e.key.toLowerCase() === "f") {
        handleFullscreen();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, togglePlayPause, currentIdx, clips.length, jumpToClip, isPlaying, currentTime, handleFullscreen]);

  const handleSegmentClick = (idx: number, e: React.MouseEvent<HTMLButtonElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    if (idx === currentIdx && videoRef.current && currentClipDuration > 0) {
      videoRef.current.currentTime = ratio * currentClipDuration;
      setCurrentTime(ratio * currentClipDuration);
      setFinished(false);
    } else {
      jumpToClip(idx, true);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-5xl w-[95vw] max-h-[92vh] flex flex-col p-0 overflow-hidden bg-card border-border">
        <DialogHeader className="px-5 pt-4 pb-3 border-b border-border/60 shrink-0">
          <div className="flex flex-wrap items-center justify-between gap-2 pr-8">
            <div className="min-w-0">
              <DialogTitle className="text-base font-bold flex items-center gap-2 truncate">
                <Film className="w-4 h-4 text-primary shrink-0" />
                <span className="truncate">{title}</span>
              </DialogTitle>
              <div className="flex flex-wrap items-center gap-2 mt-0.5 text-xs text-muted-foreground">
                {subtitle && <span className="truncate max-w-md">{subtitle}</span>}
                {clips.length > 0 && (
                  <span>
                    {clips.length} video{clips.length === 1 ? "" : "s"}
                    {skippedShotsCount > 0
                      ? ` (${skippedShotsCount} shot${skippedShotsCount === 1 ? "" : "s"} not rendered yet)`
                      : ""}
                  </span>
                )}
              </div>
            </div>
            {currentClip && (
              <div className="flex items-center gap-2 text-xs">
                {currentClip.sceneLabel && (
                  <span className="px-2 py-0.5 rounded bg-purple-500/15 text-purple-600 dark:text-purple-300 font-semibold">
                    {currentClip.sceneLabel}
                  </span>
                )}
                <span className="px-2 py-0.5 rounded bg-primary/15 text-primary font-semibold">
                  {currentClip.label} ({currentIdx + 1} / {clips.length})
                </span>
              </div>
            )}
          </div>
        </DialogHeader>

        {clips.length === 0 ? (
          <div className="flex-1 flex flex-col items-center justify-center py-16 px-6 text-center text-muted-foreground gap-3">
            <VideoIcon className="w-12 h-12 opacity-30" />
            <p className="text-sm font-medium">No rendered shot videos in this selection yet.</p>
            <p className="text-xs max-w-md">
              Render videos for shots in this scene first, then use Preview to watch them play continuously back-to-back.
            </p>
          </div>
        ) : (
          <div className="flex-1 flex flex-col min-h-0 overflow-hidden">
            {/* Video Stage */}
            <div className="relative flex-1 min-h-[260px] bg-black flex items-center justify-center overflow-hidden">
              {currentClip && (
                <video
                  ref={videoRef}
                  key={currentClip.key}
                  src={currentClip.url}
                  poster={currentClip.poster || undefined}
                  playsInline
                  preload="auto"
                  onClick={togglePlayPause}
                  onLoadedMetadata={(e) => {
                    const dur = e.currentTarget.duration;
                    if (isFinite(dur) && dur > 0) {
                      setLoadedDurations((prev) =>
                        prev[currentClip.key] === dur
                          ? prev
                          : { ...prev, [currentClip.key]: dur }
                      );
                    }
                  }}
                  onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
                  onPlay={() => {
                    setIsPlaying(true);
                    setFinished(false);
                  }}
                  onPause={() => setIsPlaying(false)}
                  onEnded={handleEnded}
                  onError={() => {
                    setLoadError(`Could not load video for ${currentClip.label}`);
                    setIsPlaying(false);
                  }}
                  className="max-h-[55vh] w-full h-full object-contain cursor-pointer"
                />
              )}

              {/* Preload next shot video for smoother shot-to-shot transitions */}
              {nextClip && nextClip.key !== currentClip?.key && (
                <video
                  key={`preload-${nextClip.key}`}
                  src={nextClip.url}
                  preload="auto"
                  muted
                  playsInline
                  className="hidden"
                />
              )}

              {loadError && (
                <div className="absolute inset-0 bg-black/75 flex flex-col items-center justify-center gap-3 p-4 text-center">
                  <p className="text-sm text-red-400 font-medium">{loadError}</p>
                  {currentIdx + 1 < clips.length && (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => jumpToClip(currentIdx + 1, true)}
                    >
                      Skip to {clips[currentIdx + 1].label}
                    </Button>
                  )}
                </div>
              )}

              {finished && !loadError && (
                <div className="absolute inset-0 bg-black/50 flex items-center justify-center">
                  <Button
                    size="lg"
                    onClick={() => jumpToClip(0, true)}
                    className="gap-2 shadow-xl"
                  >
                    <RotateCcw className="w-4 h-4" />
                    Replay Scene
                  </Button>
                </div>
              )}

              {currentClip?.narration && (
                <div className="absolute bottom-3 left-1/2 -translate-x-1/2 max-w-[85%] bg-black/70 text-white text-xs px-3 py-1.5 rounded-md backdrop-blur-sm text-center pointer-events-none line-clamp-2">
                  {currentClip.narration}
                </div>
              )}
            </div>

            {/* Segmented Continuous Timeline + Controls */}
            <div className="px-4 py-3 bg-background border-t border-border/60 space-y-2.5 shrink-0">
              {/* Segmented Scene Timeline */}
              <div className="flex items-center gap-1 w-full h-3">
                {clips.map((clip, idx) => {
                  const weight = Math.max(1, clipDurations[idx] || 1);
                  const fillPct =
                    idx < currentIdx
                      ? 100
                      : idx > currentIdx
                      ? 0
                      : finished
                      ? 100
                      : currentClipDuration > 0
                      ? Math.min(100, (currentTime / currentClipDuration) * 100)
                      : 0;

                  return (
                    <button
                      key={clip.key}
                      type="button"
                      style={{ flexGrow: weight }}
                      onClick={(e) => handleSegmentClick(idx, e)}
                      title={`${clip.label} (${formatSec(clipDurations[idx] || 0)})`}
                      className={cn(
                        "relative h-2 rounded-full overflow-hidden bg-muted hover:h-2.5 transition-all cursor-pointer",
                        idx === currentIdx && "ring-1 ring-primary/60"
                      )}
                    >
                      <div
                        className="h-full bg-primary transition-[width] duration-75"
                        style={{ width: `${fillPct}%` }}
                      />
                    </button>
                  );
                })}
              </div>

              {/* Transport Controls */}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1">
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    onClick={() => jumpToClip(0, true)}
                    title="Restart scene"
                  >
                    <RotateCcw className="w-4 h-4" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    onClick={() => jumpToClip(Math.max(0, currentIdx - 1), isPlaying)}
                    disabled={currentIdx === 0}
                    title="Previous shot (Left Arrow)"
                  >
                    <SkipBack className="w-4 h-4" />
                  </Button>
                  <Button
                    variant="default"
                    size="icon"
                    className="h-9 w-9 rounded-full"
                    onClick={togglePlayPause}
                    title={isPlaying ? "Pause (Space)" : "Play (Space)"}
                  >
                    {isPlaying ? (
                      <Pause className="w-4 h-4" />
                    ) : (
                      <Play className="w-4 h-4 ml-0.5" />
                    )}
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    onClick={() =>
                      jumpToClip(Math.min(clips.length - 1, currentIdx + 1), isPlaying)
                    }
                    disabled={currentIdx >= clips.length - 1}
                    title="Next shot (Right Arrow)"
                  >
                    <SkipForward className="w-4 h-4" />
                  </Button>

                  <span className="ml-2 text-xs font-mono text-muted-foreground">
                    {formatSec(totalElapsed)} / {formatSec(totalDuration)}
                  </span>
                </div>

                <div className="flex items-center gap-1">
                  <Button
                    variant="ghost"
                    size="sm"
                    className="h-8 px-2 text-xs font-mono"
                    onClick={cycleSpeed}
                    title="Playback speed"
                  >
                    {playbackRate}x
                  </Button>
                  <Button
                    variant={loop ? "secondary" : "ghost"}
                    size="icon"
                    className={cn("h-8 w-8", loop && "text-primary")}
                    onClick={() => setLoop((l) => !l)}
                    title={loop ? "Loop scene: ON (L)" : "Loop scene: OFF (L)"}
                  >
                    <Repeat className="w-4 h-4" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    onClick={() => setIsMuted((m) => !m)}
                    title={isMuted ? "Unmute (M)" : "Mute (M)"}
                  >
                    {isMuted ? (
                      <VolumeX className="w-4 h-4" />
                    ) : (
                      <Volume2 className="w-4 h-4" />
                    )}
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    onClick={handleFullscreen}
                    title="Fullscreen (F)"
                  >
                    <Maximize2 className="w-4 h-4" />
                  </Button>
                </div>
              </div>
            </div>

            {/* Shot Playlist Strip */}
            <div className="px-4 py-2.5 bg-muted/20 border-t border-border/60 overflow-x-auto shrink-0">
              <div className="flex items-center gap-2 min-w-max">
                {clips.map((clip, idx) => {
                  const active = idx === currentIdx;
                  return (
                    <button
                      key={clip.key}
                      ref={(el) => {
                        stripItemRefs.current[clip.key] = el;
                      }}
                      type="button"
                      onClick={() => jumpToClip(idx, true)}
                      className={cn(
                        "flex items-center gap-2 px-2 py-1.5 rounded-md border text-left transition-all shrink-0",
                        active
                          ? "border-primary bg-primary/10 ring-1 ring-primary/40 shadow-sm"
                          : "border-border/60 bg-card hover:border-primary/40 hover:bg-muted/50"
                      )}
                    >
                      <div className="w-12 h-7 rounded overflow-hidden bg-black/40 shrink-0 flex items-center justify-center">
                        {clip.poster ? (
                          <img
                            src={clip.poster}
                            alt={clip.label}
                            className="w-full h-full object-cover"
                          />
                        ) : (
                          <VideoIcon className="w-3.5 h-3.5 text-muted-foreground" />
                        )}
                      </div>
                      <div className="min-w-0">
                        <div className="text-xs font-semibold leading-tight flex items-center gap-1">
                          <span>{clip.label}</span>
                          {active && isPlaying && (
                            <span className="w-1.5 h-1.5 rounded-full bg-primary animate-pulse" />
                          )}
                        </div>
                        <div className="text-[10px] text-muted-foreground leading-tight">
                          {clip.sceneLabel ? `${clip.sceneLabel} · ` : ""}
                          {formatSec(clipDurations[idx] || 0)}
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
