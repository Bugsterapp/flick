"use client";

import { memo, useState, useEffect } from "react";
import { formatReplayTimestamp } from "@/lib/utils";
import {
  ExternalLink,
  Loader2,
  Monitor,
  Play,
} from "lucide-react";

interface ReplayPlayerProps {
  replayUrl: string | undefined;
  replayEmbedToken: string | undefined;
  replaySeekUrl: string | undefined;
  replayTimestampMs: number | undefined;
  posthogExternalUrl: string | null | undefined;
  embedPending: boolean;
  iframeKey: number;
  onJumpToMoment: () => void;
}

export const ReplayPlayer = memo(function ReplayPlayer({
  replayUrl,
  replayEmbedToken,
  replaySeekUrl,
  replayTimestampMs,
  posthogExternalUrl,
  embedPending,
  iframeKey,
  onJumpToMoment,
}: ReplayPlayerProps) {
  const [iframeLoading, setIframeLoading] = useState(true);
  const [iframeError, setIframeError] = useState(false);

  useEffect(() => {
    setIframeLoading(true);
    setIframeError(false);
  }, [iframeKey]);

  return (
    <div className="w-full bg-white border border-dark-900/10 rounded-2xl shadow-sm overflow-hidden flex flex-col">
      {/* Video player */}
      <div className="w-full bg-[#1A1A1A] aspect-video relative flex flex-col">
        {replayEmbedToken && replayUrl && !iframeError ? (
          <>
            {iframeLoading && (
              <div className="absolute inset-0 flex items-center justify-center z-10">
                <Loader2 className="h-8 w-8 animate-spin text-dark-600/50" />
              </div>
            )}
            <iframe
              key={iframeKey}
              src={replaySeekUrl}
              className="w-full h-full"
              allow="fullscreen"
              style={{ border: "none" }}
              onLoad={() => setIframeLoading(false)}
              onError={() => {
                setIframeLoading(false);
                setIframeError(true);
              }}
            />
          </>
        ) : replayUrl && embedPending ? (
          <div className="m-auto text-center flex flex-col items-center">
            <Loader2 className="h-8 w-8 animate-spin mb-3 text-dark-600/30" />
            <p className="text-sm text-dark-600/30">Loading replay...</p>
          </div>
        ) : replayUrl ? (
          <div className="m-auto text-center flex flex-col items-center">
            <Monitor className="h-12 w-12 mb-3 text-dark-600/20" />
            <p className="text-sm font-medium text-dark-600/30">
              {iframeError ? "Replay failed to load" : "Replay embedding unavailable"}
            </p>
            <a
              href={posthogExternalUrl ?? replayUrl}
              target="_blank"
              rel="noreferrer"
              className="mt-4 inline-flex items-center gap-1.5 px-5 py-2.5 text-sm font-medium bg-white/10 text-white rounded-xl hover:bg-white/20 transition-colors"
            >
              Watch in PostHog
              <ExternalLink className="h-4 w-4" />
            </a>
          </div>
        ) : (
          <div className="m-auto text-center flex flex-col items-center">
            <Monitor className="h-12 w-12 mb-3 text-dark-600/20" />
            <p className="text-sm font-medium text-dark-600/30">No replay available</p>
          </div>
        )}
      </div>

      {/* Metadata bar */}
      <div className="flex items-center justify-between px-5 py-3 border-t border-dark-900/10 bg-white">
        <div className="flex items-center gap-4">
          {replayTimestampMs != null ? (
            <div className="flex items-center gap-3">
              <button
                onClick={onJumpToMoment}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-dark-900 text-white rounded-lg hover:bg-dark-900/90 transition-colors"
              >
                <Play className="h-3 w-3 fill-current" />
                Jump to bug
              </button>
              <div className="flex items-center gap-1.5 text-xs font-medium text-dark-600/70">
                <div className="w-1.5 h-1.5 rounded-full bg-red-500 animate-pulse" />
                {formatReplayTimestamp(replayTimestampMs)}
              </div>
            </div>
          ) : (
            <div />
          )}
        </div>
        <div className="flex items-center gap-3 shrink-0 ml-auto">
          {posthogExternalUrl && (
            <a
              href={posthogExternalUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-sky-500 hover:text-sky-600 transition-colors"
              title="Open in PostHog (full replay)"
            >
              <ExternalLink className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Watch in PostHog</span>
            </a>
          )}
        </div>
      </div>
    </div>
  );
});
