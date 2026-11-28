import { useLayoutEffect, useMemo, useRef, useState } from "react";
import type { CaptionProgress } from "./useAssistantSpeech";

/** Reserve line positions, but centre only letters that have started sounding. */
export function WordSubtitles({ text, progress }: { text: string; progress: CaptionProgress }) {
  const element = useRef<HTMLDivElement | null>(null);
  const characters = useMemo(() => Array.from(text), [text]);
  const [lines, setLines] = useState<Array<{ start: number; end: number }>>([]);

  useLayoutEffect(() => {
    const node = element.current;
    if (!node) return;
    const measure = () => {
      const style = getComputedStyle(node);
      const canvas = document.createElement("canvas");
      const context = canvas.getContext("2d");
      if (!context) { setLines([{ start: 0, end: characters.length }]); return; }
      context.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
      const spacing = parseFloat(style.letterSpacing) || 0;
      const width = node.clientWidth;
      if (!width) return;
      const result: Array<{ start: number; end: number }> = [];
      let start = 0;
      while (start < characters.length) {
        while (start < characters.length && /\s/.test(characters[start])) start++;
        if (start >= characters.length) break;
        let end = start, lastSpace = -1;
        while (end < characters.length) {
          if (characters[end] === "\n") break;
          const candidate = characters.slice(start, end + 1).join("");
          if (end > start && context.measureText(candidate).width + spacing * (candidate.length - 1) > width - 2) break;
          if (/\s/.test(characters[end])) lastSpace = end;
          end++;
        }
        if (end < characters.length && characters[end] !== "\n" && lastSpace > start) end = lastSpace;
        let trimmedEnd = end;
        while (trimmedEnd > start && /\s/.test(characters[trimmedEnd - 1])) trimmedEnd--;
        result.push({ start, end: trimmedEnd });
        start = Math.max(start + 1, end);
      }
      setLines(result);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, [characters]);

  return <div className="voice-subtitles" ref={element} aria-hidden="true">
    {lines.map(({ start, end }) => <div className="voice-subtitle-line" key={`${text}-${start}`}>
      <span className="voice-subtitle-prefix">{characters.slice(start, end).map((character, offset) => {
        const index = start + offset, began = progress.starts[index];
        if (began === undefined || progress.time < began) return null;
        return <span className="voice-subtitle-letter" key={index}
          style={{ opacity: Math.min(1, Math.max(0, (progress.time - began) / .12)) }}>{character}</span>;
      })}</span>
    </div>)}
  </div>;
}
