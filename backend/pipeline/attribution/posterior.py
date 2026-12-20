"""Best physics fit + gated behavioural prior + explicit null hypothesis."""

import numpy as np

from backend.pipeline.attribution.config import Config


def rank(
    best: dict[int, dict], features: dict[int, dict], cfg: Config, chance_fit: float | None = None
) -> tuple[list[dict], float]:
    """``chance_fit`` is the best fit any vessel reaches against displaced copies of the slick.

    In dense traffic some vessel always lines up with a small slick by coincidence, so the
    "no listed vessel" hypothesis must beat that level, not a fixed constant.
    """
    null_fit = max(cfg.null_fit, chance_fit or 0.0)
    mmsis = list(best)
    if not mmsis:
        return [], 1.0
    fits = np.array([best[mmsi]["fit"] for mmsi in mmsis], dtype=float)
    # behaviour only breaks ties among physically plausible vessels; it can never create a suspect alone
    gate = fits >= cfg.min_fit_for_prior
    terms = [
        {key: (weight * features[mmsi][key] if gate[index] else 0.0) for key, weight in cfg.prior_weights.items()}
        for index, mmsi in enumerate(mmsis)
    ]
    priors = np.array([sum(term.values()) for term in terms])
    # vessel prior mass split over N so crowds of irrelevant vessels can't drown out the null
    log_vessel = np.log((1 - cfg.null_prior) / len(mmsis)) + fits / cfg.tau + priors
    log_null = np.log(cfg.null_prior) + null_fit / cfg.tau
    scores = np.append(log_vessel, log_null)
    probabilities = np.exp(scores - scores.max())
    probabilities /= probabilities.sum()
    ranking = [
        {
            "mmsi": mmsi,
            "posterior": float(probabilities[index]),
            "fit": float(fits[index]),
            "physics_loglik": float(fits[index] / cfg.tau),
            "prior_logodds": float(priors[index]),
            "prior_terms": terms[index],
        }
        for index, mmsi in enumerate(mmsis)
    ]
    ranking.sort(key=lambda item: item["posterior"], reverse=True)
    return ranking, float(probabilities[-1])
