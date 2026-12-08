/** Shared widget types. */

/** One quick-reply suggestion (prompt or action chip). */
export interface Suggestion {
  label: string;
  type: "action" | "prompt";
  intent?: string | null;
}

export interface WidgetConfig {
  store_name: string;
  primary_color: string;
  welcome_message: string;
  agent_name: string;
  /** Conversation starters (chips) shown when the chat is opened. */
  conversation_starters?: string[];
}

export interface ChatMessage {
  id: string;
  role: "customer" | "assistant";
  content: string;
  /** Feedback already given: 1 | -1 | null */
  rating?: number | null;
  /** Structured detail-collection form attached to this message. */
  required_details?: RequiredDetail[];
  /** Quick-reply chips (contextual follow-up actions) for this message. */
  suggestions?: Suggestion[];
}

/** One labeled field of a collect-details form (e.g. Name, Email). */
export interface RequiredDetail {
  key: string;
  label: string;
  type: string;
  placeholder: string;
  required: boolean;
}

export interface TurnMeta {
  intent: string | null;
  agent_key: string | null;
  escalated: boolean;
  citations: { document: string; chunk_index: number; score: number }[];
  message_id: string | null;
  required_details: RequiredDetail[];
  suggestions: Suggestion[];
}

export interface WidgetInit {
  apiKey: string;
  apiBase: string;
}
