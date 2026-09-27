import Link from "next/link";

import { TideBackdrop } from "@/components/SectionBackdrops";

export function ClosingSection() {
  return (
    <section className="closing-section" aria-labelledby="closing-heading">
      <div className="closing-panel">
        <TideBackdrop />
        <div className="closing-scrim" aria-hidden="true" />

        <div className="closing-content">
          <h2 id="closing-heading">See the chain on a living globe.</h2>
          <p>
            Replay a real spill hour by hour: the slick on the Sentinel-1
            scene, the drift traced back to its source, and where it heads next.
          </p>
          <Link className="closing-cta" href="/incidents">
            Open incident view
          </Link>
        </div>
      </div>
    </section>
  );
}
