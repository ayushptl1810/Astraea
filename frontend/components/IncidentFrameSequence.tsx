"use client";

import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
} from "react";

import {
  getIncidentFrameSrc,
  INCIDENT_FRAME_COUNT,
  INCIDENT_FRAME_RATE,
} from "@/utils/sequence";

export type IncidentFrameSequenceHandle = {
  seek: (seconds: number) => void;
};

type IncidentFrameSequenceProps = {
  duration: number;
  onError?: () => void;
  onReady?: () => void;
};

const PRELOAD_AHEAD = 18;
const PRELOAD_BEHIND = 6;

function clamp(value: number, minimum: number, maximum: number) {
  return Math.min(maximum, Math.max(minimum, value));
}

export const IncidentFrameSequence = forwardRef<
  IncidentFrameSequenceHandle,
  IncidentFrameSequenceProps
>(function IncidentFrameSequence({ duration, onError, onReady }, ref) {
  const displayRef = useRef<HTMLDivElement>(null);
  const currentFrameRef = useRef(-1);
  const targetFrameRef = useRef(-1);
  const loadedFramesRef = useRef(new Set<number>());
  const loadingFramesRef = useRef(new Set<number>());
  const onFrameLoadedRef = useRef(new Map<number, () => void>());
  const callbacksRef = useRef({ onError, onReady });

  callbacksRef.current = { onError, onReady };

  const showFrame = useCallback((index: number) => {
    const display = displayRef.current;

    if (!display || currentFrameRef.current === index) {
      return;
    }

    currentFrameRef.current = index;
    display.dataset.frame = String(index);
    display.style.backgroundImage = `url("${getIncidentFrameSrc(index)}")`;
  }, []);

  const loadFrame = useCallback((index: number, isInitial = false) => {
    if (
      index < 0 ||
      index >= INCIDENT_FRAME_COUNT ||
      loadedFramesRef.current.has(index) ||
      loadingFramesRef.current.has(index)
    ) {
      return;
    }

    loadingFramesRef.current.add(index);
    const image = new window.Image();

    image.onload = () => {
      loadingFramesRef.current.delete(index);
      loadedFramesRef.current.add(index);

      if (isInitial) {
        callbacksRef.current.onReady?.();
      }

      onFrameLoadedRef.current.get(index)?.();
      onFrameLoadedRef.current.delete(index);
    };

    image.onerror = () => {
      loadingFramesRef.current.delete(index);

      if (isInitial) {
        callbacksRef.current.onError?.();
      }
    };

    image.src = getIncidentFrameSrc(index);
  }, []);

  const preloadAround = useCallback((centerIndex: number) => {
    const minimum = Math.max(0, centerIndex - PRELOAD_BEHIND);
    const maximum = Math.min(
      INCIDENT_FRAME_COUNT - 1,
      centerIndex + PRELOAD_AHEAD,
    );

    for (let index = minimum; index <= maximum; index += 1) {
      loadFrame(index);
    }
  }, [loadFrame]);

  useImperativeHandle(
    ref,
    () => ({
      seek(seconds) {
        const position = clamp(
          Math.round(
            Math.min(duration, Math.max(0, seconds)) * INCIDENT_FRAME_RATE,
          ),
          0,
          INCIDENT_FRAME_COUNT - 1,
        );

        targetFrameRef.current = position;
        preloadAround(position);

        if (loadedFramesRef.current.has(position)) {
          showFrame(position);
          return;
        }

        // Frame isn't decoded yet — keep the current frame on screen
        // (rather than flashing to empty) and swap in as soon as it loads,
        // as long as scrolling hasn't already moved past it.
        loadFrame(position);
        onFrameLoadedRef.current.set(position, () => {
          if (targetFrameRef.current === position) {
            showFrame(position);
          }
        });
      },
    }),
    [duration, preloadAround, showFrame],
  );

  useEffect(() => {
    loadFrame(0, true);
    preloadAround(0);

    const loadedFrames = loadedFramesRef.current;
    const loadingFrames = loadingFramesRef.current;

    return () => {
      loadedFrames.clear();
      loadingFrames.clear();
    };
  }, [loadFrame, preloadAround]);

  return (
    <div className="incident-frame-stack" aria-hidden="true">
      <div
        ref={displayRef}
        className="incident-frame-image"
        data-frame="0"
        role="presentation"
        style={{ backgroundImage: `url("${getIncidentFrameSrc(0)}")` }}
      />
    </div>
  );
});
