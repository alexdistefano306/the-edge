"use client";
import { useState } from "react";
import { bookMeta } from "@/lib/discrepancy";

/** Perceived-luminance ink for a chip background so fallback initials stay
 * legible on both light (e.g. DraftKings green, Underdog amber) and dark chip
 * colors. `hex` is a `#rrggbb` string (see BOOK_META); returns dark ink for
 * light backgrounds, white for dark ones. */
export function chipInk(hex: string): string {
  const r = parseInt(hex.slice(1, 3), 16);
  const g = parseInt(hex.slice(3, 5), 16);
  const b = parseInt(hex.slice(5, 7), 16);
  const luminance = 0.299 * r + 0.587 * g + 0.114 * b;
  return luminance > 150 ? "#0e0f12" : "#ffffff";
}

/** One book's chip for the Line Discrepancy matrix header. Tries the drop-in
 * logo file at `/books/<key>.svg` (see public/books/README.md); if that 404s or
 * fails to decode it falls back to an original colored-initial chip built from
 * bookMeta — so the header always renders cleanly with zero broken images, even
 * before any real logo files are dropped in. */
export function BookLogo({ book, size = 22 }: { book: string; size?: number }) {
  const [failed, setFailed] = useState(false);
  const meta = bookMeta(book);
  const dim = { width: size, height: size };

  if (failed) {
    return (
      <span
        className="inline-flex shrink-0 items-center justify-center rounded-full font-bold leading-none text-[9px]"
        style={{ ...dim, background: meta.color, color: chipInk(meta.color) }}
        title={meta.name}
        aria-label={meta.name}
      >
        {meta.short}
      </span>
    );
  }

  // eslint-disable-next-line @next/next/no-img-element -- static chip, no optimization needed; Next <Image> can't fall back to a rendered chip on error
  return (
    <img
      src={`/books/${book}.svg`}
      alt={meta.name}
      title={meta.name}
      width={size}
      height={size}
      onError={() => setFailed(true)}
      className="inline-block shrink-0 rounded-full"
      style={dim}
    />
  );
}
