export const capabilityIntro = {
  title: "Make the first signal useful.",
  description:
    "One evidence chain connects detection, attribution, and response planning before assumptions harden.",
} as const;

export const capabilitySteps = [
  {
    index: "01",
    label: "Detect",
    detail: "Spot the sheen in a SAR pass before it disperses.",
  },
  {
    index: "02",
    label: "Attribute",
    detail: "Trace it to a vessel using AIS history and drift.",
  },
  {
    index: "03",
    label: "Respond",
    detail: "Hand off a dispatch plan a team can act on.",
  },
] as const;
