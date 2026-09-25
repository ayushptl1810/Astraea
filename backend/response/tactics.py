"""USP 5a: transparent, rule-based response-tactic recommendations."""

from __future__ import annotations

NOAA_ORR = "NOAA ORR 'Characteristics of Response Strategies'"
ITOPF_5 = "ITOPF TIP 5 (boom containment)"
ITOPF_4 = "ITOPF TIP 4 (dispersants)"
ITOPF_2 = "ITOPF TIP 2 (weathering)"

# Thresholds are the ranges documented in Plan.md §5c and USP_Spec.md §6.1.
MECH_MAX_WAVE_M = 0.6  # effectiveness drops sharply beyond 0.6-0.9 m [NOAA ORR]
MECH_MAX_CURRENT_MS = 0.35  # containment weakens above 0.35-0.5 m/s [ITOPF TIP 5]
DISPERSANT_MIN_WIND_MS = 4.0  # useful operating wind range starts around 4 m/s [ITOPF TIP 4]
DISPERSANT_MAX_WIND_KT = 25.0  # ineffective/unsafe beyond about 25 kt [NOAA ORR]
DISPERSANT_MAX_WAVE_M = 3.0  # not recommended beyond about 3 m waves [NOAA ORR]
DISPERSANT_MAX_VISCOSITY_CST = 5000.0  # lower end of the 5,000-10,000 cSt ceiling [ITOPF TIP 4]
BURN_MIN_WAVE_M = 0.6  # ignitable in the 0.6-0.9 m wave range [NOAA ORR]
BURN_MAX_WAVE_M = 0.9
BURN_MAX_WIND_KT = 20.0  # hard to ignite above 20 kt [NOAA ORR]
MS_PER_KT = 0.514444


def recommend(
    wind_speed_ms: float | None = None,
    wave_height_m: float | None = None,
    current_speed_ms: float | None = None,
    oil_viscosity_cst: float | None = None,
    *,
    wind: float | None = None,
    wave: float | None = None,
    current: float | None = None,
) -> list[dict]:
    """Return every tactic whose documented conditions are met or marginal.

    ``wind``/``wave``/``current`` keyword aliases are accepted for ergonomic
    calls from notebooks; the canonical interface uses the explicit ``*_ms``
    and ``*_m`` names.
    """

    wind_speed_ms = wind_speed_ms if wind_speed_ms is not None else wind
    wave_height_m = wave_height_m if wave_height_m is not None else wave
    current_speed_ms = current_speed_ms if current_speed_ms is not None else current
    if wind_speed_ms is None or wave_height_m is None or current_speed_ms is None:
        raise TypeError("wind speed, wave height, and current speed are required")

    wind_speed_ms = float(wind_speed_ms)
    wave_height_m = float(wave_height_m)
    current_speed_ms = float(current_speed_ms)
    wind_kt = wind_speed_ms / MS_PER_KT
    recommendations = []

    if wave_height_m <= MECH_MAX_WAVE_M and current_speed_ms <= MECH_MAX_CURRENT_MS:
        recommendations.append(
            {
                "tactic": "mechanical_recovery",
                "confidence": "meets threshold",
                "source": f"{NOAA_ORR}; {ITOPF_5}",
            }
        )

    if (
        DISPERSANT_MIN_WIND_MS <= wind_speed_ms
        and wind_kt <= DISPERSANT_MAX_WIND_KT
        and wave_height_m <= DISPERSANT_MAX_WAVE_M
    ):
        if oil_viscosity_cst is None:
            recommendations.append(
                {
                    "tactic": "dispersant",
                    "confidence": "marginal",
                    "source": f"{ITOPF_4}; {NOAA_ORR} (oil viscosity unknown, not checked)",
                }
            )
        elif float(oil_viscosity_cst) <= DISPERSANT_MAX_VISCOSITY_CST:
            recommendations.append(
                {
                    "tactic": "dispersant",
                    "confidence": "meets threshold",
                    "source": f"{ITOPF_4}; {NOAA_ORR}",
                }
            )

    if BURN_MIN_WAVE_M <= wave_height_m <= BURN_MAX_WAVE_M:
        recommendations.append(
            {
                "tactic": "in_situ_burn",
                "confidence": "meets threshold" if wind_kt <= BURN_MAX_WIND_KT else "marginal",
                "source": f"{NOAA_ORR} (oil thickness not modeled by this pipeline)",
            }
        )

    recommendations.append(
        {
            "tactic": "natural_attenuation",
            "confidence": "not recommended",
            "source": f"{ITOPF_2} (too slow to rely on for short-term response)",
        }
    )
    return recommendations
