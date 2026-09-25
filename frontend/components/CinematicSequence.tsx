"use client";

import { useEffect, useRef, useState } from "react";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";

import {
  INCIDENT_SEQUENCE_DURATION,
  sequenceChapters,
} from "@/utils/sequence";
import { capabilityIntro, capabilitySteps } from "@/utils/capabilities";

import {
  IncidentFrameSequence,
  type IncidentFrameSequenceHandle,
} from "./IncidentFrameSequence";

gsap.registerPlugin(ScrollTrigger);

type MotionPreference = "pending" | "full" | "reduced";
type SequenceState = "loading" | "ready" | "error";

function useMotionPreference() {
  const [preference, setPreference] = useState<MotionPreference>("pending");

  useEffect(() => {
    const mediaQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    const updatePreference = () =>
      setPreference(mediaQuery.matches ? "reduced" : "full");

    updatePreference();
    mediaQuery.addEventListener("change", updatePreference);

    return () => mediaQuery.removeEventListener("change", updatePreference);
  }, []);

  return preference;
}

export function CinematicSequence() {
  const motionPreference = useMotionPreference();
  const [sequenceState, setSequenceState] = useState<SequenceState>("loading");

  const sectionRef = useRef<HTMLElement>(null);
  const frameLayerRef = useRef<HTMLDivElement>(null);
  const endTransitionRef = useRef<HTMLDivElement>(null);
  const introCopyRef = useRef<HTMLDivElement>(null);
  const transitionCopyRef = useRef<HTMLDivElement>(null);
  const spillCopyRef = useRef<HTMLDivElement>(null);
  const attributionCopyRef = useRef<HTMLDivElement>(null);
  const frameSequenceRef = useRef<IncidentFrameSequenceHandle>(null);

  // Cursor-tracked parallax on the hero copy — spring-damped, decorative only.
  useEffect(() => {
    if (motionPreference !== "full") {
      return;
    }

    const section = sectionRef.current;
    const target = introCopyRef.current;

    if (!section || !target) {
      return;
    }

    const moveX = gsap.quickTo(target, "x", {
      duration: 0.9,
      ease: "power3.out",
    });
    const moveY = gsap.quickTo(target, "y", {
      duration: 0.9,
      ease: "power3.out",
    });

    const handlePointerMove = (event: PointerEvent) => {
      const rect = section.getBoundingClientRect();
      const relX = (event.clientX - rect.left) / rect.width - 0.5;
      const relY = (event.clientY - rect.top) / rect.height - 0.5;
      moveX(relX * -14);
      moveY(relY * -10);
    };

    const handlePointerLeave = () => {
      moveX(0);
      moveY(0);
    };

    section.addEventListener("pointermove", handlePointerMove);
    section.addEventListener("pointerleave", handlePointerLeave);

    return () => {
      section.removeEventListener("pointermove", handlePointerMove);
      section.removeEventListener("pointerleave", handlePointerLeave);
    };
  }, [motionPreference]);

  useEffect(() => {
    if (motionPreference !== "full") {
      return;
    }

    const section = sectionRef.current;

    if (!section) {
      return;
    }

    let contextRevert: (() => void) | undefined;
    let timelineCreated = false;
    const frameEnd = 0.96;
    const endTransitionStart = 0.86;

    const initializeSequence = () => {
      if (timelineCreated) {
        return;
      }

      timelineCreated = true;
      const updateSequence = (scrollProgress: number) => {
        const frameProgress = Math.min(
          1,
          Math.max(0, scrollProgress / frameEnd),
        );
        const endTransitionProgress = Math.min(
          1,
          Math.max(
            0,
            (scrollProgress - endTransitionStart) /
              (1 - endTransitionStart),
          ),
        );
        const sequenceTime = frameProgress * INCIDENT_SEQUENCE_DURATION;

        if (frameLayerRef.current) {
          frameLayerRef.current.style.opacity = "1";
        }
        if (endTransitionRef.current) {
          endTransitionRef.current.style.transform = `translate3d(0, ${
            (1 - endTransitionProgress) * 100
          }%, 0)`;
        }

        frameSequenceRef.current?.seek(sequenceTime);
      };

      updateSequence(0);

      const context = gsap.context(() => {
        const timeline = gsap.timeline({
          defaults: { ease: "none" },
          scrollTrigger: {
            trigger: section,
            start: "top top",
            end: () => `+=${Math.max(window.innerHeight * 3.2, 1800)}`,
            scrub: true,
            invalidateOnRefresh: true,
            onUpdate: (self) => {
              updateSequence(self.progress);
            },
          },
        });

        timeline
          .to(
            introCopyRef.current,
            { opacity: 0, y: -24, duration: 0.14 },
            0.14,
          )
          // Each chapter fully reaches opacity 0 before the next starts
          // fading in — the boxes overlap on screen, so any simultaneous
          // nonzero opacity shows as double-exposed ghosting.
          .to(
            transitionCopyRef.current,
            { opacity: 1, y: 0, duration: 0.05 },
            0.27,
          )
          .to(
            transitionCopyRef.current,
            { opacity: 0, y: -14, duration: 0.05 },
            0.42,
          )
          .to(spillCopyRef.current, { opacity: 1, y: 0, duration: 0.05 }, 0.5)
          .to(spillCopyRef.current, { opacity: 0, y: -14, duration: 0.05 }, 0.65)
          .to(
            attributionCopyRef.current,
            { opacity: 1, y: 0, duration: 0.05 },
            0.73,
          )
          .to(
            attributionCopyRef.current,
            { opacity: 0, y: -14, duration: 0.03 },
            endTransitionStart - 0.03,
          )
          // ScrollTrigger scrubs the timeline's *progress* (0-1), which
          // maps to its *duration* — pin that duration to exactly 1 so
          // every position above (already authored on a 0-1 scale) lines
          // up with actual scroll progress instead of being silently
          // rescaled to whatever the last tween's end time happens to be.
          .set({}, {}, 1);

        ScrollTrigger.refresh();
      }, section);

      contextRevert = () => {
        context.revert();
      };
    };

    initializeSequence();

    return () => {
      contextRevert?.();
    };
  }, [motionPreference]);

  return (
    <section
      ref={sectionRef}
      id="sequence"
      className="sequence-shell"
      data-motion={motionPreference}
      aria-labelledby="sequence-heading"
    >
      <div className="sequence-stage">
        <div ref={frameLayerRef} className="sequence-layer frame-layer">
          {motionPreference !== "pending" && (
            <IncidentFrameSequence
              ref={frameSequenceRef}
              duration={INCIDENT_SEQUENCE_DURATION}
              onReady={() => setSequenceState("ready")}
              onError={() => setSequenceState("error")}
            />
          )}
        </div>

        <div className="sequence-wash" aria-hidden="true" />

        <div className="sequence-scan" aria-hidden="true" />
        <div className="sequence-grain" aria-hidden="true" />

        <div
          ref={endTransitionRef}
          className="sequence-end-transition"
        >
          <div className="sequence-end-capability" aria-hidden="true">
            <p className="sequence-end-mark">Astraea</p>

            <div className="sequence-end-copy">
              <p className="phase-label">WHAT IT CONNECTS</p>
              <h2>{capabilityIntro.title}</h2>
              <p>{capabilityIntro.description}</p>
            </div>

            <ol className="sequence-end-chain">
              {capabilitySteps.map((step) => (
                <li key={step.index} className="sequence-end-chain-item">
                  <span className="sequence-end-chain-index">{step.index}</span>
                  <span className="sequence-end-chain-label">{step.label}</span>
                  <span className="sequence-end-chain-detail">{step.detail}</span>
                </li>
              ))}
            </ol>
          </div>
        </div>

        <div ref={introCopyRef} className="sequence-copy sequence-copy--hero">
          <h1 id="sequence-heading">Astraea</h1>
          <p className="hero-description">Eyes in the sky for the silence of the sea.</p>
        </div>

        <div ref={transitionCopyRef} className="sequence-copy sequence-copy--moment">
          <span className="sequence-chapter-scrim" aria-hidden="true" />
          <span className="sequence-chapter-mark" aria-hidden="true">
            {sequenceChapters[0].chapter}
          </span>
          <div className="sequence-chapter-copy">
            <p className="phase-label">{sequenceChapters[0].label}</p>
            <p className="sequence-copy-headline">{sequenceChapters[0].text}</p>
            <p className="sequence-copy-detail">{sequenceChapters[0].detail}</p>
          </div>
        </div>

        <div ref={spillCopyRef} className="sequence-copy sequence-copy--spill">
          <span className="sequence-chapter-scrim" aria-hidden="true" />
          <span className="sequence-chapter-mark" aria-hidden="true">
            {sequenceChapters[1].chapter}
          </span>
          <div className="sequence-chapter-copy">
            <p className="phase-label">{sequenceChapters[1].label}</p>
            <p className="sequence-copy-headline">{sequenceChapters[1].text}</p>
            <p className="sequence-copy-detail">{sequenceChapters[1].detail}</p>
          </div>
        </div>

        <div ref={attributionCopyRef} className="sequence-copy sequence-copy--attribution">
          <span className="sequence-chapter-scrim" aria-hidden="true" />
          <span className="sequence-chapter-mark" aria-hidden="true">
            {sequenceChapters[2].chapter}
          </span>
          <div className="sequence-chapter-copy">
            <p className="phase-label">{sequenceChapters[2].label}</p>
            <p className="sequence-copy-headline">{sequenceChapters[2].text}</p>
            <p className="sequence-copy-detail">{sequenceChapters[2].detail}</p>
          </div>
        </div>

        <div className="media-status" data-state={sequenceState} role="status" aria-live="polite">
          {sequenceState === "loading" && "Preparing incident sequence"}
          {sequenceState === "ready" && "Incident sequence ready"}
          {sequenceState === "error" && "The incident sequence could not load"}
        </div>
      </div>
    </section>
  );
}
