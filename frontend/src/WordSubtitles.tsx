import { useLayoutEffect, useMemo, useRef, useState } from "react";

/** Completed lines stay still; only the growing, visible line is re-centred. */
export function WordSubtitles({ text, visibleWords }: { text: string; visibleWords: number }) {
  const element = useRef<HTMLDivElement | null>(null);
  const words = useMemo(() => text.trim().split(/\s+/).filter(Boolean), [text]);
  const [lines, setLines] = useState<Array<{ start: number; end: number }>>([]);

  useLayoutEffect(() => {
    const node = element.current;
    if (!node) return;
    const measure = () => {
      const style = getComputedStyle(node);
      const canvas = document.createElement("canvas");
      const context = canvas.getContext("2d");
      if (!context) { setLines([{ start: 0, end: words.length }]); return; }
      context.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
      const spacing = parseFloat(style.letterSpacing) || 0;
      const width = node.clientWidth;
      if (!width) return;
      const result: Array<{ start: number; end: number }> = [];
      let start = 0;
      for (let end = 1; end <= words.length; end++) {
        const candidate = words.slice(start, end).join(" ");
        if (end > start + 1 && context.measureText(candidate).width + spacing * (candidate.length - 1) > width - 2) {
          result.push({ start, end: end - 1 });
          start = end - 1;
        }
      }
      if (start < words.length) result.push({ start, end: words.length });
      setLines(result);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, [words]);

  return <div className="voice-subtitles" ref={element} aria-hidden="true">
    {lines.map(({ start, end }) => <div className="voice-subtitle-line" key={`${text}-${start}`}>
      <span>{words.slice(start, Math.min(end, Math.max(start, visibleWords))).join(" ")}</span>
    </div>)}
  </div>;
}
