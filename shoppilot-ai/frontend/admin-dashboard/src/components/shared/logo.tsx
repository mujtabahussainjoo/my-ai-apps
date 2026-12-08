import type { CSSProperties } from "react";

interface LogoProps {
  className?: string;
  style?: CSSProperties;
}

/** Default platform mark: gradient tile with the ShopPilot send glyph. */
export function LogoMark({ className = "h-8 w-8", style }: LogoProps) {
  return (
    <svg viewBox="0 0 64 64" className={className} style={style} role="img" aria-label="ShopPilot AI logo">
      <defs>
        <linearGradient id="shoppilot-logo-gradient" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#6366f1" />
          <stop offset="100%" stopColor="#8b5cf6" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="16" fill="url(#shoppilot-logo-gradient)" />
      <rect width="64" height="1" rx="0.5" y="0.5" fill="#ffffff" fillOpacity="0.25" />
      <path
        d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z"
        transform="translate(20 20)"
        fill="#ffffff"
        fillOpacity="0.96"
      />
    </svg>
  );
}

interface BrandLogoProps {
  /** Absolute URL of an uploaded organization logo; falls back to the default mark. */
  src?: string | null;
  className?: string;
}

/** Organization logo when uploaded, otherwise the ShopPilot default mark. */
export function BrandLogo({ src, className }: BrandLogoProps) {
  if (src) {
    return (
      // eslint-disable-next-line @next/next/no-img-element -- user-uploaded blob served by the API
      <img
        src={src}
        alt="Organization logo"
        className={`${className ?? "h-8 w-8"} rounded-lg bg-white object-contain p-0.5 shadow-sm ring-1 ring-neutral-200 dark:ring-neutral-700`}
      />
    );
  }
  return <LogoMark className={className ?? "h-8 w-8 rounded-lg"} />;
}
