// Colour pairs of the semantic tokens: urgency, state and kind. Components add them through className.
export const tone = {
  urgent: "bg-urgent-soft text-urgent",
  soon: "bg-soon-soft text-soon",
  later: "bg-later-soft text-later",
  ok: "bg-ok-soft text-ok",
  violet: "bg-violet-soft text-violet",
  muted: "bg-muted text-muted-foreground",
} as const;

export type Tone = keyof typeof tone;
