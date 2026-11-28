import { useEffect, useState } from "react";

export type OrbStage = "processing" | "preparing";

/**
 * "Liquid glass" waiting indicator: coloured light rolls inside a frosted,
 * gently morphing glass lens. Shown only while the person really waits
 * (processing an answer, or preparing the spoken reply). It fades in after a
 * short delay so instant replies do not flicker.
 */
export function GlassOrb({ stage, labels }: { stage: OrbStage; labels: { processing: string; preparing: string; slow: string } }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    setSlow(false);
    const timer = window.setTimeout(() => setSlow(true), 6000);
    return () => window.clearTimeout(timer);
  }, [stage]);
  const label = slow ? labels.slow : labels[stage];
  return <div className={`glass-orb-wrap ${stage}`} role="status" aria-live="polite">
    <div className="glass-orb" aria-hidden="true">
      <span className="glass-blob one" /><span className="glass-blob two" /><span className="glass-blob three" />
      <span className="glass-lens" />
    </div>
    <p className="glass-label">{label}</p>
  </div>;
}
