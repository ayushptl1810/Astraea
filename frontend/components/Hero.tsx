import Link from "next/link";
import { preload } from "react-dom";

import { HeroScene } from "@/components/HeroScene";

// Self-hosted copy of https://prod.spline.design/Or1EYaWcdoHTMFqx/scene.splinecode
// (same origin, cacheable). Re-download it after editing the scene in Spline.
const SCENE_URL = "/media/hero.splinecode";

export function Hero() {
  // The poster is the LCP paint; fetch it before the CSS that references it.
  preload("/media/incident-hero.webp", { as: "image", fetchPriority: "high" });

  return (
    <section className="hero" aria-labelledby="hero-heading">
      <HeroScene scene={SCENE_URL} />
      <div className="hero-spline-cover" aria-hidden="true" />
      <div className="hero-copy">
        <p className="section-label hero-eyebrow">Satellite oil-spill intelligence</p>
        <h1 id="hero-heading">Astraea</h1>
        <p>Eyes in the sky for the silence of the sea.</p>
        <div className="hero-actions">
          <Link className="closing-cta" href="/incidents">Open incident view</Link>
          <a className="hero-link" href="#capability">How it works</a>
        </div>
      </div>
      <div className="hero-meta" aria-hidden="true">
        <span>Sentinel-1 SAR · AIS · Metocean drift</span>
        <span>Detect → Attribute → Forecast → Respond</span>
      </div>
    </section>
  );
}
