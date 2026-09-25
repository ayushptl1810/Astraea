export const INCIDENT_HERO_SRC = "/media/incident-hero.jpg";
export const INCIDENT_FRAME_COUNT = 288;
export const INCIDENT_FRAME_RATE = 12;
export const INCIDENT_SEQUENCE_DURATION = 24;
export const INCIDENT_FRAME_DIRECTORY = "/media/incident-frames";

export function getIncidentFrameSrc(index: number) {
  return `${INCIDENT_FRAME_DIRECTORY}/frame-${String(index).padStart(4, "0")}.jpg`;
}

export const sequenceChapters = [
  {
    chapter: "01",
    label: "THE HANDOFF",
    text: "From a surface signal to a traceable event.",
    detail:
      "A pixel-level change on the water becomes the start of a chain that ends in a decision.",
  },
  {
    chapter: "02",
    label: "OBSERVE",
    text: "See the change in water.",
    detail:
      "Synthetic aperture radar catches what optical cameras miss, day or night, through cloud cover.",
  },
  {
    chapter: "03",
    label: "ATTRIBUTE",
    text: "Trace the vessel behind it.",
    detail:
      "AIS history and drift modeling narrow an ocean of traffic down to a short list of candidates.",
  },
] as const;

export function formatTimestamp(seconds: number) {
  const safeSeconds = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(safeSeconds / 60);
  const remainder = safeSeconds % 60;

  return `${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`;
}
