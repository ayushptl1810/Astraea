const usps = [
  {
    title: "Forward-simulated attribution",
    description:
      "Every candidate vessel's release is simulated forward and scored against the observed slick, then Bayesian-ranked.",
    typical: "backward hindcast, then filter",
    detail: "100k particles · 48 h · one batched drift run",
  },
  {
    title: "Evidence packet, claim-ready",
    description:
      "Detection record, attribution breakdown, timeline and AIS gaps mapped to NOS-DCP, MARPOL Annex I and CLC.",
    typical: "a map screenshot",
  },
  {
    title: "Honest gap disclosure",
    description:
      "Missing AIS coverage, cloud cover and low confidence are stated up front instead of silently degrading the result.",
    typical: "false precision",
  },
  {
    title: "Response priority",
    description:
      "The forecast is crossed with protected areas, ports and the nearest ICG station to rank urgency and tactics.",
    typical: "stops at trajectory",
  },
  {
    title: "Repeat-offender memory",
    description:
      "Suspects persist across incidents, so weak single-incident signals compound into a pattern.",
    typical: "a one-off result",
  },
] as const;

const proof = [
  ["Culprit ranked #1", "9 / 10 runs"],
  ["Release time recovered", "9 / 10 runs"],
  ["“Suspect” label only at", "posterior ≥ 0.8"],
] as const;

export function UspSection() {
  return (
    <section id="why" className="usp-section" aria-labelledby="usp-heading">
      <div className="usp-layout">
        <div className="usp-intro">
          <p className="section-label">WHY ASTRAEA</p>
          <h2 id="usp-heading">What no one else in the chain does.</h2>
          <p className="usp-intro-copy">
            Detection and drift are table stakes. Astraea carries the signal
            all the way to a document a coast guard or claims fund can act on,
            and says out loud what it doesn&rsquo;t know.
          </p>

          <dl className="usp-proof">
            <div className="usp-proof-head">
              <dt>Planted-culprit twin test</dt>
              <dd>Synthetic</dd>
            </div>
            {proof.map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        </div>

        <ol className="usp-ledger">
          {usps.map((usp, index) => (
            <li key={usp.title} className="usp-row">
              <span className="usp-index" aria-hidden="true">
                {String(index + 1).padStart(2, "0")}
              </span>
              <div className="usp-row-copy">
                <h3>{usp.title}</h3>
                <p>{usp.description}</p>
                {"detail" in usp ? (
                  <p className="usp-row-detail">{usp.detail}</p>
                ) : null}
              </div>
              <p className="usp-typical">
                <span>vs. typical</span>
                {usp.typical}
              </p>
            </li>
          ))}
        </ol>
      </div>

      <p className="usp-caption">
        Investigative evidence packet — not proof of liability.
      </p>
    </section>
  );
}
