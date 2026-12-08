/** QuickReplyContainer — responsive, wrapping layout for quick replies. */

import type { ReactNode } from "react";

export interface QuickReplyContainerProps {
  children: ReactNode;
  /** Accessible role/label for the group. */
  label: string;
}

export function QuickReplyContainer({ children, label }: QuickReplyContainerProps) {
  return (
    <div className="spw-suggestions" role="group" aria-label={label}>
      {children}
    </div>
  );
}
