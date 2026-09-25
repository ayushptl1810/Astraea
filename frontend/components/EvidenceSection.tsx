"use client";

import Image from "next/image";
import { useEffect, useRef } from "react";

const evidenceSteps = [
  {
    label: "Observe",
    title: "Read the surface.",
    description:
      "A faint change becomes an incident worth following before it disappears into the noise.",
  },
  {
    label: "Attribute",
    title: "Follow the movement.",
    description:
      "Vessel history gives the surface signal a trail, a direction, and a source to test.",
  },
  {
    label: "Respond",
    title: "Give the next decision a place to start.",
    description:
      "The evidence chain carries forward into the live incident view and the teams acting on it.",
  },
] as const;

export function EvidenceSection() {
  const sectionRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const section = sectionRef.current;

    if (!section) {
      return;
    }

    const reducedMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;

    section.dataset.motion = reducedMotion ? "reduced" : "full";

    if (reducedMotion) {
      section.dataset.revealed = "true";
      return;
    }

    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) {
          return;
        }

        section.dataset.revealed = "true";
        observer.disconnect();
      },
      { rootMargin: "-12% 0px -12%" },
    );

    observer.observe(section);

    return () => observer.disconnect();
  }, []);

  return (
    <section
      ref={sectionRef}
      id="evidence"
      className="evidence-section"
      aria-labelledby="evidence-heading"
    >
      <div className="evidence-header" data-reveal="1">
        <div>
          <p className="section-label">THE EVIDENCE CHAIN</p>
          <h2 id="evidence-heading">
            A signal is only useful when it points somewhere.
          </h2>
        </div>
        <p className="evidence-header-copy">
          Astraea connects the first visible change to the movement and context
          that make a response defensible.
        </p>
      </div>

      <div className="evidence-layout">
        <figure className="evidence-visual" data-reveal="2">
          <div className="evidence-visual-frame">
            <Image
              src="https://images.unsplash.com/photo-1771149437813-10d103d64ec8?auto=format&fit=crop&w=1400&q=80"
              alt="An iridescent oil sheen spreading across the ocean surface"
              fill
              sizes="(max-width: 900px) 100vw, 60vw"
              className="evidence-visual-image"
            />
            <span className="evidence-visual-label">SURFACE / OBSERVE</span>
          </div>
          <figcaption>
            The first clue is often visible before the story is clear.
          </figcaption>
        </figure>

        <div className="evidence-thread" data-reveal="3">
          {evidenceSteps.map((step) => (
            <article className="evidence-step" key={step.label}>
              <p className="section-label">{step.label}</p>
              <h3>{step.title}</h3>
              <p>{step.description}</p>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
