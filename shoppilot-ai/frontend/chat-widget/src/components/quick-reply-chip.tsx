/** QuickReplyChip — one pill-shaped quick reply (suggestion) button. */

export interface QuickReplyChipProps {
  label: string;
  /** "action" chips get a subtle emphasis; "prompt" chips are plain. */
  type?: "action" | "prompt";
  color?: string;
  disabled?: boolean;
  on_click: () => void;
}

export function QuickReplyChip({
  label,
  type = "prompt",
  color,
  disabled = false,
  on_click,
}: QuickReplyChipProps) {
  return (
    <button
      type="button"
      className={`spw-chip${type === "action" ? " spw-chip-action" : ""}`}
      style={{ borderColor: color }}
      onClick={on_click}
      disabled={disabled}
      aria-label={label}
    >
      {label}
    </button>
  );
}
