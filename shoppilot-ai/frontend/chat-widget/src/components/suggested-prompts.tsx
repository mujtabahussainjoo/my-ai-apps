/** SuggestedPrompts — contextual quick replies below an assistant message. */

import { QuickReplyChip } from "@/components/quick-reply-chip";
import { QuickReplyContainer } from "@/components/quick-reply-container";
import type { Suggestion } from "@/types";

export interface SuggestedPromptsProps {
  suggestions: Suggestion[];
  color?: string;
  disabled?: boolean;
  on_select: (label: string) => void;
}

export function SuggestedPrompts({
  suggestions,
  color,
  disabled = false,
  on_select,
}: SuggestedPromptsProps) {
  if (suggestions.length === 0) return null;
  return (
    <QuickReplyContainer label="Suggested prompts">
      {suggestions.map((s) => (
        <QuickReplyChip
          key={`${s.intent ?? "p"}-${s.label}`}
          label={s.label}
          type={s.type}
          color={color}
          disabled={disabled}
          on_click={() => on_select(s.label)}
        />
      ))}
    </QuickReplyContainer>
  );
}
