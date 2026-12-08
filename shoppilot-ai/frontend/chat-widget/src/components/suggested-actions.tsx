/** SuggestedActions — emphasized shortcuts for common operations. */

import { QuickReplyChip } from "@/components/quick-reply-chip";
import { QuickReplyContainer } from "@/components/quick-reply-container";
import type { Suggestion } from "@/types";

export interface SuggestedActionsProps {
  actions: Suggestion[];
  color?: string;
  disabled?: boolean;
  on_select: (label: string) => void;
}

export function SuggestedActions({
  actions,
  color,
  disabled = false,
  on_select,
}: SuggestedActionsProps) {
  if (actions.length === 0) return null;
  return (
    <QuickReplyContainer label="Suggested actions">
      {actions.map((s) => (
        <QuickReplyChip
          key={s.label}
          label={s.label}
          type="action"
          color={color}
          disabled={disabled}
          on_click={() => on_select(s.label)}
        />
      ))}
    </QuickReplyContainer>
  );
}
