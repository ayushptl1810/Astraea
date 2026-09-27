import Image from "next/image";

import { ThreadsBackdrop } from "@/components/SectionBackdrops";

const stages = [
  {
    key: "detect",
    stat: "01",
    label: "Detect",
    title: "Find the sheen in the noise.",
    description:
      "SAR passes are scored and segmented so a real slick is separated from wind rows and look-alikes within minutes of downlink.",
    image:
      "https://images.unsplash.com/photo-1658059281900-0555f4879ad1?auto=format&fit=crop&w=1400&q=80",
    variant: "primary",
  },
  {
    key: "attribute",
    stat: "02",
    label: "Attribute",
    title: "Narrow the field of vessels.",
    description:
      "AIS tracks and drift physics rank the candidates that could have produced the signal.",
    image:
      "https://images.unsplash.com/photo-1724597500306-a4cbb7d1324e?auto=format&fit=crop&w=1400&q=80",
    variant: "default",
  },
  {
    key: "forecast",
    stat: "03",
    label: "Forecast",
    title: "Project where it moves next.",
    description:
      "Metocean currents and wind carry the slick forward before it reaches a coastline.",
    image:
      "https://images.unsplash.com/photo-1755923040436-c932c873cacf?auto=format&fit=crop&w=1400&q=80",
    variant: "default",
  },
  {
    key: "respond",
    stat: "04",
    label: "Respond",
    title: "Turn the forecast into a dispatch plan.",
    description:
      "Ecological sensitivity and the nearest ICG station data become a response a team can act on the same day.",
    image:
      "https://images.unsplash.com/photo-1515607383190-f0fcd97ba31f?auto=format&fit=crop&w=1400&q=80",
    variant: "wide",
  },
] as const;

export function CapabilitySection() {
  return (
    <section className="capability-section" id="capability">
      <div className="capability-header">
        <ThreadsBackdrop />
        <p className="section-label">HOW ASTRAEA WORKS</p>
        <h2>Four systems, one evidence chain.</h2>
      </div>

      <div className="capability-bento">
        {stages.map((stage) => (
          <article
            key={stage.key}
            className={`capability-cell capability-cell--${stage.variant}`}
          >
            <Image
              src={stage.image}
              alt=""
              fill
              sizes="(max-width: 900px) 100vw, 45vw"
              className="capability-cell-image"
            />
            <div className="capability-cell-scrim" aria-hidden="true" />
            <div className="capability-cell-copy">
              <p className="capability-cell-stat">{stage.stat}</p>
              <h3>{stage.title}</h3>
              <p>{stage.description}</p>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
